"""Double-click to open the Toolshed launcher (no console window)."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "launcher" / "toolshed_launcher.pyw"), run_name="__main__")
