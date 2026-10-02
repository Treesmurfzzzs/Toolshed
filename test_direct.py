import sys
sys.path.insert(0, '.')
from skills.local.scripts import think_tank

# Test direct equality
op = 'propose_idea'
print('Direct equality:', op == 'propose_idea')
print('repr(op):', repr(op))

# Check if there's any whitespace issue
op = 'propose_idea'
print('repr(op):', repr(op))
print('op == \"propose_idea\":', op == 'propose_idea')

# Test the actual function
from skills.local.scripts import think_tank
req = {'operation': 'propose_idea', 'session_id': 'tt-fef49c56', 'idea_title': 'Test Idea', 'idea_description': 'Test idea description', 'idea_category': 'research'}
result = think_tank.run({'operation': 'propose_idea', 'session_id': 'tt-fef49c56', 'idea_title': 'Test Idea', 'idea_description': 'Test idea description', 'idea_category': 'research'})
print('Result:', result)