import sys
sys.path.insert(0, '.')
from skills.local.scripts import think_tank
import inspect
src = inspect.getsource(think_tank.run)
# Find the propose_idea handler
for i, line in enumerate(src.split('\n')):
    if 'propose_idea' in line and ('==' in line or '==' in line):
        print(f'Line {i+1}: {line.strip()}')
    if 'elif op == "propose_idea":' in line:
        print(f'Found elif propose_idea at line')
    if 'if op == "propose_idea":' in line:
        print(f'Found if propose_idea at line')