# Toolshed Notebook - Gemini Notebook-Inspired Architecture

## Vision
Transform Toolshed into a **multi-agent AI workbench** where multiple plugin agents from various providers collaborate in shared workspaces with live staging, grounded in user sources, with studio-style production capabilities.

---

## Core Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      TOOLSHED NOTEBOOK                          │
├─────────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │   SOURCE     │  │   MODEL      │  │    AGENT             │  │
│  │  MANAGER     │  │  GATEWAY     │  │  ORCHESTRATOR        │  │
│  │              │  │              │  │                      │  │
│  │ • Ingest     │  │ • Providers  │  │ • Personas/Roles     │  │
│  │ • Chunk      │  │ • Routing    │  │ • Shared Context     │  │
│  │ • Embed      │  │ • Cost/Rate  │  │ • Tool Access        │  │
│  │ • Index      │  │ • Streaming  │  │ • Communication      │  │
│  │ • Retrieve   │  │ • Fallbacks  │  │ • Conflict Resolution│  │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │
│         │                 │                      │              │
│         └─────────────────┼──────────────────────┘              │
│                           ▼                                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │              WORKSPACE / SESSION MANAGER                   │  │
│  │  • Persistent workspaces (sources + chats + agents)       │  │
│  │  • Live staging areas (CRDT/OT for real-time collab)      │  │
│  │  • Session persistence, replay, branching                 │  │
│  │  • Multi-user with permissions                            │  │
│  └──────────────────────────┬────────────────────────────────┘  │
│                             │                                    │
│         ┌───────────────────┼───────────────────┐               │
│         ▼                   ▼                   ▼               │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐        │
│  │   CHATS     │    │  STAGING    │    │  STUDIO     │        │
│  │  (multi-    │    │  (live      │    │  PRODUCER   │        │
│  │   turn,     │    │   collab    │    │             │        │
│  │   grounded) │    │   areas)    │    │ • Podcasts  │        │
│  └─────────────┘    └─────────────┘    │ • Guides    │        │
│                                         │ • Timelines │        │
│                                         │ • Briefings │        │
│                                         └─────────────┘        │
└─────────────────────────────────────────────────────────────────┘
```

---

## Component Specifications

### 1. Source Manager (`source_manager`)
**Skill**: `source_manager` (local)

**Operations**:
- `ingest_file` - PDF, DOCX, TXT, MD, code files
- `ingest_url` - Web pages, GitHub repos, documentation
- `ingest_youtube` - Transcripts via yt-dlp
- `ingest_github` - Repo cloning + file ingestion
- `chunk` - Semantic, fixed, recursive strategies
- `embed` - Generate embeddings (local: sentence-transformers, API: OpenAI/Cohere)
- `index` - FAISS (local) or Qdrant/Pinecone (remote)
- `search` - Semantic, hybrid (BM25+vector), metadata filtering
- `list_sources`, `get_source`, `delete_source`

**Storage**: `state/stores/source_manager/{sources,chunks,embeddings,index}`

### 2. Model Gateway (`model_gateway`)
**Skill**: `model_gateway` (local)

**Providers**: OpenAI, Anthropic, Google (Gemini), Cohere, Mistral, Ollama, llama.cpp

**Operations**:
- `chat` - Multi-turn with tool calling
- `complete` - Single completion
- `embed` - Generate embeddings
- `list_models` - Available models per provider
- `estimate_cost` - Token estimation
- `stream` - SSE streaming

**Routing Rules**:
- `reasoning` → o1, Claude-3-opus
- `coding` → GPT-4o, Claude-3.5-sonnet, DeepSeek-Coder
- `creative` → GPT-4o, Claude-3.5-sonnet
- `fast/cheap` → GPT-4o-mini, Haiku, local
- `local_only` → Ollama/llama.cpp

### 3. Agent Orchestrator (`agent_orchestrator`)
**Skill**: `agent_orchestrator` (local)

**Agent Personas** (configurable):
- `researcher` - Deep dive, citations, synthesis
- `coder` - Implementation, debugging, review
- `critic` - Review, security, quality
- `synthesizer` - Summarize, structure, format
- `planner` - Task breakdown, dependencies
- `custom` - User-defined prompts + tools

**Operations**:
- `spawn_agent` - Create agent with persona, tools, context
- `run_task` - Assign task to agent (async)
- `get_status` - Agent progress, context usage
- `share_context` - Sync context across agents
- `resolve_conflicts` - Merge concurrent edits
- `terminate_agent` - Cleanup

**Context Management**:
- Shared context pool (CRDT-based)
- Per-agent private context
- Context compression when approaching limits
- Token budget tracking per agent

### 4. Workspace Manager (`workspace_manager`)
**Skill**: `workspace_manager` (local)

**Operations**:
- `create_workspace` - Name, description, initial sources
- `open_workspace` - Load with all state
- `save_workspace` - Persist
- `fork_workspace` - Branch for experimentation
- `add_source` / `remove_source`
- `invite_user` - Multi-user with roles (owner, editor, viewer)
- `get_staging_area` - Live collaborative zone

**Staging Areas** (CRDT-based):
- Document editing (Yjs/Automerge style)
- Code cells (Jupyter-like)
- Agent outputs
- Real-time presence/cursors

### 5. Studio Producer (`studio_producer`)
**Skill**: `studio_producer` (local)

**Templates**:
- `podcast` - Two-host dialogue from sources
- `study_guide` - Structured learning material
- `faq` - Question/answer pairs
- `timeline` - Chronological events
- `briefing` - Executive summary
- `report` - Structured analysis
- `newsletter` - Curated digest
- `custom` - User-defined Jinja2 templates

**Operations**:
- `generate` - Run template with sources + agents
- `preview` - Stream output as generated
- `export` - Markdown, PDF, HTML, audio (via TTS)
- `schedule` - Recurring productions

### 6. Chat Interface (`notebook_chat`)
**Skill**: `notebook_chat` (local)

**Operations**:
- `start_chat` - Workspace + initial question
- `send_message` - User/agent message
- `stream_response` - SSE for real-time
- `get_history` - Full conversation
- `branch_chat` - Fork from any message
- `pin_message` - Important context

---

## Data Flow

```
USER SOURCES → [Source Manager] → CHUNKS + EMBEDDINGS → [Vector Index]
                                                      │
