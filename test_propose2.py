import sys
sys.path.insert(0, '.')
from skills.local.scripts import think_tank
import json

# Test propose_idea
req = {'operation': 'propose_idea', 'session_id': 'tt-fef49c56', 'idea_title': 'Test Idea', 'idea_description': 'Test idea description', 'idea_category': 'research'}
result = think_tank.run(req)
print(json.dumps(result, indent=2))