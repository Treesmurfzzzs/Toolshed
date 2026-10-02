with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if 'if op in ("create_session", "list_sessions"):' in line:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')
    if 'else:' in line and i > 280:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')