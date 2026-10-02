#!/usr/bin/env python3
"""think_tank - Persistent multi-agent Think Tank for real-time ideation, adversarial scrutiny, and autonomous deployment.

Storage: <toolshed_root>/state/stores/think_tank/
  sessions/          - per-session state files
  ideas/             - per-idea state files
  reviews/           - per-review state files
  deployments/       - per-deployment state files
"""
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "think_tank"
SESSIONS_DIR = STORE_DIR / "sessions"
IDEAS_DIR = STORE_DIR / "ideas"
REVIEWS_DIR = STORE_DIR / "reviews"
DEPLOYMENTS_DIR = STORE_DIR / "deployments"

VALID_STATUSES = {"forming", "active", "reviewing", "refining", "validating", "deploying", "completed", "archived"}
IDEA_STATES = {"proposed", "under_review", "refining", "validating", "approved", "rejected", "deployed"}
REVIEW_STATES = {"open", "in_progress", "completed", "approved", "rejected"}
CRITIQUE_TYPES = {"technical", "security", "feasibility", "usability", "scalability", "business", "ethical"}
SEVERITY_LEVELS = {"blocker", "major", "minor", "suggestion"}
VOTE_TYPES = {"approve", "reject", "abstain"}
VALID_PERSONAS = {"researcher", "coder", "critic", "synthesizer", "planner", "security", "devops", "architect"}
VOTE_TYPES = {"approve", "reject", "abstain"}
VALID_CATEGORIES = {"research", "product", "infrastructure", "tool", "process", "other"}

MAX_PARTICIPANTS = 10
MAX_IDEAS_PER_SESSION = 20
MAX_ITERATIONS = 10
MAX_CRITIQUES = 5
DEFAULT_MIN_CRITIQUES = 2
DEFAULT_MAX_ITERATIONS = 3

SESSION_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
IDEA_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
REVIEW_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
DEPLOYMENT_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")


def _ensure_store():
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    IDEAS_DIR.mkdir(parents=True, exist_ok=True)
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    DEPLOYMENTS_DIR.mkdir(parents=True, exist_ok=True)


def _session_file(session_id: str) -> Path:
    return SESSIONS_DIR / f"{session_id}.json"


def _idea_file(idea_id: str) -> Path:
    return IDEAS_DIR / f"{idea_id}.json"


def _review_file(review_id: str) -> Path:
    return REVIEWS_DIR / f"{review_id}.json"


def _deployment_file(deployment_id: str) -> Path:
    return DEPLOYMENTS_DIR / f"{deployment_id}.json"


