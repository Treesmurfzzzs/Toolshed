import re

with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The issue: the run function ends prematurely and the rest is at module level
# We need to indent all code from the first operation check to the end of the function by 4 spaces

# Find the run function start and the main block
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# The run function body is from 'def run(req):' to just before 'if __name__ == "__main__":'
run_start = content.find('def run(req):')
main_idx = content.find('if __name__ == "__main__":')

# Get the run function body
run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

# The issue: the operation handling code is at module level instead of inside run()
# We need to indent lines 285-778 by 4 spaces (they're currently at module level)

# Find the start of the problematic section
idx_if = content.find('if op in ("create_session", "list_sessions"):')
print(f'Critical if at index: {idx_if}')

# The problem: the if/else block at line 285 is at module level (indent 0)
# It should be inside the run function (indent 4)
# The run function ends at line 283 (the return in create_session)
# Then module-level code follows

# Let's fix by indenting lines 285-778 by 4 spaces
lines = content.split('\n')

# The run function ends at the return statement in create_session (line 283)
# But there's more code that should be inside the function

# Actually, looking at the structure:
# Line 283: return tc.ok(...)  <- end of create_session
# Line 284: blank
# Line 285: if op in ("create_session", "list_sessions"):  <- this should be inside run()
# The run function should continue with elif/elif chain for all operations

# The problem: the run function has an early return in create_session, but then continues at module level
# We need to restructure so all operations are in a single if/elif chain

# Let's rewrite the file properly
with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Find the run function start
run_start_line = None
for i, line in enumerate(lines):
    if line.strip().startswith('def run(req):'):
        run_start = i
        break

# Find the main block
main_line = None
for i, line in enumerate(lines):
    if 'if __name__ == "__main__":' in line:
        main_line = i
        break

print(f'Run starts at line {run_start + 1 if "run_start" in locals() else "?"}')
print(f'Main at line {main_line + 1 if main_line else "?"}')

# The run function should end before the main block
# Lines 285-778 should be indented by 4 spaces (inside the run function)
# But they're currently at module level

# Let's fix by indenting lines 285-778 (0-indexed 284-777) by 4 spaces
new_lines = []
for i, line in enumerate(lines):
    if 284 <= i < 779:  # Lines 285-779 (1-indexed)
        if lines[i].strip() == '':
            new_lines.append(line)
        else:
            lines[i] = '    ' + line
    new_lines.append(line)
else:
    new_lines.append(line)

with open('skills/local/scripts/think_tank.py', 'w') as f:
    f.writelines(new_lines)

print('Fixed indentation for lines 285-779')