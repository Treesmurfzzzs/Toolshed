with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx = content.find('if op in ("create_session", "list_sessions"):')
main = content.find('if __name__ == "__main__":')
run_start = content.find('def run(req):')

print(f'Critical if at index: {idx}')
print(f'Main at: {main}')
print(f'Run at: {content.find("def run(req):")}')

print('Context around critical if:')
print(content[idx:idx+500])