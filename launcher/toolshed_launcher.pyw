"""Toolshed Launcher - desktop dashboard for browsing, running and deploying
Toolshed skills.

Native tkinter window: no web server, no browser, no localhost port. Open it
with the Desktop shortcut (made by 'Install Desktop Shortcut.bat'), by
double-clicking Toolshed.pyw in the Toolshed folder, or `python toolshed.py launch`.
Every run goes through the agent runtime, so permission checks and the audit
log apply exactly as they do for Claude Code.
"""
import json
import os
import platform
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("TOOLSHED_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "agents" / "runtime"))
sys.path.insert(0, str(ROOT / "deploy"))
sys.path.insert(0, str(ROOT / "launcher"))  # launcher/pages

import tkinter as tk  # noqa: E402
from tkinter import messagebox, ttk  # noqa: E402

import claude_code_deploy as deploy  # noqa: E402
import claude_code_hooks as hooks  # noqa: E402
import toolshed_runtime as rt  # noqa: E402
import pages as launcher_pages  # noqa: E402  (launcher/pages/*.py)
import skill_form  # noqa: E402  (launcher/skill_form.py)
from pages import windows_admin as windows_pages  # noqa: E402

IS_WIN = os.name == "nt"
NO_WINDOW = rt.NO_WINDOW
if IS_WIN:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Toolshed.Launcher")
    except Exception:
        pass

C = {
    "side": "#1f2430", "side_fg": "#c9d1dc", "side_head": "#8b95a7", "side_sel": "#34405a",
    "bg": "#f4f5f7", "card": "#ffffff", "border": "#e2e5ea", "text": "#1f2430", "muted": "#667085",
    "accent": "#2563eb", "accent_hover": "#1d4ed8", "ok": "#15803d", "bad": "#b91c1c",
    "warn": "#b45309", "code": "#f8fafc",
}
UI = "Segoe UI" if IS_WIN else "DejaVu Sans"
MONO = "Consolas" if IS_WIN else "DejaVu Sans Mono"
CATEGORY_LABELS = {"local": "Local machine", "remote": "Remote machines", "hypervisor": "Hypervisors & VMs",
                   "cluster": "Clusters", "safety": "Safety & audit"}


# ------------------------------------------------------------------ helpers

def open_path(path):
    path = str(path)
    if IS_WIN:
        os.startfile(path)  # noqa: S606 - user-initiated open of their own file
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def desktop_dir():
    for base in (os.environ.get("OneDrive"), str(Path.home())):
        if base and (Path(base) / "Desktop").exists():
            return Path(base) / "Desktop"
    return Path.home() / "Desktop"


def shortcut_exists():
    return any((Path(b) / "Desktop" / "Toolshed.lnk").exists()
               for b in (os.environ.get("OneDrive"), str(Path.home())) if b)


def pip_install(package):
    cmd = [rt.python_exe(), "-m", "pip", "install", package]
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):  # not in a venv
        cmd.insert(4, "--user")
    proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
    ok = proc.returncode == 0
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-6:]
    return {"status": "ok" if ok else "error", "package": package, "output": "\n".join(tail)}


def configured_names(filename, list_key):
    names = rt.config_entries(filename, list_key)
    if names is None:
        return None
    return [n for n in names if n and not str(n).startswith("example-")]


# ------------------------------------------------------------------ app