def _load_session(session_id: str) -> Optional[Dict]:
    path = _session_file(session_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_session(session_id: str, data: Dict):
    path = _session_file(session_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_idea(idea_id: str) -> Optional[Dict]:
    path = _idea_file(idea_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_idea(idea_id: str, data: Dict):
    path = _idea_file(idea_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_review(review_id: str) -> Optional[Dict]:
    path = _review_file(review_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_review(review_id: str, data: Dict):
    path = _review_file(review_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_deployment(deployment_id: str) -> Optional[Dict]:
    path = _deployment_file(deployment_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_deployment(deployment_id: str, data: Dict):
    path = _deployment_file(deployment_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _publish_session_event(session_id: str, event_type: str, data: Dict):
    try:
        rt_dispatch("agent_message_bus", {
            "operation": "publish",
            "topic": f"think_tank.{session_id}.events",
            "payload": {"event": event_type, "session_id": session_id, "data": data, "timestamp": time.time()},
            "by": "think_tank",
        })
    except Exception:
        pass


def _publish_idea_event(session_id: str, event_type: str, data: Dict):
    try:
        rt_dispatch("agent_message_bus", {
            "operation": "publish",
            "topic": f"think_tank.{session_id}.ideas",
            "payload": {"event": event_type, "session_id": session_id, "data": data, "timestamp": time.time()},
            "by": "think_tank",
        })
    except Exception:
        pass


def _verify_source(source_id: str) -> bool:
    result = rt_dispatch("source_manager", {"operation": "get_source", "source_id": source_id})
    return result.get("status") == "ok"


def _verify_agent(agent_id: str) -> bool:
    result = rt_dispatch("agent_orchestrator", {"operation": "get_status", "agent_id": agent_id})
    return result.get("status") == "ok"


def _spawn_required_agents(session: Dict):
    """Auto-spawn required personas for the session."""
    required = session.get("required_personas", [])
    for persona in required:
        # Check if agent with this persona already exists in session
        existing = False
        for pid, pinfo in session.get("participants", {}).items():
            if pinfo.get("persona") == persona:
                existing = True
                break
        if not existing:
            agent_id = f"{session['session_id']}-{persona}-{uuid.uuid4().hex[:8]}"
            rt_dispatch("agent_orchestrator", {
                "operation": "spawn_agent",
                "agent_id": agent_id,
                "persona": persona,
                "tools": ["source_manager.search", "studio_producer.generate", "think_tank.critique_idea", "think_tank.refine_idea"],
                "context": {"session_id": session["session_id"], "role": f"think_tank_{persona}"}
            })
            # Add to session participants
            session.setdefault("participants", {})[agent_id] = {
                "agent_id": agent_id,
                "persona": persona,
                "role": f"think_tank_{persona}",
                "joined_at": time.time(),
                "status": "active"
            }


def _spawn_red_team(session: Dict, idea: Dict):
    """Auto-spawn red team agents for security/critical ideas."""
    if idea.get("idea_category") in ("security", "infrastructure", "crypto", "auth"):
        red_team_personas = ["security", "architect"]
        for persona in red_team_personas:
            agent_id = f"{session['session_id']}-redteam-{persona}-{uuid.uuid4().hex[:8]}"
            rt_dispatch("agent_orchestrator", {
                "operation": "spawn_agent",
                "agent_id": agent_id,
                "persona": persona,
                "tools": ["source_manager.search", "think_tank.critique_idea", "think_tank.refine_idea"],
                "context": {"session_id": session["session_id"], "role": f"red_team_{persona}", "target_idea": idea.get("idea_id")}
            })
            session.setdefault("participants", {})[agent_id] = {
                "agent_id": agent_id,
                "persona": persona,
                "role": f"red_team_{persona}",
                "joined_at": time.time(),
                "status": "active",
                "is_red_team": True
            }


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("create_session", "join_session", "leave_session", "propose_idea", "critique_idea",
                   "refine_idea", "validate_idea", "deploy_idea", "get_session", "list_sessions",
                   "get_idea", "list_ideas", "get_review", "start_review", "cast_vote", "get_deployment"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR") or "unattributed"

    if op == "create_session":
        session_name = req.get("session_name")
        if not session_name or len(session_name) > 200:
            return tc.err(tc.ERR_INVALID_INPUT, "session_name required, max 200 chars")
        
        session_id = req.get("session_id") or f"tt-{uuid.uuid4().hex[:8]}"
        if not SESSION_ID_RE.match(session_id):
            return tc.err(tc.ERR_INVALID_INPUT, "session_id format: [a-z][a-z0-9._-]{0,63}")
        if _session_file(session_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"session_id {session_id} already exists")
        
        topic = req.get("session_topic", "")
        if topic and len(topic) > 200:
            return tc.err(tc.ERR_INVALID_INPUT, "session_topic max 200 chars")
        
        max_participants = min(max(int(req.get("max_participants", 5)), 2), 10)
        required_personas = req.get("required_personas", [])
        for p in required_personas:
            if p not in VALID_PERSONAS:
                return tc.err(tc.ERR_INVALID_INPUT, f"invalid persona: {p}")
        
        min_critiques = min(max(int(req.get("min_critiques", DEFAULT_MIN_CRITIQUES)), 1), MAX_CRITIQUES)
        max_iterations = min(max(int(req.get("max_iterations", DEFAULT_MAX_ITERATIONS)), 1), MAX_ITERATIONS)
        
        now = time.time()
        session = {
            "session_id": session_id,
            "name": session_name,
            "topic": topic,
            "status": "forming",
            "owner": actor,
            "participants": {},
            "required_personas": required_personas,
            "min_critiques": min_critiques,
            "max_iterations": max_iterations,
            "max_participants": max_participants,
            "topic": topic,
            "created_at": now,
            "updated_at": now,
            "ideas": [],
            "reviews": [],
            "deployments": [],
        }
        _save_session(session_id, session)
        _spawn_required_agents(session)
        _save_session(session_id, session)
        
        _publish_session_event(session_id, "created", {"name": session_name, "owner": actor})
        return tc.ok(session_id=session_id, name=session_name, created_at=now, owner=actor)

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
        
    # Check if we have enough critiques to start validation
            open_critiques = [c for c in idea.get("critiques", []) if (_load_review(c) or {}).get("resolved", True)]
            if len(open_critiques) >= idea.get("min_critiques", 2):
                # Auto-start validation review
                review_id = f"review-{uuid.uuid4().hex[:8]}"
                review = {
                    "review_id": review_id,
                    "session_id": session.get("session_id"),
                    "idea_id": idea_id,
                    "type": "validation",
                    "status": "open",
                    "critiques": idea.get("critiques", []),
                    "votes": {},
                    "created_at": time.time(),
                    "updated_at": time.time(),
                }
                idea.setdefault("reviews", []).append(review_id)
                _save_review(review_id, review)
        
            _save_idea(idea_id, idea)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
        
            _publish_session_event(session.get("session_id"), "critique_submitted", {"idea_id": idea_id, "critique_id": critique_id, "critic": actor, "severity": severity})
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
        
            refinement_id = req.get("refinement_id") or f"ref-{uuid.uuid4().hex[:8]}"
            refinement = {
                "refinement_id": refinement_id,
                "idea_id": idea_id,
                "refiner_id": actor,
                "summary": refinement_summary,
                "changes_made": changes_made,
                "iteration": idea.get("iteration", 0) + 1,
                "created_at": time.time(),
            }
        
            idea.setdefault("refinements", []).append(refinement_id)
            idea["iteration"] = idea.get("iteration", 0) + 1
            idea["status"] = "refining"
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
        
            # Re-open critiques for re-review
            for cid in idea.get("critiques", []):
                crit = _load_review(cid)
                if crit and crit.get("resolved"):
                    crit["resolved"] = False
                    crit["status"] = "open"
                    _save_review(cid, crit)
        
            _publish_session_event(session_id, "idea_refined", {"idea_id": idea_id, "refinement_id": refinement_id, "iteration": idea["iteration"]})
            return tc.ok(idea_id=idea_id, refinement_id=refinement_id, iteration=idea["iteration"])

        if op == "validate_idea":
            if idea.get("status") not in ("refining", "validating"):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea not in validatable state: {idea['status']}")
        
            # Check minimum critiques
            open_critiques = [c for c in idea.get("critiques", []) if not (_load_review(c) or {}).get("resolved", True)]
            if len(open_critiques) < idea.get("min_critiques", 2):
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"need {idea['min_critiques']} critiques, have {len(open_critiques)}")
        
            # Check if all blocker/major critiques resolved
            for cid in idea.get("critiques", []):
                crit = _load_review(cid)
                if crit and crit.get("severity") in ("blocker", "major") and not crit.get("resolved"):
                    return tc.err(tc.ERR_PRECONDITION_FAILED, f"unresolved {crit['severity']} critique: {cid}")
        
            validation_criteria = req.get("validation_criteria", [])
        
            # Create or get validation review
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
        
            # Auto-spawn required personas for voting if not present
            _spawn_required_agents(session)
        
            idea["status"] = "validating"
            idea["updated_at"] = time.time()
            _save_idea(idea_id, idea)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
        
            _publish_session_event(session.get("session_id"), "validation_started", {"idea_id": idea_id, "review_id": review_id})
            return tc.ok(idea_id=idea_id, review_id=review_id, status="validating")

        if op == "cast_vote":
            vote = req.get("vote")
            if vote not in VOTE_TYPES:
                return tc.err(tc.ERR_INVALID_INPUT, f"vote must be one of {sorted(VOTE_TYPES)}")
        
            review_id = req.get("review_id")
            if not review_id:
                # Find open validation review for idea
                for rid in idea.get("reviews", []):
                    rev = _load_review(rid)
                    if rev and rev.get("type") == "validation" and rev.get("status") == "open":
                        review_id = rid
                        break
            if not review_id:
                return tc.err(tc.ERR_NOT_FOUND, "no open validation review")
        
            review = _load_review(review_id)
            if not review or review.get("status") != "open":
                return tc.err(tc.ERR_PRECONDITION_FAILED, "no open validation review")
        
            # Check if actor is participant
            if actor not in session.get("participants", {}):
                return tc.err(tc.ERR_PERMISSION_DENIED, "only session participants can vote")
        
            review.setdefault("votes", {})[actor] = vote
            review["updated_at"] = time.time()
            _save_review(review_id, review)
        
            _publish_session_event(session_id, "vote_cast", {"review_id": review_id, "voter": actor, "vote": vote})
            return tc.ok(review_id=review_id, vote=vote, votes=review["votes"])

        if op == "deploy_idea":
            if idea.get("status") != "approved":
                return tc.err(tc.ERR_PRECONDITION_FAILED, f"idea must be approved, not {idea['status']}")
        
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
        
            session.setdefault("deployments", []).append(deployment_id)
            session["updated_at"] = time.time()
            _save_session(session_id, session)
        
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
                "source": {"type": "idea", "idea_id": idea_id, "session_id": session_id},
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
            review_id = req.get("review_id")
            if not review_id:
                return tc.err(tc.ERR_INVALID_INPUT, "review_id required")
            review = _load_review(review_id)
            if not review:
                return tc.err(tc.ERR_NOT_FOUND, f"review {review_id!r} not found")
            if review.get("status") != "open":
                return tc.err(tc.ERR_PRECONDITION_FAILED, "review not open")
        
            vote = req.get("vote")
            if vote not in VOTE_TYPES:
                return tc.err(tc.ERR_INVALID_INPUT, f"vote must be one of {sorted(VOTE_TYPES)}")
        
            voter = req.get("voter", actor)
            if voter not in session.get("participants", {}):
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
    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
