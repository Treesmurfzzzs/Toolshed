with open('skills/local/scripts/think_tank.py', 'r') as f:
    lines = f.readlines()

# Fix lines 769-775 (0-indexed 768-774)
# Line 769 (idx 768): return tc.ok(**deployment) -> indent 8
# Line 771: return tc.err... -> indent 4
# Lines 772-771: blank lines
# Line 774: if __name__... at indent 0
# Line 775: tc.emit... at indent 4

lines = open('skills/local/scripts/think_tank.py', 'r').readlines()
lines[768] = '        return tc.ok(**deployment)\n'
lines[769] = '    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")\n'
lines[770] = '\n'
lines[770] = '\n'
lines[772] = 'if __name__ == "__main__":\n'
lines[774] = '    tc.emit_and_exit(run(tc.read_stdin_or_arg()))\n'

with open('skills/local/scripts/think_tank.py', 'w') as f:
    f.writelines(lines)

print('Fixed')