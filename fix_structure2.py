with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# Find key positions
idx_if = content.find('if op in ("create_session", "list_sessions"):')
idx_main = content.find('if __name__ == "__main__":')

print(f'if block at: {idx_if}')
print(f'main at: {idx_main}')

# Show context around the if block
print('Context around if block:')
print(content[idx_if:idx_if+500])
print('---')
print(content[idx_main-200:idx_main+100])