with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx_main = content.find('if __name__ == "__main__":')
print(f'Main block at index: {idx_main}')

run_start = content.find('def run(req):')
print(f'Run starts at index: {run_start}')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
print(f'Run function length: {len(content[content.find("def run(req):"):content.find("if __name__ == \"__main__":')]}')
print(f'Run function ends with: {content[content.find("def run(req):"):content.find("if __name__ == \"__main__\":")][-500:]}')