with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Find the run function and the problematic block
for i, line in enumerate(lines):
    if 'if op in ("create_session", "list_sessions"):' in line:
        print(f'Line {i+1}: if op in (indent: {len(line) - len(line.lstrip())})')
    if 'else:' in line and '    else:' in line:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')
    if 'actor = os.environ.get' in line:
        print(f'actor = at line {i+1} (indent: {len(line) - len(line.lstrip())})')
    if 'if op == "create_session":' in line:
        print(f'if op == create_session at line {i+1} (indent: {len(line) - len(line.lstrip())})')