with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Fix line 770 (0-indexed 770): return tc.err... should be at indent 4
lines[770] = '    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")\n'

with open('skills/local/scripts/think_tank.py', 'w') as f:
    f.writelines(lines)

print('Fixed line 771')