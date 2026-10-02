with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

idx_run = content.find('def run(req):')
idx_main = content.find('if __name__ == "__main__":')
print(f'run starts at: {content[:content.find("def run(req):")].count(chr(10)) + 1}')
print(f'main at: {content.find("if __name__ == \"__main__\":")}')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]
print(f'Run function length: {len(run_body)}')
print('Last 500 chars of run function:')
print(run_body[-500:])