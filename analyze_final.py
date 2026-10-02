import re

with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The issue: the run function body is not properly structured
# All operation handling should be inside the run function (indented by 4 spaces)
# But currently, the code after the first return in create_session is at module level

# Strategy: 
# 1. Find the run function start
# 2. Find the main block
# 3. Everything between def run(req): and if __name__ == "__main__" should be indented by 4 spaces
# 4. The current code has the operation handling at module level

# Let's rewrite the file properly
with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# Find the run function and main block
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# Extract the run function body
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# The run function should contain everything from 'def run(req):' to just before 'if __name__ == "__main__":'
run_function = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

# Check current structure
run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
lines = run_function.split('\n')

# Check indentation of operation checks
for i, line in enumerate(run_body.split('\n')):
    stripped = line.strip()
    if stripped.startswith(('if op', 'elif op', 'if op')):
        indent = len(line) - len(line.lstrip())
        print(f'Line: {line.strip()[:80]} (indent: {len(line) - len(line.lstrip())})')

print('---')

# The issue: the run function should contain ALL operation handling
# But currently, after the first return in create_session, the code continues at module level

# Let's rebuild the run function properly
# The run function should contain ALL operation handling logic
# And should end with a return for unknown operations

print("Analysis complete")