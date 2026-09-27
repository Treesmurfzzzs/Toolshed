---
name: source_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Manage knowledge sources for AI agents: ingest files (PDF, DOCX, TXT, MD, code), URLs (web pages, GitHub), YouTube transcripts; chunk, embed, index, and retrieve with semantic/hybrid search. Grounds all agent responses in user-provided sources.

## Input Contract
- operation (enum: ingest_file|ingest_url|ingest_youtube|ingest_github|chunk|embed|index|search|list_sources|get_source|delete_source|reindex, required)
- source_id (string, optional) - auto-generated if not provided for ingest operations
- path (string, required for ingest_file) - file path within sandbox
- url (string, required for ingest_url) - HTTP/HTTPS URL
- video_id (string, required for ingest_youtube) - YouTube video ID or URL
- repo_url (string, required for ingest_github) - GitHub repository URL
- branch (string, optional, default "main") - Git branch
- file_patterns (array[string], optional) - glob patterns for GitHub ingestion
- chunk_strategy (enum: semantic|fixed|recursive, optional, default from config)
- chunk_size (integer, optional, default from config)
- chunk_overlap (integer, optional, default from config)
- embedder (enum: local|openai|cohere, optional, default from config)
- query (string, required for search) - search query text
- top_k (integer, optional, default 10) - number of results
- filters (object, optional) - metadata filters: {source_id?, file_type?, date_range?}
- hybrid (boolean, optional, default true) - combine vector + BM25
- source_ids (array[string], optional) - specific sources to search

## Output Contract
- source_id, source_type, file_name, file_size, chunk_count, created_at (ingest operations)
- chunk_count, chunks_preview (chunk)
- embedding_dim, model_used (embed)
- indexed_chunks, index_path (index)
- results [{source_id, chunk_id, text, score, metadata}] (search)
- sources [{source_id, source_type, file_name, chunk_count, created_at, size_bytes}] (list_sources)
- source_id, source_type, file_name, chunks, metadata (get_source)
- source_id (delete_source, reindex)

## Validation Rules
- path must be within sandbox roots
- url must be valid HTTP/HTTPS
- video_id must be valid YouTube ID (11 chars) or full URL
- repo_url must be valid GitHub URL
- chunk_size between 100 and 8192
- chunk_overlap < chunk_size
- top_k between 1 and 100
- filters keys: source_id, file_type, date_range

## Retry Logic
- Transient errors: up to 3 attempts for network operations (ingest_url, embed via API)
- Local operations: fail immediately with reason
- Reindex: not retried (long-running)

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, actor, outcome
- Writes: state/stores/source_manager/{sources,chunks,embeddings,index}
- Creates FAISS index files in state/stores/source_manager/index/

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, path outside sandbox, unsupported file type
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Network operation exceeded timeout
- ERR_NOT_FOUND: Source not found
- ERR_NOT_IMPLEMENTED: Unsupported file type, embedder not available
- ERR_QUOTA_EXCEEDED: Max sources/chunks exceeded

## Notes
- Integrates with: agent_orchestrator (grounding), notebook_chat (grounded responses), studio_producer (source material)
- Config keys: source_manager.chunk_strategy, chunk_size, chunk_overlap, embedder, vector_store, max_sources, max_chunks_per_source
- Supported file types: PDF, DOCX, TXT, MD, PY, JS, TS, JSON, YAML, CSV, HTML, XML, RTF
- Embedders: local (sentence-transformers), openai (text-embedding-3-small/large), cohere (embed-english-v3)
- Vector stores: FAISS (local default), Qdrant, Pinecone (configurable)
- YouTube: uses yt-dlp for transcript extraction
- GitHub: clones shallow, respects .gitignore, patterns default to code files