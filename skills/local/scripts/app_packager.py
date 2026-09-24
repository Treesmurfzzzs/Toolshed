#!/usr/bin/env python3
"""app_packager - build a Python app into a standalone executable and a
ready-to-ship release folder + zip.

Generalised from the Skill Generation Pipeline's conlang_studio/build_exe.py
and package_release.py, which did exactly this for ConlangStudio.exe with the
app name, data folders and hidden imports hard-coded. Everything project-
specific is now a parameter. Uses PyInstaller from the same Python that runs
Toolshed (pip install pyinstaller).

Output layout (inside project_dir):
  dist/<name>[.exe]                         PyInstaller output
  release/<name>-<version>/                 exe + extra_files + VERSION.txt
  release/<name>-<version>.zip              the folder, zipped
"""
import os, shutil, subprocess, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _list(req, key):
    value = req.get(key) or []
    return value if isinstance(value, list) else [value]


def run(req):
    entry, name = req.get("entry"), req.get("name")
    if not entry or not name:
        return tc.err(tc.ERR_INVALID_INPUT, "entry (path to the app's main .py) and name are required")
    if not all(c.isalnum() or c in "-_." for c in name):
        return tc.err(tc.ERR_INVALID_INPUT, "name may only contain letters, digits, dash, underscore and dot")
    entry_path = Path(entry).expanduser().resolve()
    if not entry_path.is_file():
        return tc.err(tc.ERR_INVALID_INPUT, f"entry not found: {entry_path}")
    project = Path(req.get("project_dir") or entry_path.parent).expanduser().resolve()
    if not project.is_dir():
        return tc.err(tc.ERR_INVALID_INPUT, f"project_dir not found: {project}")
    # dist/ build/ release/ land in out_dir, else <local.build_root>/<name>, else the project
    build_root = tc.load_config_section("local.yaml", "local").get("build_root")
    out = req.get("out_dir") or (Path(build_root) / name if build_root else None)
    out = Path(out).expanduser().resolve() if out else project
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return tc.err(tc.ERR_INVALID_INPUT, f"cannot create out_dir {out}: {e}")
    version = str(req.get("version") or "0.0.0")
    exe_name = f"{name}.exe" if sys.platform.startswith("win") else name
    timeout = int(req.get("timeout_sec") or 840)
    log_tail = ""

    if not req.get("skip_build"):
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"PyInstaller isn't installed for {sys.executable}: pip install pyinstaller")
        sep = ";" if sys.platform.startswith("win") else ":"
        cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", name,
               "--distpath", str(out / "dist"), "--workpath", str(out / "build"),
               "--specpath", str(out / "build")]
        cmd.append("--onefile" if req.get("onefile", True) else "--onedir")
        if req.get("windowed", True):
            cmd.append("--windowed")
        if req.get("icon"):
            cmd += ["--icon", str(Path(req["icon"]).expanduser().resolve())]
        for item in _list(req, "add_data"):
            src, dest = (item.get("src"), item.get("dest", ".")) if isinstance(item, dict) else (item, ".")
            cmd += ["--add-data", f"{Path(src).expanduser().resolve()}{sep}{dest}"]
        for mod in _list(req, "hidden_imports"):
            cmd += ["--hidden-import", mod]
        for mod in _list(req, "collect_submodules"):
            cmd += ["--collect-submodules", mod]
        for mod in _list(req, "exclude_modules"):
            cmd += ["--exclude-module", mod]
        cmd.append(str(entry_path))
        try:
            proc = subprocess.run(cmd, cwd=str(project), capture_output=True, text=True, errors="replace",
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return tc.err(tc.ERR_TIMEOUT, f"PyInstaller exceeded {timeout}s")
        log_tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-25:])
        if proc.returncode != 0:
            return tc.err(tc.ERR_INVALID_INPUT, f"PyInstaller failed (exit {proc.returncode}):\n{log_tail}")

    built = out / "dist" / (exe_name if req.get("onefile", True) else name)
    if not built.exists():
        return tc.err(tc.ERR_INVALID_INPUT, f"built output not found at {built}")

    release = out / "release" / f"{name}-{version}"
    if release.exists():
        shutil.rmtree(release)
    release.mkdir(parents=True)
    if built.is_dir():
        shutil.copytree(built, release / name)
    else:
        shutil.copy2(built, release / built.name)
    missing = []
    for extra in _list(req, "extra_files"):
        src = Path(extra).expanduser()
        src = src if src.is_absolute() else project / src
        if src.is_file():
            shutil.copy2(src, release / src.name)
        else:
            missing.append(str(src))
    (release / "VERSION.txt").write_text(f"{version}\n", encoding="utf-8")

    zip_path = None
    if req.get("zip", True):
        zip_path = release.parent / f"{release.name}.zip"
        zip_path.unlink(missing_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(release):
                for f in files:
                    full = Path(root) / f
                    zf.write(full, Path(release.name) / full.relative_to(release))
    files = sorted(str(p.relative_to(release)) for p in release.rglob("*") if p.is_file())
    return tc.ok(exe_path=str(built), release_dir=str(release), zip_path=str(zip_path) if zip_path else None,
                 files=files, missing_extra_files=missing, build_log_tail=log_tail)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
