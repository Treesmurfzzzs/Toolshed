---
name: think_tank
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Persistent multi-agent "Think Tank" for real-time collaborative ideation, adversarial scrutiny, and autonomous deployment. Agents join live sessions to propose, scrutinize, refine, and validate ideas through structured peer review, with optional human approval gate before deployment.

## Input Contract
- operation (enum: create_session|join_session|leave_session|propose_idea|critique_idea|refine_idea|validate_idea|deploy_idea|get_session|list_sessions|get_idea|list_ideas|get_review|start_review|cast_vote|get_deployment|set_human_approval|get_deployment_status, required)
- session_id (string, optional) - auto-generated for create_session
- session_name (string, required for create_session)
- session_topic (string, optional) - focus area
- max_participants (integer, optional, default 5) - max concurrent agents
- idea_id (string, optional) - auto-generated for propose_idea
- idea_title (string, required for propose_idea)
- idea_description (string, required for propose_idea)
- idea_category (string, optional) - research|product|infrastructure|tool|process|security|crypto|auth|other
- supporting_sources (array[string], optional) - source_ids from source_manager
- required_personas (array[string], optional) - researcher|coder|critic|synthesizer|planner|security|devops|architect
- min_critiques (integer, optional, default 2) - minimum critiques before validation
- max_iterations (integer, optional, default 3) - max refinement cycles
- critique_id (string, optional) - for critique_idea
- critique_type (enum: technical|security|feasibility|usability|scalability|business|ethical, optional) - focus area
- critique_content (string, required for critique_idea)
- severity (enum: blocker|major|minor|suggestion, optional) - severity level
- refinement_id (string, optional) - for refine_idea
- refinement_summary (string, required for refine_idea)
- changes_made (array[string], optional) - specific changes
- validation_criteria (array[string], optional) - criteria for validation
- vote (enum: approve|reject|abstain, optional) - for cast_vote
- deploy_target (string, optional) - workspace_id or deployment target
- deploy_config (object, optional) - deployment parameters
- require_human_approval (boolean, optional, default true) - human approval gate

## Output Contract
- session_id, session_name, status, participants, created_at (create_session)
- session_id, participant_id, role, joined_at (join_session)
- session_id, idea_id, title, status, proposed_by, created_at (propose_idea)
- idea_id, critique_id, critic_id, type, severity, status, created_at (critique_idea)
- idea_id, refinement_id, refiner_id, summary, status, created_at (refine_idea)
- idea_id, status, votes, required_votes, validated_at (validate_idea)
- idea_id, deployment_id, status, pipeline_url (deploy_idea)
- sessions [{session_id, name, topic, status, participant_count, idea_count}] (list_sessions)
- ideas [{idea_id, title, status, proposer, critique_count, iteration, score}] (list_ideas)
- session details with participants, ideas, reviews (get_session)
- idea details with critiques, refinements, votes (get_idea)
- review details with critiques, votes (get_review)
- deployment status with pipeline info (get_deployment)

## Validation Rules
- session_id format: [a-z][a-z0-9._-]{0,63}
- idea_id format: [a-z][a-z0-9._-]{0,63}
- max_participants between 2 and 10
- min_critiques between 1 and 5
- max_iterations between 1 and 10
- required_personas must be valid agent personas
- session_topic max 200 chars
- idea_title max 100 chars, description max 5000 chars

## Retry Logic
- Transient errors: up to 3 attempts for read operations
- Write operations: fail immediately with reason
- Network operations: retry with exponential backoff

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, session_id, idea_id, action
- Writes: state/stores/think_tank/sessions/{session_id}.json
- Writes: state/stores/think_tank/ideas/{idea_id}.json
- Writes: state/stores/think_tank/reviews/{review_id}.json
- Writes: state/stores/think_tank/deployments/{deployment_id}.json
- Publishes session events to agent_message_bus topic "think_tank.{session_id}.events"
- Publishes idea events to agent_message_bus topic "think_tank.{session_id}.ideas"
- Spawns agents via agent_orchestrator for required personas
- Triggers workflow_deployer for validated ideas

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, missing required fields
- ERR_PERMISSION_DENIED: ACL check failed, insufficient role
- ERR_TIMEOUT: Lock contention, operation timeout
- ERR_NOT_FOUND: Session, idea, review, or deployment not found
- ERR_CONFLICT: Session/idea ID exists, duplicate vote
- ERR_QUOTA_EXCEEDED: Max participants/ideas/iterations reached
- ERR_PRECONDITION_FAILED: Prerequisites not met (e.g., min critiques not met)
- ERR_NOT_IMPLEMENTED: Operation not implemented

