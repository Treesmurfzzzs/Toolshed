with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

for i in range(275, 310):
    line = lines[i].rstrip()
    indent = len(lines[i]) - len(lines[i].lstrip())
    print(f'{i+1}: [indent={indent}] {lines[i].rstrip()}')