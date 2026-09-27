from pathlib import Path
import sys
p = Path(__file__)
print("file:", __file__)
print("resolved:", p.resolve())
print("parents[2]:", p.resolve().parents[2])
print("parents[2].parent:", p.resolve().parents[2].parent)
sys.path.insert(0, str(p.resolve().parents[2] / "_lib"))
sys.path.insert(0, str(p.resolve().parents[2].parent))
print("sys.path:", sys.path[:3])
from agents.runtime.toolshed_runtime import dispatch
print("import ok")