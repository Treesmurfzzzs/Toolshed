with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx_main = content.find('if __name__ == "__main__":')
idx_run = content.find('def run(req):')

print(f'Main at index: {idx_main}')
print(f'Run at: {content[:content.find("def run(req):")].count(chr(10)) + 1}')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
lines = content[:content.find('if __name__ == "__main__":')].split('\n')

for i, line in enumerate(content.split('\n')):
    if 'if op in ("create_session", "list_sessions"):' in line:
        indent = len(line) - len(line.lstrip())
        print(f'Line {i+1}: if op in... (indent: {len(line) - len(line.lstrip())})')
    if 'else:' in line and i > 280:
        print(f'Else at line {i+1}: {line.rstrip()} (indent: {len(line) - len(line.lstrip())})')
    if 'if op == "create_session":' in line:
        print(f'Line {i+1}: if op == "create_session" (indent: {len(line) - len(line.lstrip())})')