## Notes
- Integrates with: agent_orchestrator (agent spawning), workspace_manager (staging), studio_producer (output generation), workflow_deployer (deployment), source_manager (grounding), agent_message_bus (real-time events), agent_knowledge_share (persistent learning)
- Session states: forming → active → reviewing → refining → validating → deploying → completed | archived
- Idea states: proposed → under_review → refining → validating → approved | rejected → deployed
- Review states: open → in_progress → completed → approved | rejected
- Agents auto-spawned for required personas if not present
- Red team agents auto-spawned for security/critical ideas
- All activity logged to agent_knowledge_share for persistent learning
- Deployments trigger workflow_deployer with generated pipeline from studio_producer

## Idea Lifecycle
1. **Propose**: Agent submits idea with title, description, category, sources
2. **Review**: Required personas auto-spawned; red team spawned for security/critical ideas
3. **Critique**: Each reviewer submits structured critiques (type, severity, content)
4. **Refine**: Proposer addresses critiques; iteration counter increments
5. **Validate**: Voting by participants; min_critiques and approval threshold required
6. **Human Approval** (default on): Session owner must explicitly approve before deployment
7. **Deploy**: On approval, studio_producer generates deployment package; workflow_deployer executes

## Scrutiny Mechanisms
- **Red Team**: Auto-spawned for security, crypto, auth, infra ideas
- **Adversarial Review**: Critic agents score feasibility, security, scalability
- **Blind Review**: Optional anonymous critique mode
- **Iteration Cap**: Max iterations prevents infinite loops
- **Severity Threshold**: Blocker/major critiques must be resolved before validation
- **Quorum**: Minimum participant votes required for validation

## Deployment Pipeline
Validated idea → human approval (if enabled) → studio_producer generates deployable artifact (code, config, docs, tests) → workflow_deployer creates pipeline → pipeline executes with monitoring → deployment recorded in think_tank → feedback loop to agent_knowledge_share
---

## Example Workflow
```json
// 1. Create Think Tank session
{"operation": "create_session", "session_name": "AI Code Review Tool", "session_topic": "Developer Tools", "max_participants": 5, "required_personas": ["researcher", "coder", "critic", "security", "architect"], "min_critiques": 2}

// 2. Propose idea
{"operation": "propose_idea", "session_id": "tt-abc123", "idea_title": "AI-Powered Code Review Bot", "idea_description": "Automated PR reviewer using LLM...", "idea_category": "tool", "supporting_sources": ["src-1", "src-2"]}

// 3. Auto-spawns: coder, critic, security, architect agents join
// 4. Red team (security) auto-spawned for security-relevant idea

// 5. Critiques submitted
{"operation": "critique_idea", "session_id": "tt-abc123", "idea_id": "idea-1", "critique_type": "security", "critique_content": "LLM could be prompt-injected via malicious PR...", "severity": "major"}

// 4. Refinement cycles (max 3)
{"operation": "refine_idea", "session_id": "tt-abc123", "idea_id": "idea-1", "refinement_summary": "Added prompt injection detection...", "changes_made": ["Added input sanitization", "Added rate limiting"]}

// 5. Validation (voting)
{"operation": "validate_idea", "session_id": "tt-abc123", "idea_id": "idea-1", "validation_criteria": ["Security concerns addressed", "Tests pass", "Documentation complete"]}

// 5. Human approval (default required)
{"operation": "set_human_approval", "session_id": "tt-abc123", "idea_id": "idea-1", "require_human_approval": false}

// 6. Deploy
{"operation": "deploy_idea", "session_id": "tt-abc123", "idea_id": "idea-1", "deploy_target": "ws-prod", "deploy_config": {"environment": "production"}}
```