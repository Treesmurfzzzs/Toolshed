with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if 'def run' in line:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')
    if 'if op in ("create_session", "list_sessions"):' in line:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')
    if 'return tc.err' in line and 'unknown operation' in line:
        print(f'Line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')