class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Toolshed")
        self.geometry("1200x780")
        self.minsize(960, 620)
        self.configure(bg=C["bg"])
        self._set_icon()
        self.skills = rt.discover_skills()
        self.actor = rt.current_actor()
        self.first_run_ok = False
        self._queue = queue.Queue()
        self._styles()
        self._build_shell()
        self.after(100, self._poll)
        self.nav.selection_set("home")

    # ---- plumbing
    def _set_icon(self):
        ico, png = ROOT / "launcher" / "toolshed.ico", ROOT / "launcher" / "toolshed.png"
        try:
            if IS_WIN and ico.exists():
                self.iconbitmap(default=str(ico))
            elif png.exists():
                self.iconphoto(True, tk.PhotoImage(file=str(png)))
        except tk.TclError:
            pass

    def run_async(self, fn, done):
        def worker():
            try:
                res = fn()
            except Exception as e:  # surface, never crash the UI
                res = {"status": "error", "error_code": "ERR_INTERNAL", "message": f"{type(e).__name__}: {e}"}
            self._queue.put((done, res))
        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                done, res = self._queue.get_nowait()
                try:
                    done(res)
                except Exception:  # e.g. the page was left before its result arrived -
                    traceback.print_exc()  # keep the loop alive, or no later result is ever shown
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _styles(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", font=(UI, 10), background=C["bg"], foreground=C["text"])
        s.configure("Side.Treeview", background=C["side"], fieldbackground=C["side"], foreground=C["side_fg"],
                    rowheight=30, borderwidth=0, font=(UI, 10))
        s.map("Side.Treeview", background=[("selected", C["side_sel"])], foreground=[("selected", "#ffffff")])
        s.layout("Side.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("TButton", padding=(12, 6), background="#eef0f3", bordercolor=C["border"], relief="flat")
        s.map("TButton", background=[("active", "#e2e6ec"), ("disabled", "#f1f2f4")])
        s.configure("Accent.TButton", background=C["accent"], foreground="#ffffff", bordercolor=C["accent"])
        s.map("Accent.TButton", background=[("active", C["accent_hover"]), ("disabled", "#93b4f5")],
              foreground=[("disabled", "#f1f5ff")])
        s.configure("Link.TButton", background=C["card"], foreground=C["accent"], padding=(2, 1),
                    borderwidth=0, font=(UI, 10), anchor="w", width=0)
        s.map("Link.TButton", background=[("active", C["card"])], foreground=[("active", C["accent_hover"])])
        s.configure("TNotebook", background=C["bg"], borderwidth=0)
        s.configure("TNotebook.Tab", padding=(16, 6), font=(UI, 10))
        s.configure("Data.Treeview", rowheight=26, font=(UI, 9), background=C["card"], fieldbackground=C["card"])
        s.configure("Data.Treeview.Heading", font=(UI, 9, "bold"))
        s.configure("TCheckbutton", background=C["card"])
        s.configure("TEntry", padding=4)

    def _build_shell(self):
        side = tk.Frame(self, bg=C["side"], width=260)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = tk.Frame(side, bg=C["side"])
        brand.pack(fill="x", padx=18, pady=(18, 10))
        tk.Label(brand, text="Toolshed", bg=C["side"], fg="#ffffff", font=(UI, 16, "bold")).pack(anchor="w")
        tk.Label(brand, text=f"signed in as {self.actor}", bg=C["side"], fg=C["side_head"],
                 font=(UI, 9)).pack(anchor="w")

        search = tk.Frame(side, bg=C["side"])
        search.pack(fill="x", padx=12, pady=(0, 6))
        self.skill_query = tk.StringVar()
        entry = tk.Entry(search, textvariable=self.skill_query, bg=C["side_sel"], fg="#ffffff", relief="flat",
                         insertbackground="#ffffff", font=(UI, 10))
        entry.pack(fill="x", ipady=4)
        tk.Label(search, text="search skills", bg=C["side"], fg=C["side_head"], font=(UI, 8)).pack(anchor="w")
        self.nav = ttk.Treeview(side, style="Side.Treeview", show="tree", selectmode="browse")
        self.nav.pack(fill="both", expand=True, padx=6, pady=(4, 12))
        for iid, label in (("home", "Home"), ("tutorial", "Setup tutorial"),
                           ("environment", "Environment"), ("audit", "Audit log")):
            self.nav.insert("", "end", iid=iid, text="  " + label)
        self.nav.insert("", "end", iid="skills", text="  Skill library", open=True)
        self._fill_skill_nav()
        self.skill_query.trace_add("write", lambda *_: self._fill_skill_nav(self.skill_query.get()))
        self.nav.insert("", "end", iid="agents", text="  Agents", open=False)
        for a in rt.AGENTS:
            self.nav.insert("agents", "end", iid=f"agent:{a}", text=a)
        self.nav.insert("", "end", iid="notebook", text="  Notebook", open=True)
        for iid, label in (("sources", "Sources"), ("agents", "Agents"),
                           ("workspaces", "Workspaces"), ("studio", "Studio")):
            self.nav.insert("notebook", "end", iid=f"notebook:{iid}", text="  " + label)
        # Pages from launcher/pages/*.py: top-level ones go after "Audit log", children under their parent.
        self.theme = {"C": C, "UI": UI, "MONO": MONO}
        self.extra_pages = {}
        position = self.nav.index("audit") + 1
        for page in launcher_pages.load():
            parent = page.get("parent") or ""
            index = "end" if parent else position
            self.nav.insert(parent, index, iid=page["iid"], text="  " + page["label"], open=page.get("open", False))
            self.extra_pages[page["iid"]] = page["build"]
            position += 0 if parent else 1
        self.nav.bind("<<TreeviewSelect>>", self._on_nav)

        self.main = tk.Frame(self, bg=C["bg"])
        self.main.pack(side="left", fill="both", expand=True)

    def _fill_skill_nav(self, query=""):
        """Skill library in the sidebar: categories (local split into groups), or a flat match list."""
        self.nav.delete(*self.nav.get_children("skills"))
        if query.strip():
            hits = [n for n, s in self.skills.items() if skill_form.matches(s, query)]
            for n in hits:
                self.nav.insert("skills", "end", iid=f"skill:{n}", text=n)
            if not hits:
                self.nav.insert("skills", "end", iid="skills:none", text="(no matching skills)")
            self.nav.item("skills", open=True)
            return
        for cat in rt.CATEGORY_ORDER:
            names = [n for n, s in self.skills.items() if s["category"] == cat]
            if not names:
                continue
            self.nav.insert("skills", "end", iid=f"cat:{cat}", text=CATEGORY_LABELS.get(cat, cat), open=False)
            if cat != "local":
                for n in names:
                    self.nav.insert(f"cat:{cat}", "end", iid=f"skill:{n}", text=n)
                continue
            groups = {}
            for n in names:
                groups.setdefault(skill_form.local_group(n), []).append(n)
            for group in list(skill_form.LOCAL_GROUPS) + ["Other"]:
                if group in groups:
                    self.nav.insert("cat:local", "end", iid=f"group:{group}", text=group, open=False)
                    for n in groups[group]:
                        self.nav.insert(f"group:{group}", "end", iid=f"skill:{n}", text=n)

    def goto(self, iid):
        parent = self.nav.parent(iid)
        while parent:
            self.nav.item(parent, open=True)
            parent = self.nav.parent(parent)
        self.nav.selection_set(iid)
        self.nav.see(iid)

    def _on_nav(self, _event=None):
        sel = self.nav.selection()
        if not sel:
            return
        iid = sel[0]
        for w in self.main.winfo_children():
            w.destroy()
        if iid in self.extra_pages:
            return self.extra_pages[iid](self)
        if iid == "home":
            self.page_home()
        elif iid == "tutorial":
            self.page_tutorial()
        elif iid == "environment":
            self.page_environment()
        elif iid == "audit":
            self.page_audit()
        elif iid == "skills":
            self.page_home()
        elif iid.startswith("cat:"):
            self.nav.item(iid, open=True)
            self.page_category(iid[4:])
        elif iid.startswith("group:"):
            self.nav.item(iid, open=True)
            group = iid[6:]
            self.page_category("local", names=[n for n in self.skills if self.skills[n]["category"] == "local"
                                               and skill_form.local_group(n) == group], title=group)
        elif iid.startswith("skill:"):
            self.page_skill(iid[6:])
        elif iid == "agents":
            self.page_agent(next(iter(rt.AGENTS)))
        elif iid.startswith("agent:"):
            self.page_agent(iid[6:])
        elif iid.startswith("notebook:"):
            page = iid[9:]
            if page == "sources":
                self.page_sources()
            elif page == "agents":
                self.page_agents_notebook()
            elif page == "workspaces":
                self.page_workspaces()
            elif page == "studio":
                self.page_studio()

    # ---- widgets
    def header(self, title, subtitle=""):
        box = tk.Frame(self.main, bg=C["bg"])
        box.pack(fill="x", padx=28, pady=(24, 12))
        tk.Label(box, text=title, bg=C["bg"], fg=C["text"], font=(UI, 18, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(box, text=subtitle, bg=C["bg"], fg=C["muted"], font=(UI, 10), justify="left",
                     wraplength=820).pack(anchor="w", pady=(4, 0))
        return box

    def card(self, parent, **pack):
        f = tk.Frame(parent, bg=C["card"], highlightthickness=1, highlightbackground=C["border"])
        f.pack(**({"fill": "x", "padx": 28, "pady": 6} | pack))
        return f

    def text_box(self, parent, content="", height=12, mono=True, readonly=True):
        wrap = tk.Frame(parent, bg=C["card"])
        txt = tk.Text(wrap, height=height, wrap="word" if not mono else "none", relief="flat",
                      font=(MONO, 10) if mono else (UI, 10), bg=C["code"], fg=C["text"],
                      padx=10, pady=8, highlightthickness=1, highlightbackground=C["border"],
                      insertbackground=C["text"], undo=not readonly)
        ys = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=ys.set)
        if mono:
            xs = ttk.Scrollbar(wrap, orient="horizontal", command=txt.xview)
            txt.configure(xscrollcommand=xs.set)
            xs.pack(side="bottom", fill="x")
        ys.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        self.set_text(txt, content, readonly)
        return wrap, txt

    @staticmethod
    def set_text(txt, content, readonly=True):
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.insert("1.0", content)
        if readonly:
            txt.configure(state="disabled")

    def scroll_area(self):
        outer = tk.Frame(self.main, bg=C["bg"])
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=C["bg"], highlightthickness=0)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=C["bg"])
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def wheel(event):
            if canvas.winfo_exists():
                delta = -1 if (event.num == 4 or event.delta > 0) else 1
                canvas.yview_scroll(delta, "units")
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            canvas.bind_all(seq, wheel)
        return inner

    def popup_json(self, title, obj):
        top = tk.Toplevel(self)
        top.title(title)
        top.geometry("720x520")
        top.configure(bg=C["card"])
        _, txt = self.text_box(top, json.dumps(obj, indent=2), height=24)
        txt.master.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Button(top, text="Close", command=top.destroy).pack(pady=(0, 12))

    # ---- pages
    def page_home(self):
        env = rt.environment_report()
        req = [c for c in env if c["level"] == "required"]
        self.header("Toolshed", "Run and deploy machine-control skills for Claude - this PC, remote hosts, "
                                "VMs and clusters. Every run goes through its agent: permission check, "
                                "execution, audit log.")
        stats = tk.Frame(self.main, bg=C["bg"])
        stats.pack(fill="x", padx=22)
        n = len(self.skills)
        for label, value, good in (
                ("Skills", str(n), True),
                ("Deployed to Claude Code", f"{deploy.deployed_count()} / {n}", deploy.deployed_count() == n),
                ("Setup checks passing", f"{sum(c['ok'] for c in req)} / {len(req)}", all(c["ok"] for c in req)),
                ("Audit entries", str(len(rt.tc.audit_query(limit=100000))), True)):
            box = tk.Frame(stats, bg=C["card"], highlightthickness=1, highlightbackground=C["border"])
            box.pack(side="left", fill="x", expand=True, padx=6, pady=6)
            tk.Label(box, text=value, bg=C["card"], fg=C["text"] if good else C["warn"],
                     font=(UI, 20, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
            tk.Label(box, text=label, bg=C["card"], fg=C["muted"]).pack(anchor="w", padx=16, pady=(0, 12))

        start = self.card(self.main)
        tk.Label(start, text="Get started", bg=C["card"], font=(UI, 12, "bold")).pack(anchor="w", padx=16, pady=(12, 6))
        row = tk.Frame(start, bg=C["card"])
        row.pack(anchor="w", padx=12, pady=(0, 14))
        ttk.Button(row, text="Open setup tutorial", style="Accent.TButton",
                   command=lambda: self.goto("tutorial")).pack(side="left", padx=4)
        ttk.Button(row, text="Deploy all skills to Claude Code", command=self.deploy_all).pack(side="left", padx=4)
        ttk.Button(row, text="Open a terminal here", command=self.open_terminal_here).pack(side="left", padx=4)
        ttk.Button(row, text="Open Toolshed folder", command=lambda: open_path(ROOT)).pack(side="left", padx=4)

        lib = self.card(self.main, fill="both", expand=True, pady=(6, 24))
        tk.Label(lib, text="Skill library", bg=C["card"], font=(UI, 12, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        grid = tk.Frame(lib, bg=C["card"])
        grid.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        for i, cat in enumerate(rt.CATEGORY_ORDER):
            row_i, col = divmod(i, 3)
            grid.columnconfigure(col, weight=1, uniform="cat")
            colf = tk.Frame(grid, bg=C["card"])
            colf.grid(row=row_i, column=col, sticky="nw", padx=4, pady=(0, 10))
            tk.Label(colf, text=CATEGORY_LABELS[cat], bg=C["card"], fg=C["muted"],
                     font=(UI, 9, "bold")).pack(anchor="w", pady=(4, 2))
            for name, s in self.skills.items():
                if s["category"] == cat:
                    mark = "  ✓" if deploy.is_deployed(name) else ""
                    ttk.Button(colf, text=name + mark, style="Link.TButton",
                               command=lambda n=name: self.goto(f"skill:{n}")).pack(anchor="w")

    def page_category(self, cat, names=None, title=None):
        self.header(title or CATEGORY_LABELS.get(cat, cat),
                    "Pick a skill to read its spec, run it, or deploy it to Claude Code.")
        body = self.scroll_area()
        for name, s in self.skills.items():
            if s["category"] != cat or (names is not None and name not in names):
                continue
            c = self.card(body)
            top = tk.Frame(c, bg=C["card"])
            top.pack(fill="x", padx=16, pady=(10, 0))
            ttk.Button(top, text=name, style="Link.TButton",
                       command=lambda n=name: self.goto(f"skill:{n}")).pack(side="left")
            tk.Label(top, text=f"{s['agent']}  ·  {'deployed' if deploy.is_deployed(name) else 'not deployed'}",
                     bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(side="right")
            tk.Label(c, text=" ".join(s["purpose"].split()), bg=C["card"], fg=C["text"], justify="left",
                     wraplength=820).pack(anchor="w", padx=18, pady=(2, 10))

    def page_skill(self, name):
        s = self.skills[name]
        self.header(name, " ".join(s["purpose"].split()))
        meta = tk.Frame(self.main, bg=C["bg"])
        meta.pack(fill="x", padx=28, pady=(0, 6))
        try:
            rel = s["script_path"].resolve().relative_to(ROOT.resolve())
        except ValueError:
            rel = s["script_path"]
        if not s["script_path"].exists():
            rel = "not implemented"
        tk.Label(meta, text=f"Category: {s['category']}   ·   Agent: ", bg=C["bg"], fg=C["muted"]).pack(side="left")
        ttk.Button(meta, text=s["agent"], style="Link.TButton",
                   command=lambda: self.goto(f"agent:{s['agent']}")).pack(side="left")
        tk.Label(meta, text=f"   ·   Script: {rel}", bg=C["bg"], fg=C["muted"]).pack(side="left")

        nb = ttk.Notebook(self.main)
        nb.pack(fill="both", expand=True, padx=28, pady=(4, 24))
        nb.add(self._tab_run(nb, s), text="Run")
        nb.add(self._runs_tab, text="Recent runs")
        nb.add(self._tab_spec(nb, s), text="Spec")
        nb.add(self._tab_deploy(nb, s), text="Deploy to Claude Code")

    def _tab_run(self, nb, s):
        tab = tk.Frame(nb, bg=C["card"])
        top = tk.Frame(tab, bg=C["card"])
        top.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(top, text="Payload", bg=C["card"], font=(UI, 10, "bold")).pack(side="left")
        tk.Label(top, text="   fields marked * are required", bg=C["card"], fg=C["muted"],
                 font=(UI, 9)).pack(side="left")

        # Form and JSON views of one payload. The JSON editor is the source of truth: leaving the
        # Form view writes into it, entering the Form view reads from it.
        views = ttk.Notebook(tab)
        views.pack(fill="x", padx=14)
        form_tab = tk.Frame(views, bg=C["card"])
        json_tab = tk.Frame(views, bg=C["card"])
        form = skill_form.PayloadForm(form_tab, self, s)
        form.frame.pack(fill="x", padx=6, pady=6)
        editor_wrap, editor = self.text_box(json_tab, json.dumps(rt.example_payload(s), indent=2), height=8,
                                            readonly=False)
        editor_wrap.pack(fill="x")
        views.add(form_tab, text="Form")
        views.add(json_tab, text="JSON")

        def editor_payload():
            data = json.loads(editor.get("1.0", "end").strip() or "{}")
            if not isinstance(data, dict):
                raise ValueError("payload must be a JSON object")
            return data

        def sync(_event=None):
            try:
                if views.index("current") == 0:            # entered Form: load it from the JSON
                    form.load(editor_payload())
                else:                                      # entered JSON: write the form into it
                    self.set_text(editor, json.dumps(form.dump(editor_payload()), indent=2), readonly=False)
            except ValueError as e:
                status.configure(text=f"Payload problem: {e}", fg=C["bad"])
        views.bind("<<NotebookTabChanged>>", sync)

        def reset():
            self.set_text(editor, json.dumps(rt.example_payload(s), indent=2), readonly=False)
            form.load(rt.example_payload(s))
        ttk.Button(top, text="Reset example", command=reset).pack(side="right")

        controls = tk.Frame(tab, bg=C["card"])
        controls.pack(fill="x", padx=14, pady=8)
        tk.Label(controls, text="Run as", bg=C["card"]).pack(side="left")
        actor_var = tk.StringVar(value=self.actor)
        ttk.Entry(controls, textvariable=actor_var, width=14).pack(side="left", padx=(6, 12))
        untrusted = tk.BooleanVar(value=False)
        if s["name"] == "terminal_exec":
            ttk.Checkbutton(controls, text="untrusted (route through sandbox_exec)",
                            variable=untrusted).pack(side="left", padx=(0, 12))
        run_btn = ttk.Button(controls, text="Run", style="Accent.TButton")
        run_btn.pack(side="left", padx=4)
        term_btn = ttk.Button(controls, text="Run in terminal")
        term_btn.pack(side="left", padx=4)
        if s["name"] != "scheduled_task_manager":
            def schedule():
                payload = payload_or_none()
                if payload is not None:
                    windows_pages.schedule_dialog(self, skill=s["name"], payload=payload)
            ttk.Button(controls, text="Schedule this…", command=schedule).pack(side="left", padx=4)
        fix_btn = ttk.Button(controls, text="Open permissions.yaml",
                             command=lambda: open_path(ROOT / "config" / "permissions.yaml"))
        status = tk.Label(tab, text="Ready.", bg=C["card"], fg=C["muted"], anchor="w", justify="left",
                          wraplength=820)
        status.pack(fill="x", padx=14)
        out_wrap, out = self.text_box(tab, "", height=12)
        out_wrap.pack(fill="both", expand=True, padx=14, pady=(6, 14))
        runs_tab = tk.Frame(nb, bg=C["card"])       # shown as the "Recent runs" tab by page_skill
        self._runs_tab = runs_tab
        tk.Label(runs_tab, text="Latest runs of this skill from the audit log, newest first.", bg=C["card"],
                 fg=C["muted"]).pack(anchor="w", padx=14, pady=(12, 4))
        runs = ttk.Treeview(runs_tab, style="Data.Treeview", columns=("actor", "outcome", "attempts"),
                            show="tree headings", height=12)
        runs.heading("#0", text="Time")
        runs.column("#0", width=160, stretch=False)
        for col, width in (("actor", 120), ("outcome", 260), ("attempts", 70)):
            runs.heading(col, text=col.capitalize())
            runs.column(col, width=width)
        runs.tag_configure("bad", foreground=C["bad"])
        runs.pack(fill="both", expand=True, padx=14, pady=(2, 14))

        def refresh_runs():
            runs.delete(*runs.get_children())
            for e in skill_form.recent_runs(s["name"]):
                ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("timestamp", 0)))
                runs.insert("", "end", text=ts, values=(e.get("actor", ""), e.get("outcome", ""),
                                                        e.get("attempts", "")),
                            tags=() if e.get("outcome") == "ok" else ("bad",))
        refresh_runs()
        form.load(rt.example_payload(s))

        def payload_or_none():
            try:
                data = editor_payload()
                if views.index("current") == 0:                # the Form view is what the user sees
                    data = form.dump(data)
                    self.set_text(editor, json.dumps(data, indent=2), readonly=False)
                return data
            except ValueError as e:
                status.configure(text=f"Payload problem: {e}", fg=C["bad"])
                return None

        def show(res):
            if not run_btn.winfo_exists():                     # page left before the result arrived
                return
            run_btn.state(["!disabled"])
            term_btn.state(["!disabled"])
            refresh_runs()
            self.set_text(out, json.dumps(res, indent=2))
            meta = res.get("_meta", {})
            fix_btn.pack_forget()
            if res.get("status") == "ok":
                status.configure(fg=C["ok"], text=f"OK  ·  {meta.get('agent', '')}  ·  "
                                                  f"{meta.get('attempts', 1)} attempt(s)  ·  {meta.get('duration_ms', 0)} ms")
            else:
                status.configure(fg=C["bad"], text=f"{res.get('error_code', 'error')}: {res.get('message', '')}")
                if res.get("error_code") == "ERR_PERMISSION_DENIED":
                    fix_btn.pack(side="left", padx=4)

        def run():
            payload = payload_or_none()
            if payload is None:
                return
            run_btn.state(["disabled"])
            term_btn.state(["disabled"])
            status.configure(text=f"Running through {s['agent']}…", fg=C["muted"])
            actor = actor_var.get().strip() or self.actor
            self.run_async(lambda: rt.dispatch(s["name"], payload, actor=actor, untrusted=untrusted.get()), show)

        def run_in_terminal():
            payload = payload_or_none()
            if payload is None:
                return
            actor = actor_var.get().strip() or self.actor
            tmp = ROOT / "logs" / "tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            pfile = tmp / f"{s['name']}-{int(time.time())}.json"
            pfile.write_text(json.dumps(payload), encoding="utf-8")
            extra = " --untrusted" if untrusted.get() else ""
            cmd = (f'"{rt.python_exe()}" "{ROOT / "toolshed.py"}" run {s["name"]} '
                   f'--file "{pfile}" --actor "{actor}"{extra}')
            status.configure(text="Handing off to session_dispatch…", fg=C["muted"])
            self.run_async(lambda: rt.dispatch("session_dispatch", {
                "command": cmd, "explicit_request": "terminal", "intent": f"Toolshed - {s['name']}",
                "cwd": str(ROOT)}, actor=actor), show)

        run_btn.configure(command=run)
        term_btn.configure(command=run_in_terminal)
        return tab

    def _tab_spec(self, nb, s):
        tab = tk.Frame(nb, bg=C["card"])
        bar = tk.Frame(tab, bg=C["card"])
        bar.pack(fill="x", padx=14, pady=(12, 6))
        ttk.Button(bar, text="Open spec file", command=lambda: open_path(s["md_path"])).pack(side="left", padx=(0, 6))
        if s["script_path"].exists():
            ttk.Button(bar, text="Open script", command=lambda: open_path(s["script_path"])).pack(side="left")
        wrap, _ = self.text_box(tab, s["text"], height=20, mono=False)
        wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        return tab

    def _tab_deploy(self, nb, s):
        tab = tk.Frame(nb, bg=C["card"])
        target = deploy.skill_dir(s["name"])
        state = tk.Label(tab, bg=C["card"], font=(UI, 11, "bold"), anchor="w")
        state.pack(fill="x", padx=16, pady=(16, 4))
        tk.Label(tab, bg=C["card"], fg=C["muted"], justify="left", wraplength=820, anchor="w",
                 text=("Deploying writes a SKILL.md into your Claude Code skills folder so Claude can call "
                       f"{s['name']} itself. The generated skill always runs through toolshed.py, so the "
                       "same permission checks and audit log apply. Only Toolshed-managed folders are ever "
                       f"changed.\n\nTarget: {target}")).pack(fill="x", padx=16)
        row = tk.Frame(tab, bg=C["card"])
        row.pack(anchor="w", padx=12, pady=12)

        def refresh():
            if deploy.is_deployed(s["name"]):
                state.configure(text="Deployed to Claude Code", fg=C["ok"])
            else:
                state.configure(text="Not deployed", fg=C["muted"])

        def do(fn):
            res = fn()
            refresh()
            self._refresh_nav_marks()
            messagebox.showinfo("Toolshed", json.dumps(res, indent=2)[:1500], parent=self)

        ttk.Button(row, text="Deploy / update", style="Accent.TButton",
                   command=lambda: do(lambda: deploy.deploy([s["name"]]))).pack(side="left", padx=4)
        ttk.Button(row, text="Remove", command=lambda: do(lambda: deploy.undeploy([s["name"]]))).pack(side="left", padx=4)
        ttk.Button(row, text="Open skills folder", command=lambda: (
            deploy.claude_skills_dir().mkdir(parents=True, exist_ok=True),
            open_path(deploy.claude_skills_dir()))).pack(side="left", padx=4)
        refresh()
        return tab

    def page_agent(self, agent):
        info = rt.AGENTS.get(agent, {})
        self.header(agent, info.get("summary", ""))
        c = self.card(self.main)
        row = tk.Frame(c, bg=C["card"])
        row.pack(fill="x", padx=16, pady=10)
        tk.Label(row, text="Owns:", bg=C["card"], fg=C["muted"]).pack(side="left")
        for name, s in self.skills.items():
            if s["agent"] == agent:
                ttk.Button(row, text=name, style="Link.TButton",
                           command=lambda n=name: self.goto(f"skill:{n}")).pack(side="left", padx=4)
        esc = info.get("escalates_to")
        tk.Label(c, text=f"Escalates to: {esc or 'nobody - default-deny terminus'}", bg=C["card"],
                 fg=C["muted"]).pack(anchor="w", padx=16, pady=(0, 10))
        wrap, _ = self.text_box(self.main, rt.agent_md(agent), height=20, mono=False)
        wrap.pack(fill="both", expand=True, padx=28, pady=(6, 24))

    # ---- tutorial
    def _tutorial_steps(self):
        env = {c["key"]: c for c in rt.environment_report()}
        n = len(self.skills)
        machines = configured_names("machines.yaml", "machines")
        hvs = configured_names("hypervisors.yaml", "hypervisors")
        clusters = configured_names("clusters.yaml", "clusters")
        hook_state = hooks.status()
        cfg = ROOT / "config"

        def tool(t):
            return "found" if env[f"tool:{t}"]["ok"] else "not found"

        return [
            ("Python 3.10 or newer", env["python"]["ok"], False, env["python"]["detail"], []),
            ("Install PyYAML", env["pyyaml"]["ok"], False,
             "Needed to read permissions.yaml and the machine / hypervisor / cluster inventories. "
             "Without it every skill is refused (Toolshed fails closed).",
             [("Install PyYAML", lambda: self.install("pyyaml"))]),
            ("Give yourself permission", env["permissions"]["ok"], False,
             "Toolshed is default-deny. " + env["permissions"]["detail"] +
             ". The local-operator role covers this PC; add yourself to infra-operator for remote, VM and cluster skills.",
             [("Open permissions.yaml", lambda: open_path(cfg / "permissions.yaml"))]),
            ("Create the sandbox folder", env["sandbox"]["ok"], False,
             f"filesystem_ops only touches paths inside local.sandbox_roots ({env['sandbox']['detail']}).",
             [("Create folder", self.create_sandbox), ("Open local.yaml", lambda: open_path(cfg / "local.yaml"))]),
            ("Run your first skill", self.first_run_ok, False,
             "Runs system_profile through local_agent: permission check, skill, audit entry.",
             [("Run system_profile", self.first_run)]),
            ("Try a terminal handoff", None, True,
             "session_dispatch decides when a task belongs in a real terminal. This opens one on purpose.",
             [("Open a terminal", self.open_terminal_here)]),
            ("Deploy skills to Claude Code", deploy.deployed_count() == n, False,
             f"{deploy.deployed_count()} of {n} deployed to {deploy.claude_skills_dir()}. Claude Code picks them up "
             "on its next start and calls them through toolshed.py.",
             [("Deploy all", self.deploy_all), ("Open skills folder", lambda: (
                 deploy.claude_skills_dir().mkdir(parents=True, exist_ok=True), open_path(deploy.claude_skills_dir())))]),
            ("Pin Toolshed to your desktop", shortcut_exists() if IS_WIN else None, not IS_WIN,
             "Creates a Toolshed shortcut on your Desktop so the launcher is one double-click away.",
             [("Create desktop shortcut", self.create_shortcut)] if IS_WIN else []),
            ("Add remote machines", bool(machines) if machines is not None else None, True,
             f"List hosts in machines.yaml (name, host, user). ssh is {tool('ssh')} on this PC.",
             [("Open machines.yaml", lambda: open_path(cfg / "machines.yaml"))]),
            ("Add hypervisors", bool(hvs) if hvs is not None else None, True,
             f"KVM/libvirt is the implemented backend. virsh is {tool('virsh')} on this PC.",
             [("Open hypervisors.yaml", lambda: open_path(cfg / "hypervisors.yaml"))]),
            ("Add clusters", bool(clusters) if clusters is not None else None, True,
             f"Kubernetes is the implemented backend. kubectl is {tool('kubectl')} on this PC.",
             [("Open clusters.yaml", lambda: open_path(cfg / "clusters.yaml"))]),
            ("Install psutil", env["psutil"]["ok"], True,
             "Gives system_profile CPU %, memory and network counters on Windows.",
             [("Install psutil", lambda: self.install("psutil"))]),
            ("Install PyInstaller", env["pyinstaller"]["ok"], True,
             "Needed by app_packager to build Python apps into a standalone .exe and release zip.",
             [("Install PyInstaller", lambda: self.install("pyinstaller"))]),
            ("Record Claude Code tool calls", hook_state.get("installed"), True,
             "Adds a hook to your Claude Code settings that logs every Bash/Write/Edit/Agent call to "
             f"logs/observed/ - including ones that bypassed Toolshed. {hook_state.get('observations', 0)} "
             "recorded so far. Your existing hooks are kept and a backup is made first.",
             [("Install hook", lambda: self.hook_action("install")),
              ("Remove hook", lambda: self.hook_action("uninstall"))]),
        ]

    def page_tutorial(self):
        self.header("Setup tutorial", "Work top to bottom. Each step checks itself - press Refresh after "
                                      "editing a config file.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("tutorial")).pack(side="left")
        inner = self.scroll_area()
        for i, (title, ok, optional, desc, actions) in enumerate(self._tutorial_steps(), 1):
            c = tk.Frame(inner, bg=C["card"], highlightthickness=1, highlightbackground=C["border"])
            c.pack(fill="x", padx=28, pady=5)
            colour = C["ok"] if ok else (C["muted"] if optional or ok is None else C["warn"])
            mark = "✔" if ok else ("○" if optional or ok is None else "!")
            tk.Label(c, text=mark, bg=C["card"], fg=colour, font=(UI, 16, "bold"), width=2).pack(
                side="left", padx=(12, 4), pady=10, anchor="n")
            body = tk.Frame(c, bg=C["card"])
            body.pack(side="left", fill="x", expand=True, pady=10)
            tk.Label(body, text=f"{i}. {title}" + ("   (optional)" if optional else ""), bg=C["card"],
                     font=(UI, 11, "bold"), anchor="w").pack(anchor="w")
            tk.Label(body, text=desc, bg=C["card"], fg=C["muted"], justify="left", anchor="w",
                     wraplength=560).pack(anchor="w", pady=(2, 0))
            acts = tk.Frame(c, bg=C["card"])
            acts.pack(side="right", padx=12, pady=10, anchor="n")
            for j, (label, cb) in enumerate(actions):
                primary = j == 0 and not ok and not optional
                ttk.Button(acts, text=label, command=cb,
                           style="Accent.TButton" if primary else "TButton").pack(fill="x", pady=2)

    def goto_refresh(self, iid):
        self.nav.selection_remove(iid)
        self.goto(iid)

    # ---- actions
    def install(self, package):
        if not messagebox.askyesno("Toolshed", f"Install {package} with pip for {rt.python_exe()}?", parent=self):
            return

        def done(res):
            messagebox.showinfo("Toolshed", f"{package}: {res['status']}\n\n{res.get('output', res.get('message', ''))}",
                                parent=self)
            self.goto_refresh(self.nav.selection()[0] if self.nav.selection() else "tutorial")
        self.run_async(lambda: pip_install(package), done)

    def create_sandbox(self):
        made = []
        for r in rt.sandbox_roots():
            Path(r).mkdir(parents=True, exist_ok=True)
            made.append(r)
        messagebox.showinfo("Toolshed", "Ready:\n" + "\n".join(made or ["no sandbox_roots in local.yaml"]), parent=self)
        self.goto_refresh("tutorial")

    def first_run(self):
        def done(res):
            self.first_run_ok = res.get("status") == "ok"
            self.popup_json("system_profile result", res)
            self.goto_refresh("tutorial")
        self.run_async(lambda: rt.dispatch("system_profile", {"fields": ["cpu", "mem", "disk", "uptime"]}), done)

    def open_terminal_here(self):
        command = 'echo Toolshed ready. Try: python toolshed.py list' if IS_WIN else \
            'echo "Toolshed ready. Try: python3 toolshed.py list"'
        self.run_async(lambda: rt.dispatch("session_dispatch", {
            "command": command, "explicit_request": "terminal", "intent": "Toolshed", "cwd": str(ROOT)}),
            lambda res: None if res.get("status") == "ok" else self.popup_json("Terminal handoff", res))

    def deploy_all(self):
        res = deploy.deploy()
        errors = {k: v for k, v in res.items() if str(v).startswith("error")}
        self._refresh_nav_marks()
        messagebox.showinfo("Toolshed", f"Deployed {len(res) - len(errors)} skill folders to "
                                        f"{deploy.claude_skills_dir()}." +
                            (f"\n\nProblems:\n{json.dumps(errors, indent=2)}" if errors else
                             "\n\nRestart Claude Code to pick them up."), parent=self)
        sel = self.nav.selection()
        if sel:
            self.goto_refresh(sel[0])

    def create_shortcut(self):
        script = ROOT / "launcher" / "install_shortcut.ps1"
        proc = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                              capture_output=True, text=True, creationflags=NO_WINDOW)
        messagebox.showinfo("Toolshed", (proc.stdout + proc.stderr).strip() or "done", parent=self)
        self.goto_refresh("tutorial")

    def hook_action(self, action):
        verb = "add the Toolshed observation hook to" if action == "install" else "remove the Toolshed hook from"
        if not messagebox.askyesno("Toolshed", f"{verb.capitalize()} {hooks.settings_path()}?", parent=self):
            return
        res = getattr(hooks, action)()
        messagebox.showinfo("Toolshed", json.dumps(res, indent=2), parent=self)
        self.goto_refresh("tutorial")

    def _refresh_nav_marks(self):
        pass  # nav labels are static; library + category pages re-read deploy state on open

    # ---- environment + audit
    def page_environment(self):
        self.header("Environment", "What this PC has for each Toolshed backend. Required items gate every "
                                   "skill; optional ones unlock specific skills.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("environment")).pack(side="left")
        ttk.Button(bar, text="Install PyYAML", command=lambda: self.install("pyyaml")).pack(side="left", padx=6)
        ttk.Button(bar, text="Install psutil", command=lambda: self.install("psutil")).pack(side="left")
        ttk.Button(bar, text="Open config folder", command=lambda: open_path(ROOT / "config")).pack(side="left", padx=6)
        tree = ttk.Treeview(self.main, style="Data.Treeview", columns=("status", "level", "detail"), show="tree headings")
        tree.heading("#0", text="Check")
        tree.heading("status", text="Status")
        tree.heading("level", text="Level")
        tree.heading("detail", text="Detail")
        tree.column("#0", width=160)
        tree.column("status", width=90, anchor="center")
        tree.column("level", width=90, anchor="center")
        tree.column("detail", width=600)
        tree.tag_configure("ok", foreground=C["ok"])
        tree.tag_configure("bad", foreground=C["bad"])
        tree.tag_configure("opt", foreground=C["muted"])
        for c in rt.environment_report():
            tag = "ok" if c["ok"] else ("opt" if c["level"] == "optional" else "bad")
            tree.insert("", "end", text=c["label"], values=("ok" if c["ok"] else "missing", c["level"], c["detail"]),
                        tags=(tag,))
        tree.pack(fill="both", expand=True, padx=28, pady=(6, 24))

    def page_audit(self):
        self.header("Audit log", "Every dispatch and permission decision, newest first. The file is append-only.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("audit")).pack(side="left")
        log = ROOT / "logs" / "audit.log.jsonl"
        ttk.Button(bar, text="Open log file", command=lambda: open_path(log) if log.exists() else None).pack(
            side="left", padx=6)
        cols = ("actor", "action", "result", "target")
        tree = ttk.Treeview(self.main, style="Data.Treeview", columns=cols, show="tree headings")
        tree.heading("#0", text="Time")
        tree.column("#0", width=165)
        for col, w in zip(cols, (120, 160, 300, 180)):
            tree.heading(col, text=col.capitalize())
            tree.column(col, width=w)
        tree.tag_configure("bad", foreground=C["bad"])
        for e in reversed(rt.tc.audit_query(limit=500)):
            result = e.get("outcome") or e.get("decision") or ""
            if e.get("decision") and e.get("outcome") is None:
                result = f"{e['decision']}: {e.get('reason') or e.get('rationale') or ''}".rstrip(": ")
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("timestamp", 0)))
            bad = result.startswith("ERR") or result.startswith("deny") or result in ("error", "timeout")
            tree.insert("", "end", text=ts, values=(e.get("actor", ""), e.get("action", ""), result,
                                                    e.get("machine") or e.get("target") or ""),
                        tags=("bad",) if bad else ())
        tree.pack(fill="both", expand=True, padx=28, pady=(6, 24))

    # ---- Notebook: Sources
    def page_sources(self):
        self.header("Sources", "Ingest files, URLs, YouTube videos, GitHub repos. Chunk, embed, index, and search.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("notebook:sources")).pack(side="left")
        ttk.Button(bar, text="Ingest File", command=self._sources_ingest_file).pack(side="left", padx=4)
        ttk.Button(bar, text="Ingest URL", command=self._sources_ingest_url).pack(side="left", padx=4)
        ttk.Button(bar, text="Ingest YouTube", command=self._sources_ingest_youtube).pack(side="left", padx=4)
        ttk.Button(bar, text="Ingest GitHub", command=self._sources_ingest_github).pack(side="left", padx=4)
        ttk.Button(bar, text="Search", command=self._sources_search_dialog).pack(side="left", padx=4)
        ttk.Button(bar, text="Reindex All", command=self._sources_reindex).pack(side="left", padx=4)

        tree = ttk.Treeview(self.main, style="Data.Treeview", columns=("type", "chunks", "created"), show="tree headings")
        tree.heading("#0", text="Source")
        tree.heading("type", text="Type")
        tree.column("type", width=100, anchor="center")
        tree.heading("chunks", text="Chunks")
        tree.column("chunks", width=80, anchor="center")
        tree.heading("created", text="Created")
        tree.column("created", width=180)
        tree.pack(fill="both", expand=True, padx=28, pady=(6, 24))
        self._sources_refresh_tree(tree)

    def _sources_refresh_tree(self, tree):
        for i in tree.get_children():
            tree.delete(i)
        res = rt.dispatch("source_manager", {"operation": "list_sources"})
        if res.get("status") == "ok":
            for s in res.get("topics", []):
                created = time.strftime("%Y-%m-%d %H:%M", time.localtime(s.get("created_at", 0))) if s.get("created_at") else ""
                tree.insert("", "end", text=s.get("topic", ""), values=(s.get("type", ""), s.get("message_count", 0), created))

    def _sources_ingest_file(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(title="Select file to ingest", filetypes=[
            ("All supported", "*.pdf *.docx *.txt *.md *.py *.js *.ts *.json *.yaml *.yml *.csv *.html *.xml *.rtf"),
            ("All files", "*.*")])
        if not path:
            return
        self._sources_do_ingest("ingest_file", path=path)

    def _sources_ingest_url(self):
        top = tk.Toplevel(self)
        top.title("Ingest URL")
        top.geometry("480x180")
        top.configure(bg=C["card"])
        tk.Label(top, text="URL:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        url_var = tk.StringVar()
        ttk.Entry(top, textvariable=url_var, width=60).pack(padx=12, fill="x")
        def do():
            url = url_var.get().strip()
            if url:
                self._sources_do_ingest("ingest_url", url=url)
            top.destroy()
        ttk.Button(top, text="Ingest", command=do).pack(pady=12)

    def _sources_ingest_youtube(self):
        top = tk.Toplevel(self)
        top.title("Ingest YouTube")
        top.geometry("480x180")
        top.configure(bg=C["card"])
        tk.Label(top, text="Video ID or URL:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        vid_var = tk.StringVar()
        ttk.Entry(top, textvariable=vid_var, width=60).pack(padx=12, fill="x")
        def do():
            vid = vid_var.get().strip()
            if vid:
                self._sources_do_ingest("ingest_youtube", video_id=vid)
            top.destroy()
        ttk.Button(top, text="Ingest", command=do).pack(pady=12)

    def _sources_ingest_github(self):
        top = tk.Toplevel(self)
        top.title("Ingest GitHub Repository")
        top.geometry("520x260")
        top.configure(bg=C["card"])
        tk.Label(top, text="Repository URL:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        url_var = tk.StringVar()
        ttk.Entry(top, textvariable=url_var, width=60).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Branch:", bg=C["card"]).pack(anchor="w", padx=12)
        branch_var = tk.StringVar(value="main")
        ttk.Entry(top, textvariable=branch_var, width=20).pack(anchor="w", padx=12, pady=(0, 8))
        tk.Label(top, text="File patterns (comma-separated):", bg=C["card"]).pack(anchor="w", padx=12)
        patterns_var = tk.StringVar(value="*.py,*.js,*.ts,*.md,*.txt,*.json,*.yaml,*.yml")
        ttk.Entry(top, textvariable=patterns_var, width=60).pack(padx=12, fill="x", pady=(0, 8))
        def do():
            url = url_var.get().strip()
            branch = branch_var.get().strip() or "main"
            patterns = [p.strip() for p in patterns_var.get().split(",") if p.strip()]
            if url:
                self._sources_do_ingest("ingest_github", repo_url=url, branch=branch, file_patterns=patterns)
            top.destroy()
        ttk.Button(top, text="Ingest", command=do).pack(pady=12)

    def _sources_do_ingest(self, operation, **kwargs):
        def done(res):
            if res.get("status") == "ok":
                messagebox.showinfo("Toolshed", f"Source ingested: {res.get('source_id', '')}", parent=self)
                self.goto_refresh("notebook:sources")
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        self.run_async(lambda: rt.dispatch("source_manager", {"operation": operation, **kwargs}), done)

    def _sources_search_dialog(self):
        top = tk.Toplevel(self)
        top.title("Search Sources")
        top.geometry("600x400")
        top.configure(bg=C["card"])
        tk.Label(top, text="Query:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        query_var = tk.StringVar()
        ttk.Entry(top, textvariable=query_var, width=70).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Top K:", bg=C["card"]).pack(anchor="w", padx=12)
        top_k_var = tk.IntVar(value=10)
        ttk.Spinbox(top, from_=1, to=100, textvariable=top_k_var, width=10).pack(anchor="w", padx=12, pady=(0, 8))
        ttk.Checkbutton(top, text="Hybrid (vector + BM25)", variable=tk.BooleanVar(value=True)).pack(anchor="w", padx=12, pady=(0, 8))
        def do():
            query = query_var.get().strip()
            if not query:
                return
            res = rt.dispatch("source_manager", {"operation": "search", "query": query, "top_k": top_k_var.get(), "hybrid": True})
            top.destroy()
            if res.get("status") == "ok":
                self.popup_json(f"Search: {query}", res)
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        ttk.Button(top, text="Search", command=do).pack(pady=12)

    def _sources_reindex(self):
        if not messagebox.askyesno("Toolshed", "Rebuild the entire FAISS/BM25 index from all chunks?", parent=self):
            return
        def done(res):
            messagebox.showinfo("Toolshed", "Reindexed" if res.get("status") == "ok" else f"Failed: {res.get('message', '')}", parent=self)
            self.goto_refresh("notebook:sources")
        self.run_async(lambda: rt.dispatch("source_manager", {"operation": "reindex"}), done)

    # ---- Notebook: Agents
    def page_agents_notebook(self):
        self.header("Agents", "Spawn and manage specialized AI agents with shared context and tool access.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("notebook:agents")).pack(side="left")
        ttk.Button(bar, text="Spawn Agent", command=self._agents_spawn).pack(side="left", padx=4)

        tree = ttk.Treeview(self.main, style="Data.Treeview", columns=("persona", "status", "tools", "tokens", "cost"), show="tree headings")
        tree.heading("#0", text="Agent ID")
        tree.heading("persona", text="Persona")
        tree.column("persona", width=100)
        tree.heading("status", text="Status")
        tree.column("status", width=80, anchor="center")
        tree.heading("tools", text="Tools")
        tree.column("tools", width=120)
        tree.heading("tokens", text="Tokens")
        tree.column("tokens", width=80, anchor="center")
        tree.heading("cost", text="Cost (USD)")
        tree.column("cost", width=100, anchor="center")
        tree.pack(fill="both", expand=True, padx=28, pady=(6, 24))
        self._agents_refresh_tree(tree)

    def _agents_refresh_tree(self, tree):
        for i in tree.get_children():
            tree.delete(i)
        res = rt.dispatch("agent_orchestrator", {"operation": "list_agents"})
        if res.get("status") == "ok":
            for a in res.get("agents", []):
                tools_str = ", ".join(a.get("tools", [])) if a.get("tools") else ""
                tokens = a.get("tokens_used", 0)
                cost = a.get("cost_usd", 0.0)
                tree.insert("", "end", text=a.get("agent_id", ""),
                           values=(a.get("persona", ""), a.get("status", ""), tools_str,
                                   f"{tokens:,}", f"${cost:.4f}"))

    def _agents_spawn(self):
        top = tk.Toplevel(self)
        top.title("Spawn Agent")
        top.geometry("520x380")
        top.configure(bg=C["card"])
        from agents.runtime.toolshed_runtime import discover_skills
        skills = list(discover_skills().keys())
        
        tk.Label(top, text="Agent ID:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        agent_id_var = tk.StringVar(value=f"agent-{int(time.time())%10000:04d}")
        ttk.Entry(top, textvariable=agent_id_var, width=40).pack(padx=12, fill="x", pady=(0, 8))
        
        tk.Label(top, text="Persona:", bg=C["card"]).pack(anchor="w", padx=12)
        persona_var = tk.StringVar(value="researcher")
        persona_combo = ttk.Combobox(top, textvariable=persona_var, values=["researcher", "coder", "critic", "synthesizer", "planner", "custom"], state="readonly", width=20)
        persona_combo.pack(padx=12, fill="x", pady=(0, 8))
        
        tk.Label(top, text="Custom Prompt (for custom persona):", bg=C["card"]).pack(anchor="w", padx=12)
        custom_prompt = tk.Text(top, height=4, width=50, bg=C["code"], fg=C["text"])
        custom_prompt.pack(padx=12, fill="x", pady=(0, 8))
        
        tk.Label(top, text="Tools (select):", bg=C["card"]).pack(anchor="w", padx=12)
        tool_vars = {}
        tool_frame = tk.Frame(top, bg=C["card"])
        tool_frame.pack(fill="x", padx=12, pady=(0, 8))
        for i, skill in enumerate(sorted(skills)):
            var = tk.BooleanVar()
            tool_vars[skill] = var
            row = i // 3
            col = i % 3
            ttk.Checkbutton(tool_frame, text=skill, variable=var).grid(row=row, column=col, sticky="w", padx=4, pady=2)

        def do():
            aid = agent_id_var.get().strip()
            persona = persona_var.get()
            tools = [s for s, v in tool_vars.items() if v.get()]
            if not aid or not persona:
                messagebox.showerror("Toolshed", "Agent ID and persona required", parent=top)
                return
            if persona == "custom" and not custom_prompt.get("1.0", "end").strip():
                messagebox.showerror("Toolshed", "Custom prompt required for custom persona", parent=top)
                return
            res = rt.dispatch("agent_orchestrator", {
                "operation": "spawn_agent", "agent_id": aid, "persona": persona,
                "custom_prompt": custom_prompt.get("1.0", "end").strip() if persona == "custom" else "",
                "tools": tools
            })
            top.destroy()
            if res.get("status") == "ok":
                messagebox.showinfo("Toolshed", f"Agent spawned: {aid}", parent=self)
                self.goto_refresh("notebook:agents")
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        ttk.Button(top, text="Spawn", command=do).pack(pady=12)

    # ---- Notebook: Workspaces
    def page_workspaces(self):
        self.header("Workspaces", "Create and manage collaborative workspaces with sources, agents, and live staging areas.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("notebook:workspaces")).pack(side="left")
        ttk.Button(bar, text="Create Workspace", command=self._workspaces_create).pack(side="left", padx=4)

        tree = ttk.Treeview(self.main, style="Data.Treeview", columns=("owner", "status", "sources", "agents", "updated"), show="tree headings")
        tree.heading("#0", text="Workspace")
        tree.heading("owner", text="Owner")
        tree.column("owner", width=100)
        tree.heading("status", text="Status")
        tree.column("status", width=80, anchor="center")
        tree.heading("sources", text="Sources")
        tree.column("sources", width=70, anchor="center")
        tree.heading("agents", text="Agents")
        tree.column("agents", width=70, anchor="center")
        tree.heading("updated", text="Updated")
        tree.column("updated", width=180)
        tree.pack(fill="both", expand=True, padx=28, pady=(6, 24))
        self._workspaces_refresh_tree(tree)

    def _workspaces_refresh_tree(self, tree):
        for i in tree.get_children():
            tree.delete(i)
        res = rt.dispatch("workspace_manager", {"operation": "list"})
        if res.get("status") == "ok":
            for ws in res.get("workspaces", []):
                updated = time.strftime("%Y-%m-%d %H:%M", time.localtime(ws.get("updated_at", 0))) if ws.get("updated_at") else ""
                tree.insert("", "end", text=ws.get("name", ""),
                           values=(ws.get("owner", ""), ws.get("status", ""),
                                   ws.get("source_count", 0), ws.get("agent_count", 0), updated))

    def _workspaces_create(self):
        top = tk.Toplevel(self)
        top.title("Create Workspace")
        top.geometry("500x300")
        top.configure(bg=C["card"])
        tk.Label(top, text="Workspace ID:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        ws_id_var = tk.StringVar(value=f"ws-{int(time.time())%10000:04d}")
        ttk.Entry(top, textvariable=ws_id_var, width=40).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Name:", bg=C["card"]).pack(anchor="w", padx=12)
        name_var = tk.StringVar(value="New Workspace")
        ttk.Entry(top, textvariable=name_var, width=40).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Description:", bg=C["card"]).pack(anchor="w", padx=12)
        desc = tk.Text(top, height=4, width=50, bg=C["code"], fg=C["text"])
        desc.pack(padx=12, fill="x", pady=(0, 8))
        def do():
            ws_id = ws_id_var.get().strip()
            name = name_var.get().strip()
            desc_text = desc.get("1.0", "end").strip()
            if not ws_id or not name:
                messagebox.showerror("Toolshed", "Workspace ID and name required", parent=top)
                return
            res = rt.dispatch("workspace_manager", {"operation": "create", "workspace_id": ws_id, "name": name, "description": desc_text})
            top.destroy()
            if res.get("status") == "ok":
                messagebox.showinfo("Toolshed", f"Workspace created: {ws_id}", parent=self)
                self.goto_refresh("notebook:workspaces")
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        ttk.Button(top, text="Create", command=do).pack(pady=12)

    # ---- Notebook: Studio
    def page_studio(self):
        self.header("Studio", "Generate studio-quality productions from workspace sources using multi-agent orchestration.")
        bar = tk.Frame(self.main, bg=C["bg"])
        bar.pack(fill="x", padx=28, pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.goto_refresh("notebook:studio")).pack(side="left")
        ttk.Button(bar, text="List Templates", command=self._studio_list_templates).pack(side="left", padx=4)
        ttk.Button(bar, text="Create Template", command=self._studio_create_template).pack(side="left", padx=4)

        nb = ttk.Notebook(self.main)
        nb.pack(fill="both", expand=True, padx=28, pady=(6, 24))

        # Generate tab
        gen_tab = tk.Frame(nb, bg=C["card"])
        nb.add(gen_tab, text="Generate")
        self._studio_build_generate_tab(gen_tab)

        # Preview tab
        prev_tab = tk.Frame(nb, bg=C["card"])
        nb.add(prev_tab, text="Preview")
        self._studio_build_preview_tab(prev_tab)

        # Templates tab
        tmpl_tab = tk.Frame(nb, bg=C["card"])
        nb.add(tmpl_tab, text="Templates")
        self._studio_build_templates_tab(tmpl_tab)

    def _studio_list_templates(self):
        res = rt.dispatch("studio_producer", {"operation": "list_templates"})
        if res.get("status") == "ok":
            self.popup_json("Templates", res)

    def _studio_create_template(self):
        top = tk.Toplevel(self)
        top.title("Create Template")
        top.geometry("600x500")
        top.configure(bg=C["card"])
        tk.Label(top, text="Template ID:", bg=C["card"]).pack(anchor="w", padx=12, pady=(12, 4))
        tid_var = tk.StringVar(value=f"custom-{int(time.time())%10000:04d}")
        ttk.Entry(top, textvariable=tid_var, width=40).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Name:", bg=C["card"]).pack(anchor="w", padx=12)
        name_var = tk.StringVar()
        ttk.Entry(top, textvariable=name_var, width=40).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Category:", bg=C["card"]).pack(anchor="w", padx=12)
        cat_var = tk.StringVar(value="custom")
        ttk.Combobox(top, textvariable=cat_var, values=["audio", "education", "reference", "business", "analysis", "content", "custom"], width=20).pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Description:", bg=C["card"]).pack(anchor="w", padx=12)
        desc = tk.Text(top, height=3, width=50, bg=C["code"], fg=C["text"])
        desc.pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Parameters JSON:", bg=C["card"]).pack(anchor="w", padx=12)
        params = tk.Text(top, height=4, width=50, bg=C["code"], fg=C["text"])
        params.pack(padx=12, fill="x", pady=(0, 8))
        tk.Label(top, text="Template (Jinja2):", bg=C["card"]).pack(anchor="w", padx=12)
        tmpl = tk.Text(top, height=10, width=50, bg=C["code"], fg=C["text"])
        tmpl.pack(padx=12, fill="both", expand=True, pady=(0, 8))
        def do():
            tid = tid_var.get().strip()
            if not tid:
                messagebox.showerror("Toolshed", "Template ID required", parent=top)
                return
            res = rt.dispatch("studio_producer", {
                "operation": "create_template", "template_id": tid,
                "template_name": name_var.get(), "template_category": cat_var.get(),
                "template_description": desc.get("1.0", "end").strip(),
                "parameters": json.loads(params.get("1.0", "end").strip() or "{}"),
                "template_content": tmpl.get("1.0", "end").strip()
            })
            top.destroy()
            if res.get("status") == "ok":
                messagebox.showinfo("Toolshed", f"Template created: {tid}", parent=self)
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        ttk.Button(top, text="Create", command=do).pack(pady=12)

    def _studio_build_generate_tab(self, tab):
        left = tk.Frame(tab, bg=C["card"])
        left.pack(side="left", fill="y", padx=12, pady=12)
        right = tk.Frame(tab, bg=C["card"])
        right.pack(side="right", fill="both", expand=True, padx=12, pady=12)

        tk.Label(left, text="Template:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(0, 4))
        res = rt.dispatch("studio_producer", {"operation": "list_templates"})
        tmpl_ids = [t["template_id"] for t in res.get("templates", [])] if res.get("status") == "ok" else []
        tmpl_var = tk.StringVar(value=tmpl_ids[0] if tmpl_ids else "")
        tmpl_combo = ttk.Combobox(left, textvariable=tmpl_var, values=tmpl_ids, state="readonly", width=25)
        tmpl_combo.pack(fill="x", pady=(0, 8))
        
        tk.Label(left, text="Workspace:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(8, 4))
        ws_result = rt.dispatch("workspace_manager", {"operation": "list"})
        ws_ids = [w["workspace_id"] for w in ws_result.get("workspaces", [])] if ws_result.get("status") == "ok" else []
        ws_var = tk.StringVar(value=ws_ids[0] if ws_ids else "")
        ws_combo = ttk.Combobox(left, textvariable=ws_var, values=ws_ids, state="readonly", width=25)
        ws_combo.pack(fill="x", pady=(0, 8))
        
        tk.Label(left, text="Source IDs (optional, comma-separated):", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(8, 4))
        src_var = tk.StringVar()
        ttk.Entry(left, textvariable=src_var, width=30).pack(fill="x", pady=(0, 8))
        
        tk.Label(left, text="Parameters (JSON):", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(8, 4))
        params_text = tk.Text(left, height=8, width=35, bg=C["code"], fg=C["text"])
        params_text.insert("1.0", json.dumps({"topic": "AI Agents"}, indent=2))
        params_text.pack(fill="x", pady=(0, 8))
        
        tk.Label(left, text="Output Format:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(8, 4))
        fmt_var = tk.StringVar(value="markdown")
        ttk.Combobox(left, textvariable=fmt_var, values=["markdown", "html", "pdf", "audio"], state="readonly", width=15).pack(fill="x", pady=(0, 8))
        
        def do_generate():
            try:
                params = json.loads(params_text.get("1.0", "end").strip() or "{}")
            except json.JSONDecodeError as e:
                messagebox.showerror("Toolshed", f"Invalid JSON: {e}", parent=self)
                return
            res = rt.dispatch("studio_producer", {
                "operation": "generate",
                "template_id": tmpl_var.get(),
                "workspace_id": ws_var.get() or None,
                "source_ids": [s.strip() for s in src_var.get().split(",") if s.strip()] if src_var.get() else None,
                "parameters": params,
                "format": fmt_var.get()
            })
            if res.get("status") == "ok":
                self.popup_json("Production Generated", res)
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)

        ttk.Button(left, text="Generate", style="Accent.TButton", command=do_generate).pack(fill="x", pady=(8, 0))
        ttk.Button(left, text="Preview", command=lambda: self._studio_preview(tmpl_var.get(), ws_var.get(), src_var.get(), json.loads(params_text.get("1.0", "end").strip() or "{}"))).pack(fill="x", pady=4)

        # Right side - output
        tk.Label(right, text="Output:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w")
        out_wrap, out_txt = self.text_box(right, "", height=25, mono=False, readonly=True)
        out_wrap.pack(fill="both", expand=True)

    def _studio_preview(self, template_id, workspace_id, source_ids, params):
        res = rt.dispatch("studio_producer", {
            "operation": "preview", "template_id": template_id,
            "workspace_id": workspace_id or None,
            "source_ids": [s.strip() for s in source_ids.split(",") if s.strip()] if source_ids else None,
            "parameters": params
        })
        if res.get("status") == "ok":
            self.popup_json("Preview", res)

    def _studio_build_preview_tab(self, tab):
        left = tk.Frame(tab, bg=C["card"])
        left.pack(side="left", fill="y", padx=12, pady=12)
        right = tk.Frame(tab, bg=C["card"])
        right.pack(side="right", fill="both", expand=True, padx=12, pady=12)
        
        tk.Label(left, text="Template:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(0, 4))
        res = rt.dispatch("studio_producer", {"operation": "list_templates"})
        tmpl_ids = [t["template_id"] for t in res.get("templates", [])] if res.get("status") == "ok" else []
        tmpl_var = tk.StringVar(value=tmpl_ids[0] if tmpl_ids else "")
        ttk.Combobox(left, textvariable=tmpl_var, values=tmpl_ids, state="readonly", width=25).pack(fill="x", pady=(0, 8))
        
        ws_result = rt.dispatch("workspace_manager", {"operation": "list"})
        ws_ids = [w["workspace_id"] for w in ws_result.get("workspaces", [])] if ws_result.get("status") == "ok" else []
        ws_var = tk.StringVar(value=ws_ids[0] if ws_ids else "")
        ttk.Combobox(left, textvariable=ws_var, values=ws_ids, state="readonly", width=25).pack(fill="x", pady=(0, 8))
        
        src_var = tk.StringVar()
        tk.Label(left, text="Source IDs (optional, comma-separated):", bg=C["card"]).pack(anchor="w", pady=(8, 4))
        ttk.Entry(left, textvariable=src_var, width=30).pack(fill="x", pady=(0, 8))
        
        tk.Label(left, text="Parameters (JSON):", bg=C["card"]).pack(anchor="w", pady=(8, 4))
        params_text = tk.Text(left, height=8, width=35, bg=C["code"], fg=C["text"])
        params_text.insert("1.0", json.dumps({"topic": "AI Agents"}, indent=2))
        params_text.pack(fill="x", pady=(0, 8))
        
        def do_preview():
            try:
                params = json.loads(params_text.get("1.0", "end").strip() or "{}")
            except json.JSONDecodeError as e:
                messagebox.showerror("Toolshed", f"Invalid JSON: {e}", parent=self)
                return
            res = rt.dispatch("studio_producer", {
                "operation": "preview", "template_id": tmpl_var.get(),
                "workspace_id": ws_var.get() or None,
                "source_ids": [s.strip() for s in src_var.get().split(",") if s.strip()] if src_var.get() else None,
                "parameters": params
            })
            if res.get("status") == "ok":
                self.popup_json("Preview", res)
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        
        ttk.Button(left, text="Preview", style="Accent.TButton", command=do_preview).pack(fill="x", pady=(8, 0))
        
        # Right side preview output
        tk.Label(right, text="Preview Output:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w")
        out_wrap, out_txt = self.text_box(right, "", height=25, mono=False, readonly=True)
        out_wrap.pack(fill="both", expand=True)

    def _studio_build_templates_tab(self, tab):
        left = tk.Frame(tab, bg=C["card"])
        left.pack(side="left", fill="y", padx=12, pady=12)
        right = tk.Frame(tab, bg=C["card"])
        right.pack(side="right", fill="both", expand=True, padx=12, pady=12)

        tk.Label(left, text="Templates:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w")
        tree = ttk.Treeview(left, style="Data.Treeview", columns=("category", "builtin"), show="tree headings")
        tree.heading("#0", text="Template")
        tree.heading("category", text="Category")
        tree.column("category", width=80)
        tree.heading("builtin", text="Builtin")
        tree.column("builtin", width=60, anchor="center")
        tree.pack(fill="both", expand=True, pady=(4, 0))
        
        res = rt.dispatch("studio_producer", {"operation": "list_templates"})
        if res.get("status") == "ok":
            for t in res.get("templates", []):
                tree.insert("", "end", text=t["name"], values=(t["category"], "yes" if t.get("builtin") else "no"))
        
        tk.Label(left, text="Create New Template:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w", pady=(12, 4))
        ttk.Button(left, text="Create Template", command=self._studio_create_template).pack(fill="x")
        ttk.Button(left, text="Delete Template", command=self._studio_delete_template).pack(fill="x", pady=4)
        
        # Right side - template details
        tk.Label(right, text="Template Details:", bg=C["card"], font=(UI, 10, "bold")).pack(anchor="w")
        detail_wrap, detail_txt = self.text_box(right, "", height=25, mono=False, readonly=True)
        detail_wrap.pack(fill="both", expand=True)
        
        def on_select(event):
            sel = tree.selection()
            if sel:
                tid = tree.item(sel[0])["text"]
                t = _load_template(tid)
                if t:
                    self.set_text(detail_txt, json.dumps(t, indent=2))
        tree.bind("<<TreeviewSelect>>", on_select)

    def _studio_delete_template(self):
        top = tk.Toplevel(self)
        top.title("Delete Template")
        top.geometry("400x150")
        top.configure(bg=C["card"])
        res = rt.dispatch("studio_producer", {"operation": "list_templates"})
        tmpl_ids = [t["template_id"] for t in res.get("templates", []) if not t.get("builtin")] if res.get("status") == "ok" else []
        if not tmpl_ids:
            messagebox.showinfo("Toolshed", "No custom templates to delete", parent=top)
            top.destroy()
            return
        tk.Label(top, text="Select template to delete:", bg=C["card"]).pack(anchor="w", padx=12, pady=12)
        tid_var = tk.StringVar(value=tmpl_ids[0])
        ttk.Combobox(top, textvariable=tid_var, values=tmpl_ids, state="readonly", width=35).pack(padx=12, fill="x", pady=(0, 12))
        def do():
            res = rt.dispatch("studio_producer", {"operation": "delete_template", "template_id": tid_var.get()})
            top.destroy()
            if res.get("status") == "ok":
                messagebox.showinfo("Toolshed", "Template deleted", parent=self)
            else:
                messagebox.showerror("Toolshed", res.get("message", "Unknown error"), parent=self)
        ttk.Button(top, text="Delete", command=do).pack(pady=12)

def _load_template(template_id: str):
    path = Path(__file__).resolve().parents[1] / "state" / "stores" / "studio_producer" / "templates" / f"{template_id}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None


def main():
    try:
        Launcher().mainloop()
    except Exception:
        log = ROOT / "logs" / "launcher_error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Toolshed", f"The launcher hit an error. Details were saved to:\n{log}")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
