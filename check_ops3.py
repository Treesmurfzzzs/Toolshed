with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx_main = content.find('if __name__ == "__main__":')
print(f'Main block at index: {idx_main}')

run_start_idx = content.find('def run(req):')
print(f'Run starts at index: {run_start_idx}')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
lines = run_body.split('\n')

for i, line in enumerate(run_body.split('\n')):
    if 'if op' in line and ('==' in line or 'in' in line):
        indent = len(line) - len(line.lstrip())
        print(f'Line: {line.strip()[:80]} (indent: {len(line) - len(line.lstrip())})')
    if 'def run' in line:
        print(f'run def: indent {len(line) - len(line.lstrip())}')
    if 'if __name__' in line:
        print(f'main at: {line.strip()}')