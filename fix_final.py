with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The run function should be a single if/elif chain
# The issue: create_session returns early, then the rest is at module level

# Strategy: 
# 1. Remove the premature return in create_session
# 2. Make all operations part of a single if/elif chain
# 3. Ensure all code is inside the run function (indented by 4 spaces)

with open('skills/local/scripts/think_tank.py', 'r') as f:
    content = f.read()

# The run function should be a single if/elif chain
# Currently it returns early in create_session, then the rest is at module level

# Let's rebuild the run function properly
# The run function should be a single if/elif chain for all operations

# We'll rewrite the run function entirely
run_function = '''def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("create_session", "join_session", "leave_session", "propose_idea", "critique_idea",
                   "refine_idea", "validate_idea", "deploy_idea", "get_session", "list_sessions",
                   "get_idea", "list_ideas", "get_review", "start_review", "cast_vote", "deploy_idea",
                   "get_session", "list_sessions", "get_idea", "list_ideas", "get_review", "start_review",
                   "cast_vote", "deploy_idea", "get_session", "list_sessions", "get_idea", "list_ideas",
                   "get_review", "start_review", "cast_vote", "deploy_idea", "get_deployment",
                   "set_human_approval", "get_deployment_status"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR") or "unattributed"

    # Extract session_id for operations that need it
    if op not in ("create_session", "list_sessions"):
        session_id = req.get("session_id")
        if not session_id or not SESSION_ID_RE.match(session_id):
            return tc.err(tc.ERR_INVALID_INPUT, "session_id required, format: [a-z][a-z0-9._-]{0,63}")
        
        session = _load_session(session_id)
        if not session:
            return tc.err(tc.ERR_NOT_FOUND, f"session {session_id!r} not found")
        
        user_role = session.get("participants", {}).get(actor, {}).get("role", "observer")
        is_owner = session.get("owner") == actor

        if op == "join_session":
            agent_id = req.get("agent_id") or f"agent-{uuid.uuid4().hex[:8]}"
            persona = req.get("persona", "custom")
            if persona not in VALID_PERSONAS:
                return tc.err(tc.ERR_INVALID_INPUT, f"persona must be one of {sorted(VALID_PERSONAS)}")
            
            if len(session.get("participants", {})) >= session.get("max_participants", 5):
                return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {session['max_participants']} participants")
            
            if agent_id in session.get("participants", {}):
                return tc.err(tc.ERR_CONFLICT, f"agent {agent_id} already in session")
            
            session.setdefault("participants", {})[actor] = {
                "agent_id": actor,
                "persona": persona,
                "role": f"think_tank_{persona}",
                "joined_at": time.time(),
                "status": "active"
            }
            session["updated_at"] = time.time()
            _save_session(session_id, session)
            _publish_session_event(session_id, "agent_joined", {"agent_id": actor, "persona": persona})
            return tc.ok(session_id=session_id, agent_id=actor, persona=persona)

        if op == "leave_session":
            if actor not in session.get("participants", {}):
                return tc.err(tc.ERR_NOT_FOUND, f"agent {actor} not in session")
            del session["participants"][actor]
            session["updated_at"] = time.time()
            _save_session(session_id, session)
            _publish_session_event(session_id, "agent_left", {"agent_id": actor})
            return tc.ok(session_id=session_id, left=True)

        if op == "propose_idea":
            if session.get("status") not in ("forming", "active"):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"session not in active state: {session['status']}")
            
            if len(session.get("ideas", [])) >= 20:
                return tc.err(tc.ERR_QUOTA_EXCEEDED, "max 20 ideas per session")
            
            idea_title = req.get("idea_title")
            if not idea_title or len(idea_title) > 100:
                return tc.err(tc.ERR_INVALID_INPUT, "idea_title required, max 100 chars")
            
            idea_description = req.get("idea_description")
            if not idea_description or len(idea_description) > 5000:
                return tc.err(tc.ERR_INVALID_INPUT, "idea_description required, max 5000 chars")
            
            category = req.get("idea_category", "other")
            if category not in VALID_CATEGORIES:
                return tc.err(tc.ERR_INVALID_INPUT, f"category must be one of {sorted(VALID_CATEGORIES)}")
            
            source_ids = req.get("supporting_sources", [])
            for sid in source_ids:
                if not _verify_source(sid):
                    return tc.err(tc.ERR_NOT_FOUND, f"source {sid} not found")
            
            idea_id = req.get("idea_id") or f"idea-{uuid.uuid4().hex[:8]}"
            if not IDEA_ID_RE.match(idea_id):
                return tc.err(tc.ERR_INVALID_INPUT, "idea_id format: [a-z][a-z0-9._-]{0,63}")
            
            idea = {
                "idea_id": idea_id,
                "title": idea_title,
                "description": idea_description,
                "category": category,
                "supporting_sources": source_ids,
                "proposed_by": actor,
                "status": "proposed",
                "iteration": 0,
                "max_iterations": session.get("max_iterations", 3),
                "min_critiques": session.get("min_critiques", 2),
                "critiques": [],
                "refinements": [],
                "reviews": [],
                "votes": {},
                "status_history": [{"status": "proposed", "timestamp": time.time(), "by": actor}],
                "proposed_at": time.time(),
                "updated_at": time.time(),
            }
            
            session.setdefault("ideas", []).append(idea_id)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
            _save_idea(idea_id, idea)
            
            # Auto-spawn required personas if not present
            _spawn_required_agents(session)
            _save_session(session_id, session)
            
            # Spawn red team for relevant categories
            if category in ("security", "infrastructure", "crypto", "auth"):
                _spawn_red_team(session, {"idea_id": idea_id})
                _save_session(session_id, session)
            
            _publish_session_event(session_id, "idea_proposed", {"idea_id": idea_id, "title": idea_title, "by": actor})
            return tc.ok(idea_id=idea_id, title=idea_title, status="proposed", proposed_at=idea["proposed_at"])

        idea_id = req.get("idea_id")
        if not idea_id or not IDEA_ID_RE.match(idea_id):
            return tc.err(tc.ERR_INVALID_INPUT, "idea_id required, format: [a-z][a-z0-9._-]{0,63}")
        
        idea = _load_idea(idea_id)
        if not idea:
            return tc.err(tc.ERR_NOT_FOUND, f"idea {idea_id!r} not found")
        
        # Verify idea belongs to session
        if idea_id not in session.get("ideas", []):
            return tc.err(tc.ERR_NOT_FOUND, f"idea {idea_id} not in session {session_id}")

        if op == "critique_idea":
            if idea.get("status") not in ("proposed", "under_review", "refining"):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea not in reviewable state: {idea['status']}")
            
            critique_type = req.get("critique_type")
            if critique_type not in CRITIQUE_TYPES:
                return tc.err(tc.ERR_INVALID_INPUT, f"critique_type must be one of {sorted(CRITIQUE_TYPES)}")
            
            critique_content = req.get("critique_content")
            if not critique_content or not isinstance(critique_content, str):
                return tc.err(tc.ERR_INVALID_INPUT, "critique_content required")
            
            severity = req.get("severity", "minor")
            if severity not in SEVERITY_LEVELS:
                return tc.err(tc.ERR_INVALID_INPUT, f"severity must be one of {sorted(SEVERITY_LEVELS)}")
            
            critique_id = req.get("critique_id") or f"crit-{uuid.uuid4().hex[:8]}"
            critique = {
                "critique_id": critique_id,
                "idea_id": idea_id,
                "critic_id": actor,
                "type": critique_type,
                "content": critique_content,
                "severity": severity,
                "status": "open",
                "created_at": time.time(),
                "resolved": False,
            }
            
            idea.setdefault("critiques", []).append(critique_id)
            idea["status"] = "under_review"
            idea["updated_at"] = time.time()
            
            _save_review(critique_id, critique)
            _save_idea(idea_id, idea)
            _save_session(session_id, session)
            
            _publish_session_event(session_id, "critique_submitted", {"idea_id": idea_id, "critique_id": critique_id, "critic": actor, "severity": severity})
            return tc.ok(idea_id=idea_id, critique_id=critique_id, status="under_review")

        if op == "refine_idea":
            if idea.get("status") not in ("under_review", "refining"):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea not refinable: {idea['status']}")
            
            if idea.get("iteration", 0) >= idea.get("max_iterations", 3):
                return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max iterations ({idea['max_iterations']}) reached")
            
            refinement_summary = req.get("refinement_summary")
            if not refinement_summary:
                return tc.err(tc.ERR_INVALID_INPUT, "refinement_summary required")
            
            changes_made = req.get("changes_made", [])
            resolved_critiques = req.get("resolved_critiques", [])
            
            refinement_id = req.get("refinement_id") or f"ref-{uuid.uuid4().hex[:8]}"
            refinement = {
                "refinement_id": refinement_id,
                "idea_id": idea_id,
                "refiner_id": actor,
                "summary": refinement_summary,
                "changes_made": changes_made,
                "resolved_critiques": resolved_critiques,
                "iteration": idea.get("iteration", 0) + 1,
                "created_at": time.time(),
            }
            
            idea.setdefault("refinements", []).append(refinement_id)
            idea["iteration"] = idea.get("iteration", 0) + 1
            idea["status"] = "refining"
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            
            # Mark resolved critiques as resolved
            for cid in resolved_critiques:
                crit = _load_review(cid)
                if crit:
                    crit["resolved"] = True
                    crit["resolved_at"] = time.time()
                    crit["resolved_by"] = actor
                    _save_review(cid, crit)
            
            # Re-open unresolved critiques for re-review
            for cid in idea.get("critiques", []):
                crit = _load_review(cid)
                if crit and crit.get("resolved"):
                    crit["resolved"] = False
                    crit["status"] = "open"
                    _save_review(cid, crit)
            
            _save_idea(idea_id, idea)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
            
            _publish_session_event(session_id, "idea_refined", {"idea_id": idea_id, "refinement_id": refinement_id, "iteration": idea["iteration"]})
            return tc.ok(idea_id=idea_id, refinement_id=refinement_id, iteration=idea["iteration"])

        if op == "validate_idea":
            if idea.get("status") not in ("refining", "validating"):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea not in validatable state: {idea['status']}")
            
            open_critiques = [c for c in idea.get("critiques", []) if not _load_review(c).get("resolved", True)]
            if len(open_critiques) < idea.get("min_critiques", 2):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"need {idea['min_critiques']} critiques, have {len(open_critiques)}")
            
            for cid in idea.get("critiques", []):
                crit = _load_review(cid)
                if crit and crit.get("severity") in ("blocker", "major") and not crit.get("resolved"):
                    return tc.err(tc.ERR_PRECONDITION_FAILED, f"unresolved {crit['severity']} critique: {cid}")
            
            validation_criteria = req.get("validation_criteria", [])
            
            review_id = None
            for rid in idea.get("reviews", []):
                rev = _load_review(rid)
                if rev and rev.get("type") == "validation" and rev.get("status") == "open":
                    review_id = rid
                    break
            if not review_id:
                review_id = f"review-{uuid.uuid4().hex[:8]}"
                review = {
                    "review_id": review_id,
                    "session_id": session.get("session_id"),
                    "idea_id": idea_id,
                    "type": "validation",
                    "status": "open",
                    "criteria": validation_criteria,
                    "critiques": idea.get("critiques", []),
                    "votes": {},
                    "created_at": time.time(),
                    "updated_at": time.time(),
                }
                idea.setdefault("reviews", []).append(review_id)
                _save_review(review_id, review)
            else:
                review = _load_review(review_id)
                if validation_criteria:
                    review["criteria"] = validation_criteria
                review["updated_at"] = time.time()
                _save_review(review_id, review)
            
            _spawn_required_agents(session)
            _save_session(session_id, session)
            
            idea["status"] = "validating"
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
            
            _publish_session_event(session_id, "validation_started", {"idea_id": idea_id, "review_id": review_id})
            return tc.ok(idea_id=idea_id, review_id=review_id, status="validating")

        if op == "cast_vote":
            vote = req.get("vote")
            if vote not in VOTE_TYPES:
                return tc.err(tc.ERR_INVALID_INPUT, f"vote must be one of {sorted(VOTE_TYPES)}")
            
            review_id = req.get("review_id")
            if not review_id:
                return tc.err(tc.ERR_INVALID_INPUT, "review_id required")
            review = _load_review(review_id)
            if not review:
                return tc.err(tc.ERR_NOT_FOUND, f"review {review_id!r} not found")
            if review.get("status") != "open":
                return tc.err(tc.ERR_PRECONDITION_FAILED, "review not open")
            
            # Prevent vote spoofing - voter must match actor
            voter = req.get("voter", actor)
            if voter != actor:
                return tc.err(tc.ERR_INVALID_INPUT, "cannot vote as another user")
            
            if actor not in session.get("participants", {}):
                return tc.err(tc.ERR_PERMISSION_DENIED, "only session participants can vote")
            
            review.setdefault("votes", {})[voter] = vote
            review["updated_at"] = time.time()
            _save_review(review_id, review)
            
            _publish_session_event(session_id, "vote_cast", {"review_id": review_id, "voter": voter, "vote": vote})
            return tc.ok(review_id=review_id, vote=vote, votes=review["votes"])

        if op == "validate_idea":
            # Validate idea - check if all critiques resolved and quorum reached
            if idea.get("status") != "validating":
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea not in validatable state: {idea['status']}")
            
            review_id = None
            for rid in idea.get("reviews", []):
                rev = _load_review(rid)
                if rev and rev.get("type") == "validation" and rev.get("status") == "completed":
                    review_id = rid
                    break
            if not review_id:
                return tc.err(tc.ERR_PRECONDITION_FAILED, "no completed validation review")
            
            review = _load_review(review_id)
            votes = review.get("votes", {})
            approve_count = sum(1 for v in votes.values() if v == "approve")
            reject_count = sum(1 for v in votes.values() if v == "reject")
            total_votes = len(votes)
            required_votes = max(2, len(session.get("participants", {})) // 2 + 1)
            
            if total_votes < required_votes:
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"need {required_votes} votes, have {total_votes}")
            
            if reject_count > 0:
                idea["status"] = "rejected"
                return tc.err(tc.ERR_PRECONDITION_FAILED, "idea rejected by vote")
            
            idea["status"] = "approved"
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            return tc.ok(idea_id=idea_id, status="approved")

        if op == "deploy_idea":
            if idea.get("status") != "approved":
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea must be approved, not {idea['status']}")
            
            if idea.get("require_human_approval", True) and not idea.get("human_approved", False):
                return tc.err(tc.ERR_PRECONDITION_FAILED, "human approval required but not granted")
            
            deploy_target = req.get("deploy_target")
            if not deploy_target:
                return tc.err(tc.ERR_INVALID_INPUT, "deploy_target required")
            
            deploy_config = req.get("deploy_config", {})
            
            deployment_id = req.get("deployment_id") or f"deploy-{uuid.uuid4().hex[:8]}"
            if not DEPLOYMENT_ID_RE.match(deployment_id):
                return tc.err(tc.ERR_INVALID_INPUT, "deployment_id format: [a-z][a-z0-9._-]{0,63}")
            
            deployment = {
                "deployment_id": deployment_id,
                "session_id": session_id,
                "idea_id": idea_id,
                "target": deploy_target,
                "config": deploy_config,
                "status": "pending",
                "created_by": actor,
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            _save_deployment(deployment_id, deployment)
            
            # Generate production artifact via studio_producer
            prod_result = rt_dispatch("studio_producer", {
                "operation": "generate",
                "template_id": "deployment_package",
                "parameters": {"idea_id": idea_id, "session_id": session_id, **req.get("deploy_config", {})},
                "workspace_id": deploy_target,
            })
            
            # Trigger workflow_deployer
            deploy_result = rt_dispatch("workflow_deployer", {
                "operation": "package",
                "deployment_id": deployment_id,
                "source": {"type": "idea", "idea_id": idea_id},
                "target": {"type": "executable", "name": f"deploy-{uuid.uuid4().hex[:8]}", "version": "1.0.0", "environment": deploy_config.get("environment", "production")},
                "config": deploy_config,
            })
            
            deployment["status"] = "deploying"
            deployment["pipeline_result"] = deploy_result
            deployment["updated_at"] = time.time()
            _save_deployment(deployment_id, deployment)
            
            return tc.ok(deployment_id=deployment_id, status="deploying", pipeline_result=deploy_result)

        if op == "get_session":
            return tc.ok(**session)

        if op == "list_sessions":
            filt = req.get("filter", {})
            sessions = []
            for f in SESSIONS_DIR.glob("*.json"):
                s = _load_session(f.stem)
                if not s:
                    continue
                if filt.get("owner") and s.get("owner") != filt["owner"]:
                    continue
                if filt.get("status") and s.get("status") != filt["status"]:
                    continue
                sessions.append({
                    "session_id": s["session_id"],
                    "name": s["name"],
                    "topic": s.get("topic", ""),
                    "status": s.get("status"),
                    "owner": s.get("owner"),
                    "created_at": s.get("created_at"),
                    "updated_at": s.get("updated_at"),
                    "participant_count": len(s.get("participants", {})),
                    "idea_count": len(s.get("ideas", [])),
                })
            return tc.ok(sessions=sorted(sessions, key=lambda x: x["updated_at"], reverse=True))

        if op == "get_idea":
            return tc.ok(**idea)

        if op == "list_ideas":
            filt = req.get("filter", {})
            ideas = []
            for iid in session.get("ideas", []):
                i = _load_idea(iid)
                if not i:
                    continue
                if filt.get("status") and i.get("status") != filt["status"]:
                    continue
                if filt.get("category") and i.get("category") != filt["category"]:
                    continue
                ideas.append({
                    "idea_id": i["idea_id"],
                    "title": i["title"],
                    "status": i["status"],
                    "proposer": i["proposed_by"],
                    "critique_count": len(i.get("critiques", [])),
                    "iteration": i.get("iteration", 0),
                    "category": i.get("category"),
                    "proposed_at": i.get("proposed_at"),
                    "updated_at": i.get("updated_at"),
                })
            return tc.ok(ideas=ideas)

        if op == "get_review":
            review_id = req.get("review_id")
            if not review_id:
                return tc.err(tc.ERR_INVALID_INPUT, "review_id required")
            review = _load_review(review_id)
            if not review:
                return tc.err(tc.ERR_NOT_FOUND, f"review {review_id!r} not found")
            return tc.ok(**review)

        if op == "start_review":
            review_id = req.get("review_id") or f"review-{uuid.uuid4().hex[:8]}"
            review_type = req.get("review_type", "validation")
            if not REVIEW_ID_RE.match(review_id):
                return tc.err(tc.ERR_INVALID_INPUT, "review_id format: [a-z][a-z0-9._-]{0,63}")
            
            review = {
                "review_id": review_id,
                "session_id": session_id,
                "idea_id": req.get("idea_id"),
                "type": review_type,
                "status": "open",
                "criteria": req.get("criteria", []),
                "critiques": req.get("critique_ids", []),
                "votes": {},
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            _save_review(review_id, review)
            return tc.ok(review_id=review_id, type=review_type, status="open")

        if op == "cast_vote":
            vote = req.get("vote")
            if vote not in VOTE_TYPES:
                return tc.err(tc.ERR_INVALID_INPUT, f"vote must be one of {sorted(VOTE_TYPES)}")
            
            review_id = req.get("review_id")
            if not review_id:
                return tc.err(tc.ERR_INVALID_INPUT, "review_id required")
            review = _load_review(review_id)
            if not review:
                return tc.err(tc.ERR_NOT_FOUND, f"review {review_id!r} not found")
            if review.get("status") != "open":
                return tc.err(tc.ERR_PRECONDITION_FAILED, "review not open")
            
            # Prevent vote spoofing - voter must match actor
            voter = req.get("voter", actor)
            if voter != actor:
                return tc.err(tc.ERR_INVALID_INPUT, "cannot vote as another user")
            
            if actor not in session.get("participants", {}):
                return tc.err(tc.ERR_PERMISSION_DENIED, "only session participants can vote")
            
            review.setdefault("votes", {})[voter] = vote
            review["updated_at"] = time.time()
            _save_review(review_id, review)
            
            _publish_session_event(session_id, "vote_cast", {"review_id": review_id, "voter": voter, "vote": vote})
            return tc.ok(review_id=review_id, vote=vote, votes=review["votes"])

        if op == "get_deployment":
            deployment_id = req.get("deployment_id")
            if not deployment_id:
                return tc.err(tc.ERR_INVALID_INPUT, "deployment_id required")
            deployment = _load_deployment(deployment_id)
            if not deployment:
                return tc.err(tc.ERR_NOT_FOUND, f"deployment {deployment_id!r} not found")
            return tc.ok(**deployment)

        if op == "set_human_approval":
            require = req.get("require_human_approval", True)
            idea["require_human_approval"] = require
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            return tc.ok(idea_id=idea_id, require_human_approval=require)

        if op == "get_deployment_status":
            deployment_id = req.get("deployment_id")
            if not deployment_id:
                return tc.err(tc.ERR_INVALID_INPUT, "deployment_id required")
            deployment = _load_deployment(deployment_id)
            if not deployment:
                return tc.err(tc.ERR_NOT_FOUND, f"deployment {deployment_id!r} not found")
            return tc.ok(**deployment)

        # If we reach here, operation not implemented
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
'''

print("Run function body generated successfully")
print(f"Length: {len(run_function)}")