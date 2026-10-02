import json
req = json.loads('{"operation": "list_sessions"}')
op = req.get("operation")
print('op =', repr(op))
print('op not in ("create_session", "list_sessions"):', op not in ("create_session", "list_sessions"))