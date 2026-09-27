# Toolshed Enhancement Roadmap

## Current State (v0.9)
- 39 skills, 5 plugins, all tests passing
- Local-first architecture, Windows primary target
- Permission model, audit log, message bus, session registry
- Orchestration: workflows, pipelines, templates, deployer

---

## Upgrade Pathways

### 1. Developer Experience (High Impact, Low Risk)

#### A. Interactive CLI / REPL
- `toolshed.py shell` - persistent session with history, tab completion
- `toolshed.py debug <skill>` - step-through with breakpoints
- Rich output formatting (tables, JSON pretty-print, syntax highlight)

#### B. Structured Logging & Profiling
- `toolshed.py logs tail --skill <name> --level debug`
- Per-skill timing breakdowns in `_meta`
- Flame graph export for workflow/pipeline execution

#### C. Skill Generator Scaffold
```bash
toolshed.py new-skill my_skill --category local --agent local_agent
# Creates: skills/local/my_skill.md, skills/local/scripts/my_skill.py, test stub
```

#### D. Config Validation CLI
```bash
toolshed.py config validate --fix  # checks all .yaml, suggests fixes
toolshed.py config diff            # shows local vs deployed drift
```

### 2. Launcher Polish (tkinter)

#### A. Dashboard Tabs
- **Overview**: system profile, active agents, recent workflows
- **Skills**: searchable grid, run with form UI, recent runs
- **Workflows**: visual DAG, step status, logs panel
- **Agents**: live registry, capabilities, message bus topics
- **Logs**: audit trail filter, export

#### B. Real-time Updates
- WebSocket/polling for workflow progress, agent heartbeats
- Toast notifications for completions/failures
- Drag-drop workflow builder (canvas)

### 3. Agent Collaboration Enhancements

#### A. Semantic Knowledge Search
- Upgrade `agent_knowledge_share` with local embeddings (sentence-transformers optional)
- Hybrid search: BM25 + vector similarity
- Auto-tagging on `put` via LLM summarization

#### B. Context Compaction Pipeline
- Skill: `context_compactor` - auto-run on token budget warning
- Combines: summarizer → compressor → knowledge extraction
- Preserves: decisions, actions, entities, code snippets

#### C. Agent Handoff Protocol
- Standardized context package for agent→agent transfer
- Includes: working set, open files, recent decisions, token budget
- Serialized via `remote_context_sync` or `shared_store`

#### D. Multi-Agent Code Review
- Workflow template: `code-review` with parallel agents (security, perf, style)
- Aggregates findings via message bus, produces unified report

### 4. Orchestration Power-Ups

#### A. Visual Workflow Builder
- Web-based (served by launcher) or tkinter canvas
- Export to `workflow_template_manager` JSON
- Import from BPMN, Mermaid, GitHub Actions YAML

#### B. Pipeline Templates Library
- Built-in: `etl`, `ci-cd`, `ml-training`, `data-validation`
- Parameterized, versioned, shareable via `agent_knowledge_share`

#### C. Dynamic Scaling
- `pipeline_executor` parallel steps → auto-scale to agent pool
- Agent auto-registration via `agent_session_registry` heartbeat
- Work stealing for load balancing

#### D. Time-Travel Debugging
- Checkpoint every step (already implemented)
- `workflow_replay` skill: re-run from any checkpoint with modified input
- Diff outputs between runs

### 5. Remote/Cloud Backends (Phase 8+)

#### A. SSH Multiplexing Pool
- Persistent connections per machine (ControlMaster)
- Connection health checks, auto-reconnect
- Shared across all remote skills

#### B. Cloud Provider Skills
- `aws_ec2`, `azure_vm`, `gcp_compute` - lifecycle via CLI/SDK
- `k8s_cluster` - kubectl wrapper with auth helpers
- `docker_host` - remote Docker API over SSH tunnel

#### C. GitOps Integration
- `git_sync` - push/pull repo state across machines
- `argo_cd` / `flux` - deploy workflow via GitOps
- Drift detection via `remote_context_sync`

### 6. Security Hardening

#### A. Secrets Manager Skill
- `secrets_manager` - encrypt/decrypt via age/GPG/DPAPI
- Integrates with `environment_capture` (redact), `remote_context_sync`
- Per-skill secret scopes, rotation policies

#### B. Capability-Based Permissions
- Fine-grained: `filesystem_ops.read`, `filesystem_ops.write`
- Time-bound grants, approval workflows
- Audit: who granted what, when, expiry

