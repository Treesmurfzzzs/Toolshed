with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The run function should contain ALL operation handling
# Currently, the code after the first return in create_session is at module level

# Let's rebuild the run function properly
# We'll extract the run function body and fix the indentation

with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# Find the run function and main block
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# The run function should contain ALL operation handling
# Currently, the code from "if op in ("create_session", "list_sessions"):" onwards is at module level
# It should be inside the run function (indented by 4 spaces)

# Let's rebuild the run function properly
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# The run function should contain everything from "def run(req):" to just before "if __name__ == '__main__':"
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

run_function = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

print(f'Run function length: {len(run_function)}')
print(f'Run function ends with: {run_function[-500:]}')

# The issue: the run function body has incorrect indentation
# All code inside the run function should be indented by 4 spaces
# But currently, after the first return in create_session, the code continues at module level

# Let's rebuild the run function properly
# We need to ensure ALL operation handling is inside the run function (indented by 4 spaces)

# Let's rebuild the run function properly
lines = content.split('\n')

# Find the run function start and the main block
run_start_line = None
main_line = None
for i, line in enumerate(content.split('\n')):
    if line.strip().startswith('def run(req):'):
        run_start_line = i
    if 'if __name__ == "__main__":' in line:
        main_line = i

print(f'Run function starts at line: {run_start_line + 1 if run_start_line else "not found"}')
print(f'Main block at line: {main_line + 1 if main_line else "not found"}')

# The run function should end before the main block
# Let's reconstruct the file properly

print("Done analyzing")