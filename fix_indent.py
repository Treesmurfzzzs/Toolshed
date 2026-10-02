with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Fix: indent lines 285-779 (1-indexed) by 4 spaces
# 0-indexed: lines 284-778
new_lines = []
for i, line in enumerate(lines):
    if 284 <= i < 779:  # Lines 285-779 (1-indexed) = indices 284-778
        if lines[i].strip() == '':
            new_lines.append(line)
        else:
            new_lines.append('    ' + line)
    else:
        new_lines.append(line)

with open('skills/local/scripts/think_tank.py', 'w') as f:
    f.writelines(lines)

print('Fixed indentation for lines 285-779')