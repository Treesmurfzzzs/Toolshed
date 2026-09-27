"""Launcher page modules.

Each module in this folder (not starting with "_") may define PAGES, a list of
dicts:

    {"iid": "windows", "label": "Windows", "parent": None, "open": False, "build": callable(app)}

The launcher adds every page to its sidebar (parents listed before children)
and calls build(app) to draw the page into app.main when it is selected, so a
page is added by dropping a file in here - toolshed_launcher.pyw doesn't have
to change. Pages use the launcher's helpers (app.header, app.card,
app.text_box, app.run_async, app.goto ...) and its colours via app.theme.

A module that fails to import still shows up, as a page saying why.
"""
import importlib
import pkgutil
import traceback


def load():
    pages = []
    for module in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if module.name.startswith("_"):
            continue
        try:
            imported = importlib.import_module(f"{__name__}.{module.name}")
        except Exception:   # never let one page break the launcher
            detail = traceback.format_exc(limit=3)
            pages.append({"iid": f"page-error:{module.name}", "label": f"{module.name} (failed)", "parent": None,
                          "build": lambda app, n=module.name, d=detail: app.header(n, f"This page failed to load:\n{d}")})
            continue
        pages.extend(getattr(imported, "PAGES", []))
    return pages
