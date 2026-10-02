with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Find the problematic if/else block
for i, line in enumerate(lines):
    if 'if op in ("create_session", "list_sessions"):' in lines[i]:
        indent = len(lines[i]) - len(lines[i].lstrip())
        print(f'Line {i+1}: if op in... (indent: {len(lines[i]) - len(lines[i].lstrip())})')
    if 'else:' in lines[i] and i > 280:
        print(f'Line {i+1}: else: (indent: {len(lines[i]) - len(lines[i].lstrip())})')
    if 'if op == "create_session":' in lines[i]:
        print(f'Line {i+1}: if op == "create_session": (indent: {len(lines[i]) - len(lines[i].lstrip())})')
    if 'if op == "join_session":' in lines[i]:
        print(f'Line {i+1}: if op == "join_session" (indent: {len(lines[i]) - len(lines[i].lstrip())})')
    if 'if op == "leave_session":' in lines[i]:
        print(f'Line {i+1}: if op == "leave_session" (indent: {len(lines[i]) - len(lines[i].lstrip())})')
    if 'if op == "propose_idea":' in lines[i]:
        print(f'Line {i+1}: if op == "propose_idea" (indent: {len(lines[i]) - len(lines[i].lstrip())})')