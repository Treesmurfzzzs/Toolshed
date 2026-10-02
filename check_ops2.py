with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# Find all operation checks
import re
for m in re.finditer(r'(if|elif)\s+op', content):
    line_start = content.rfind('\n', 0, m.start()) + 1
    line_end = content.find('\n', m.start())
    if line_end == -1:
        line_end = len(content)
    line = content[m.start():line_end]
    indent = len(line) - len(line.lstrip())
    print(f'Pos {m.start()}: {line.strip()[:80]} (indent: {len(line) - len(line.lstrip())})')