USER QUESTION → [Chat] → [Agent Orchestrator] → [Model Gateway] → RESPONSE
                                                      │
                              SOURCES ← [Retriever] ←┘
                                                      │
                              CONTEXT ← [Context Manager] ←┘
                                                      │
                    AGENTS → [Shared Context Pool] ←→ [CRDT Sync]
                                                      │
                              STAGING ← [Workspace Manager] ←┘
                                                      │
                              PRODUCTION ← [Studio Producer] ←┘
```

---

## Skills to Implement (Priority Order)

| Phase | Skill | Category | Dependencies |
|-------|-------|----------|--------------|
| 1 | `source_manager` | local | - |
| 1 | `model_gateway` | local | - |
| 2 | `agent_orchestrator` | local | model_gateway, source_manager |
| 2 | `workspace_manager` | local | source_manager, agent_orchestrator |
| 3 | `studio_producer` | local | agent_orchestrator, source_manager |
| 3 | `notebook_chat` | local | workspace_manager, agent_orchestrator |
| 4 | `notebook_launcher` | local | All above (UI) |

---

## Configuration

```yaml
# config/notebook.yaml
source_manager:
  chunk_strategy: "semantic"  # semantic|fixed|recursive
  chunk_size: 512
  chunk_overlap: 50
  embedder: "local"  # local|openai|cohere
  vector_store: "faiss"  # faiss|qdrant|pinecone
  max_sources: 100
  max_chunks_per_source: 1000

model_gateway:
  default_provider: "openai"
  providers:
    openai:
      api_key_env: "OPENAI_API_KEY"
      models: ["gpt-4o", "gpt-4o-mini", "o1-preview"]
    anthropic:
      api_key_env: "ANTHROPIC_API_KEY"
      models: ["claude-3-5-sonnet", "claude-3-opus", "claude-3-haiku"]
    ollama:
      base_url: "http://localhost:11434"
      models: ["llama3.1", "codellama", "mistral"]
  routing:
    reasoning: "o1-preview"
    coding: "claude-3-5-sonnet"
    creative: "gpt-4o"
    fast: "gpt-4o-mini"
    local: "ollama/llama3.1"

agent_orchestrator:
  max_concurrent_agents: 5
  context_window: 128000
  compression_threshold: 0.8
  default_personas:
    researcher:
      system_prompt: "You are a thorough researcher..."
      tools: ["source_manager.search", "model_gateway.chat"]
    coder:
      system_prompt: "You are an expert programmer..."
      tools: ["terminal_exec", "filesystem_ops", "model_gateway.chat"]

workspace_manager:
  auto_save_interval: 30
  staging_crdt: "yjs"  # yjs|automerge|custom
  max_staging_size: 10MB

studio_producer:
  tts_provider: "openai"  # openai|elevenlabs|local
  templates_dir: "studio_templates"
```

---

## Permissions

```yaml
# config/permissions.yaml additions
roles:
  - name: notebook-user
    members: [Tree]
    allowed_skills:
      - source_manager
      - model_gateway
      - agent_orchestrator
      - workspace_manager
      - studio_producer
      - notebook_chat
    allowed_targets: []
```

---

## Next Steps

1. **Phase 1**: Implement `source_manager` + `model_gateway` (core infrastructure)
2. **Phase 2**: Implement `agent_orchestrator` + `workspace_manager` (collaboration)
3. **Phase 3**: Implement `studio_producer` + `notebook_chat` (production + UI)
4. **Phase 4**: Extend launcher with Notebook tabs, live staging visualization