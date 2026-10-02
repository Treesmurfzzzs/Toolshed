with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The run function starts at 'def run(req):' and should end before 'if __name__ == "__main__":'
# Currently, the function body is not properly indented

# Find the run function start and the main block
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

# The run function body should be everything from 'def run(req):' to just before 'if __name__ == "__main__":'
run_start = content.find('def run(req):')
main_start = content.find('if __name__ == "__main__":')

run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

# The run function body should be indented by 4 spaces
# Currently, the code after the first return in create_session is at module level
# We need to indent everything from the first operation check to the end of the function

# Find the first operation check
idx_first_check = content.find('if op not in (')
print(f'First check at index: {idx_first_check}')

# The run function starts at:
run_start = content.find('def run(req):')
print(f'Run starts at: {content[:run_start].count(chr(10)) + 1}')

# The run function should end before the main block
main_idx = content.find('if __name__ == "__main__":')

# The run function body is everything from 'def run(req):' to just before 'if __name__ == "__main__":'
run_body = content[content.find('def run(req):'):content.find('if __name__ == "__main__":')]

# Check if the function ends properly
# The function should end with a return statement and then the main block

# Find the last return in the run function
last_return = content.rfind('return tc.err(tc.ERR_NOT_IMPLEMENTED', 0, content.find('if __name__ == "__main__":'))
print(f'Last return at index: {last_return_idx}')

# The run function body should end with a return statement and then the function ends
# Currently, the function body has the operations at module level instead of indented

# Let's fix by indenting everything from the first operation check to the end of the function
# The run function starts at 'def run(req):'
# It should end before 'if __name__ == "__main__":'

# Find the start of the operation checks
idx_first_check = content.find('if op not in (')
print(f'First check at index: {idx_first_check}')

# The run function should end before the main block
# The run function body is from 'def run(req):' to just before 'if __name__ == "__main__":'

run_start_idx = content.find('def run(req):')
main_idx = content.find('if __name__ == "__main__":')

run_body = content[run_start:main_idx]

# Check if the function ends properly
print(f'Run function length: {len(content[content.find("def run(req):"):content.find("if __name__ == \"__main__":")])}')
print(f'Run function ends with: {content[content.find("def run(req):"):content.find("if __name__ == \"__main__\":")][-500:]}')