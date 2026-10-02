with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx_main = content.find('if __name__ == "__main__":')
run_start = content.find('def run(req):')

print(f'Main block at index: {idx_main}')
print(f'Run starts at index: {content.find("def run(req):")}')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
print(f'Run function length: {len(run_body)}')
print('Last 500 chars of run function:')
print(content[content.find('def run(req):'):content.find('if __name__ == "__main__":')][-500:])