with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The run function should be a single if/elif chain
# Find the run function and main block
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

print(f'Run function length: {len(run_function)}')
print(f'Run body starts with: {run_body[:100]}')
print(f'Run function ends with: {run_body[-500:]}')

# The issue: the run function should be a single if/elif chain
# But currently it has a premature return in create_session, then module-level code
# We need to restructure as a proper if/elif chain

# Let's check the structure
lines = content.split('\n')
in_run = False
for i, line in enumerate(content.split('\n')):
    if 'def run(req):' in line and line.strip().startswith('def run'):
        print(f'Run starts at line {i+1}')
    if 'if op in ("create_session", "list_sessions"):' in line:
        indent = len(line) - len(line.lstrip())
        print(f'Critical if at line {i+1}: indent={len(line) - len(line.lstrip())}')
    if 'else:' in line and i > 280:
        print(f'Else at line {i+1}: indent={len(line) - len(line.lstrip())}')

print("Analysis complete")