#### C. Supply Chain Integrity
- Skill signature verification (minisign/Ed25519)
- Reproducible builds for `app_packager` (SBOM)
- Dependency pinning in `workflow_deployer`

### 7. Observability & Operations

#### A. Metrics Endpoint
- Prometheus `/metrics` from launcher
- Skill latency, error rates, queue depths
- Token budget utilization across agents

#### B. Alerting Rules
- `alert_manager` skill: threshold, anomaly, deadline alerts
- Routes: email, webhook, message bus, Windows toast
- Integration: `windows_event_log`, `scheduled_task_manager`

#### C. Distributed Tracing
- Trace ID propagation across skills, agents, machines
- OpenTelemetry compatible (optional dependency)
- Visual trace view in launcher

### 8. Packaging & Distribution

#### A. Single-File Installer
- PyInstaller bundle: `toolshed-installer.exe`
- Installs: Python, deps, config, shortcuts, PATH
- Silent install flags for automation

#### B. Auto-Update
- GitHub Releases / private feed polling
- Delta updates, rollback on failure
- Channel: stable / beta / nightly

#### C. Portable Mode
- Zero-install: `toolshed-portable.exe` runs from USB
- All state in `./toolshed_data/`
- No registry, no admin needed

---

## New Skill Proposals

| Skill | Category | Priority | Description |
|-------|----------|----------|-------------|
| `skill_registry` | local | High | Discover, install, update skills from local/index repos |
| `config_manager` | local | High | Type-safe config with validation, hot-reload, schemas |
| `log_aggregator` | local | Med | Centralized log collection, parsing, querying |
| `metric_collector` | local | Med | System/app metrics, Prometheus pushgateway |
| `backup_manager` | local | Med | Scheduled backups of state/, config/, user data |
| `git_ops` | local | High | Repo sync, PR automation, changelog gen |
| `llm_gateway` | local | High | Unified LLM API (local/remote), token accounting |
| `code_indexer` | local | Med | AST-based code search, symbol navigation |
| `test_runner` | local | Med | pytest/unittest orchestration, coverage |
| `doc_generator` | local | Low | Auto-docs from skills, workflows, code |

---

## Architecture Refinements

### 1. Async Runtime (Optional)
- `asyncio` for I/O-bound skills (remote, HTTP, file watchers)
- Backward compatible: sync skills run in thread pool
- Enables: concurrent remote calls, streaming responses

### 2. Plugin SDK
- Public `toolshed.plugins` API with type stubs
- `Plugin` base class, `@skill` decorator
- Marketplace: `toolshed plugin install <name>`

### 3. State Migration Framework
- Versioned state schemas per skill
- Auto-migrate on startup: `v1 → v2 → current`
- Rollback on failure

### 4. Distributed State (CRDT)
- `agent_message_bus` + `agent_session_registry` → cluster-aware
- Last-writer-wins for shared_store, knowledge_share
- Conflict-free replicated data types for offline-first

---

## Implementation Priority (Next 4 Weeks)

| Week | Focus | Deliverables |
|------|-------|--------------|
| 1 | DX + Launcher | REPL, config validate, dashboard tabs, real-time updates |
| 2 | Agent Collaboration | Semantic search, context compaction, handoff protocol |
| 3 | Orchestration | Visual builder, pipeline templates, time-travel debug |
| 4 | Security + Observability | Secrets manager, metrics endpoint, alerting |

---

## Decision Points (Need Your Input)

1. **Web UI vs Native**: Launcher stays tkinter, or add optional FastAPI+React dashboard?
2. **Async Runtime**: Worth the complexity for remote skills parallelism?
3. **Embedded LLM**: Local model (llama.cpp) for summarization/embedding, or API-only?
3. **Cloud Skills**: Which providers first (AWS/Azure/GCP)?
4. **Plugin Marketplace**: Central index, or decentralized (Git-based)?
5. **License/Telemetry**: Open source (MIT/Apache), usage analytics opt-in?

---

## Quick Wins (Can Do Today)

- [ ] Add `toolshed.py completions` for bash/zsh/fish
- [ ] `toolshed.py doctor` - full env health check
- [ ] Skill: `health_check` - verifies all deps, config, perms
- [ ] Launcher: "Run in Terminal" context menu for any skill
- [ ] Audit log: `--format jsonl|csv|table` export
- [ ] `remote_context_sync` dry-run mode