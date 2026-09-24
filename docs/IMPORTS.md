# Imported from other projects

Survey of `13th_State_Hierarchy`, `Skill Generation Pipeline`, `UIP LFP` and `visual-expressionism-plugin`
(2026-09-25). Toolshed only takes action-oriented, system-control capabilities; everything else stays in its
own project, where it already deploys as its own skill or plugin. Source files were read, never modified.

## Imported

| Toolshed component | Domain / agent | Source | What changed |
|---|---|---|---|
| `restricted_exec` skill | safety / safety_agent | 13th `quaestors/tools.py` Execute.shell | Hardened: `python` removed from the allowlist, find `-exec/-delete/...` and git `--output/-c/...` refused, `--flag=path` values path-checked. Allowlist lives in `config/safety.yaml`. Now the runtime's fallback for untrusted `terminal_exec` when Docker isn't available (previously an unsandboxed shell). |
| `shared_store` skill | local / local_agent | 13th `quaestors/tools.py` Store | Namespaced, JSON values, writer attribution from the dispatching actor. |
| `app_packager` skill | local / local_agent | SGP `conlang_studio/build_exe.py` + `package_release.py` | Generalised: name, entry, data, hidden imports, icon, version and extra files are parameters instead of ConlangStudio constants. |
| `file_lock`, `atomic_write`, `contained`, `is_path_like` | shared lib (`skills/_lib/toolshed_common.py`) | 13th `quaestors/protocol.py` | Now used by the audit log, state registry, process_manager state and shared_store. |
| `hooks/toolshed_observe.py` + `toolshed.py hooks install` | safety (infra, opt-in) | 13th `hooks/observe.py` | Records Claude Code tool calls to `logs/observed/`, flags Bash calls that bypassed toolshed.py. Installer merges into `~/.claude/settings.json`, keeps existing hooks, backs up first. |

## Not imported

| Item | Source | Why |
|---|---|---|
| `thirteenth-state` skill, consul/praetor agents, `/13th-*` commands | 13th | Decision-governance process, not system control. Already a plugin in its own repo. |
| `iskb` skill, `/iskb-*` commands, `iskb_inbox` hook | 13th | Knowledge capture/retrieval, not system control; needs chromadb/flask/numpy. Already a plugin. |
| `ledger_probe` hook | 13th | Diagnostic probe superseded by `observe.py`. |
| `ling_001`-`ling_020`, `agent_skills_framework.py`, `skills_registry.json` | SGP | Constructed-language generation (phonology, grammar, lexicon) - out of domain. |
| `markdown_loader.py` | SGP | Toolshed's spec parser already covers what it needs. |
| Conlang Studio app + MCP server | SGP | Language app, out of domain (its build/packaging logic was generalised into `app_packager`). |
| `uip-lfp-controls` | UIP LFP | Conversation-style control, not system control; already installed in the Claude account. |
| `emit-state` skill, `avatar-state-manager` agent, `/avatar`, MCP server | visual-expressionism-plugin | Avatar/visual layer, not system control. Already a plugin. |
