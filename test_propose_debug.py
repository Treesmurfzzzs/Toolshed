import sys
sys.path.insert(0, '.')
from skills.local.scripts import think_tank

# Test the operation matching
op = 'propose_idea'
valid_ops = ('create_session', 'join_session', 'leave_session', 'propose_idea', 'critique_idea',
           'refine_idea', 'validate_idea', 'deploy_idea', 'get_session', 'list_sessions',
           'get_idea', 'list_ideas', 'get_review', 'start_review', 'cast_vote', 'get_deployment')

print('op in tuple:', 'propose_idea' in ('create_session', 'join_session', 'leave_session', 'propose_idea', 'critique_idea',
           'refine_idea', 'validate_idea', 'deploy_idea', 'get_session', 'list_sessions',
           'get_idea', 'list_ideas', 'get_review', 'start_review', 'cast_vote', 'get_deployment'))

# Test direct call
from skills.local.scripts import think_tank
req = {'operation': 'propose_idea', 'session_id': 'tt-fef49c56', 'idea_title': 'Test Idea', 'idea_description': 'Test idea description', 'idea_category': 'research'}
result = think_tank.run({'operation': 'propose_idea', 'session_id': 'tt-fef49c56', 'idea_title': 'Test Idea', 'idea_description': 'Test idea description', 'idea_category': 'research'})
print('Result:', result)