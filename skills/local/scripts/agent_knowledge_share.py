#!/usr/bin/env python3
"""agent_knowledge_share - shared knowledge base for AI agents.

Storage: <toolshed_root>/state/stores/agent_knowledge_share/<namespace>.json
Embeddings: <toolshed_root>/state/stores/agent_knowledge_share/embeddings/<namespace>.npy
"""
import json, os, re, sys, time, math
import numpy as np
from pathlib import Path
from collections import Counter
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

NS_RE = re.compile(r"^[a-z][a-z0-9._:-]{0,31}$")
KEY_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
TAG_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
MAX_CONTENT = 65536
MAX_SUMMARY = 500
MAX_TAGS = 20
MAX_TAG_LEN = 32
MAX_REFS = 50
MAX_REF_LEN = 256
MAX_ENTRIES = 1000

# Embedding config
EMBED_MODEL = "all-MiniLM-L6-v2"
EMBED_DIM = 384
EMBED_CACHE_DIR = tc.toolshed_root() / "state" / "stores" / "agent_knowledge_share" / "embeddings"

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "agent_knowledge_share"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    EMBED_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _ns_file(namespace):
    safe_ns = namespace.replace(":", "_").replace("\\", "_").replace("/", "_")
    return STORE_DIR / f"{safe_ns}.json"


def _emb_file(namespace):
    safe_ns = namespace.replace(":", "_").replace("\\", "_").replace("/", "_")
    return EMBED_CACHE_DIR / f"{safe_ns}.npz"


def _load_json(path):
    if not path.is_file():
        return {"entries": {}, "index": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"entries": {}, "index": {}}


def _save_json(path, data):
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def _rebuild_index(data):
    """Build simple inverted index for BM25-like search."""
    index = {}
    for key, entry in data.get("entries", {}).items():
        tokens = _tokenize(entry.get("content", "")) + _tokenize(entry.get("summary", ""))
        for tag in entry.get("tags", []):
            tokens.extend(_tokenize(tag))
        tf = Counter(tokens)
        for token, count in tf.items():
            index.setdefault(token, {})[key] = count
    data["index"] = index


def _load_embedder():
    """Load sentence-transformers model (cached). Optional dependency."""
    if not hasattr(_load_embedder, "_model"):
        try:
            from sentence_transformers import SentenceTransformer
            _load_embedder._model = SentenceTransformer(EMBED_MODEL)
        except ImportError:
            _load_embedder._model = None
    return _load_embedder._model


def _embed_texts(texts):
    """Generate embeddings for a list of texts. Returns None if sentence-transformers not available."""
    model = _load_embedder()
    if model is None:
        return None
    embeddings = model.encode(texts, convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True)
    return embeddings.astype("float32")


def _load_embeddings(namespace):
    """Load embeddings from cache."""
    path = _emb_file(namespace)
    if not path.exists():
        return None
    try:
        return np.load(path)
    except Exception:
        return None


def _save_embeddings(namespace, embeddings):
    """Save embeddings to cache."""
    path = _emb_file(namespace)
    with tc.file_lock(path):
        np.save(path, embeddings)


def _compute_embeddings(namespace, data):
    """Compute embeddings for all entries in a namespace. Returns None if embedder not available."""
    entries = data.get("entries", {})
    if not entries:
        return None
    
    texts = []
    keys = []
    for key, entry in entries.items():
        # Combine content, summary, and tags for embedding
        text_parts = [entry.get("content", ""), entry.get("summary", "")]
        text_parts.extend(entry.get("tags", []))
        text = " ".join(text_parts)
        texts.append(text)
        keys.append(key)
    
    embeddings = _embed_texts(texts)
    if embeddings is None:
        return None
    
    # Save embeddings with key mapping
    emb_data = {
        "keys": keys,
        "embeddings": embeddings,
        "dim": EMBED_DIM,
        "model": EMBED_MODEL,
        "created_at": time.time()
    }
    
    path = _emb_file(namespace)
    with tc.file_lock(path):
        np.savez_compressed(path, **emb_data)
    
    return embeddings


def _load_embeddings_with_keys(namespace):
    """Load embeddings with key mapping. Returns (None, None) if not available."""
    path = _emb_file(namespace)
    if not path.exists():
        return None, None
    try:
        data = np.load(path, allow_pickle=True)
        return data["keys"].tolist(), data["embeddings"]
    except Exception:
        return None, None


def _rebuild_index(data):
    """Build simple inverted index for BM25-like search."""
    index = {}
    for key, entry in data.get("entries", {}).items():
        tokens = _tokenize(entry.get("content", "")) + _tokenize(entry.get("summary", ""))
        for tag in entry.get("tags", []):
            tokens.extend(_tokenize(tag))
        tf = Counter(tokens)
        for token, count in tf.items():
            index.setdefault(token, {})[key] = count
    data["index"] = index


def _semantic_search(query, keys, embeddings, top_k):
    """Perform semantic search using cosine similarity. Returns empty list if embedder not available."""
    model = _load_embedder()
    if model is None or len(embeddings) == 0:
        return []
    
    query_emb = model.encode([query], convert_to_numpy=True, normalize_embeddings=True)[0]
    
    # Cosine similarity (embeddings are already normalized)
    similarities = np.dot(embeddings, query_emb)
    
    # Get top-k
    top_indices = np.argsort(similarities)[::-1][:top_k]
    results = []
    for idx in top_indices:
        if idx < len(keys):
            results.append({
                "key": keys[idx],
                "score": float(similarities[idx])
            })
    return results


def _hybrid_search(data, query, tags_filter, namespace, limit, offset, sort_by):
    """Hybrid search combining BM25 and semantic similarity."""
    entries = data.get("entries", {})
    index = data.get("index", {})
    
    # Get BM25 candidates
    if not query and not tags_filter:
        candidates = list(entries.keys())
    else:
        query_tokens = _tokenize(query) if query else []
        scored = {}
        if query_tokens:
            for token in query_tokens:
                if token in index:
                    for key, tf in index[token].items():
                        if key not in entries:
                            continue
                        if tags_filter and not all(t in entries[key].get("tags", []) for t in tags_filter):
                            continue
                        scored[key] = scored.get(key, 0) + tf
        else:
            for key, entry in entries.items():
                if all(t in entry.get("tags", []) for t in tags_filter):
                    scored[key] = 1
        candidates = list(scored.keys())
        if scored:
            candidates.sort(key=lambda k: scored.get(k, 0), reverse=True)
    
    # Add semantic scores if available
    if query:
        keys, embeddings = _load_embeddings_with_keys(namespace)
        if keys is not None and embeddings is not None:
            sem_results = _semantic_search(query, keys, embeddings, min(limit * 3, len(keys)))
            # Combine BM25 and semantic scores
            sem_scores = {r["key"]: r["score"] for r in sem_results}
            combined = []
            for key in candidates:
                bm25_score = scored.get(key, 0) if 'scored' in locals() else 0
                sem_score = sem_scores.get(key, 0)
                # Normalize and combine (weight: 0.6 BM25, 0.4 semantic)
                combined_score = 0.6 * min(bm25_score / 10.0, 1.0) + 0.4 * sem_score
                combined.append((combined_score, key))
            combined.sort(key=lambda x: x[0], reverse=True)
            candidates = [k for _, k in combined]
    
    # Apply sorting
    if sort_by == "updated_at":
        candidates.sort(key=lambda k: entries[k].get("updated_at", 0), reverse=True)
    elif sort_by == "created_at":
        candidates.sort(key=lambda k: entries[k].get("created_at", 0), reverse=True)
    elif sort_by == "confidence":
        candidates.sort(key=lambda k: entries[k].get("confidence", 1.0), reverse=True)
    
    now = time.time()
    results = []
    for key in candidates[offset:offset + limit]:
        entry = entries[key]
        if entry.get("expires_at", 0) and entry["expires_at"] <= now:
            continue
        score = scored.get(key, 1.0) if 'scored' in locals() else 1.0
        sem_score = sem_scores.get(key, 0) if 'sem_scores' in locals() else 0
        results.append({
            "namespace": namespace,
            "key": key,
            "value": entry,
            "score": score,
            "semantic_score": sem_score,
            "tags": entry.get("tags", []),
            "source_agent": entry.get("source_agent"),
            "confidence": entry.get("confidence", 1.0),
            "created_at": entry.get("created_at"),
            "updated_at": entry.get("updated_at"),
        })
    return results


def _purge_expired(data, namespace=None):
    now = time.time()
    entries = data.get("entries", {})
    expired = [k for k, v in entries.items() if v.get("expires_at", 0) and v["expires_at"] <= now]
    for k in expired:
        del entries[k]
    if expired:
        _rebuild_index(data)
        # Recompute embeddings if namespace provided
        if namespace:
            _compute_embeddings(namespace, data)
    return len(expired)


def _search(data, query, tags_filter, namespace, limit, offset, sort_by):
    """Pure BM25 search without semantic similarity."""
    entries = data.get("entries", {})
    index = data.get("index", {})
    
    if not query and not tags_filter:
        candidates = list(entries.keys())
    else:
        query_tokens = _tokenize(query) if query else []
        scored = {}
        if query_tokens:
            for token in query_tokens:
                if token in index:
                    for key, tf in index[token].items():
                        if key not in entries:
                            continue
                        if tags_filter and not all(t in entries[key].get("tags", []) for t in tags_filter):
                            continue
                        scored[key] = scored.get(key, 0) + tf
        else:
            for key, entry in entries.items():
                if all(t in entry.get("tags", []) for t in tags_filter):
                    scored[key] = 1
        candidates = list(scored.keys())
        if scored:
            candidates.sort(key=lambda k: scored.get(k, 0), reverse=True)
    
    if sort_by == "updated_at":
        candidates.sort(key=lambda k: entries[k].get("updated_at", 0), reverse=True)
    elif sort_by == "created_at":
        candidates.sort(key=lambda k: entries[k].get("created_at", 0), reverse=True)
    elif sort_by == "confidence":
        candidates.sort(key=lambda k: entries[k].get("confidence", 1.0), reverse=True)
    
    now = time.time()
    results = []
    for key in candidates[offset:offset + limit]:
        entry = entries[key]
        if entry.get("expires_at", 0) and entry["expires_at"] <= time.time():
            continue
        score = scored.get(key, 1.0) if 'scored' in locals() else 1.0
        results.append({
            "namespace": namespace,
            "key": key,
            "value": entry,
            "score": score,
            "tags": entry.get("tags", []),
            "source_agent": entry.get("source_agent"),
            "confidence": entry.get("confidence", 1.0),
            "created_at": entry.get("created_at"),
            "updated_at": entry.get("updated_at"),
        })
    return results


def _purge_expired(data, namespace=None):
    now = time.time()
    entries = data.get("entries", {})
    expired = [k for k, v in entries.items() if v.get("expires_at", 0) and v["expires_at"] <= now]
    for k in expired:
        del entries[k]
    if expired:
        _rebuild_index(data)
        # Recompute embeddings if namespace provided
        if namespace:
            _compute_embeddings(namespace, data)
    return len(expired)


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("put", "get", "search", "list", "drop", "tag", "untag", "rebuild_embeddings"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR") or "unattributed"
    namespace = req.get("namespace") or "knowledge"
    if not NS_RE.match(namespace):
        return tc.err(tc.ERR_INVALID_INPUT, "namespace format: [a-z][a-z0-9._:-]{0,31}")

    ns_path = _ns_file(namespace)

    if op == "put":
        key = req.get("key")
        value = req.get("value")
        if not key or not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key required, format: [a-z][a-z0-9._-]{0,63}")
        if not value or not isinstance(value, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "value object required")
        content = value.get("content")
        if not content or not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content string required")
        if len(content.encode("utf-8")) > MAX_CONTENT:
            return tc.err(tc.ERR_INVALID_INPUT, f"content exceeds {MAX_CONTENT} bytes")
        summary = value.get("summary", "")
        if summary and len(summary) > MAX_SUMMARY:
            return tc.err(tc.ERR_INVALID_INPUT, f"summary exceeds {MAX_SUMMARY} chars")
        tags = value.get("tags", [])
        if not isinstance(tags, list) or len(tags) > MAX_TAGS:
            return tc.err(tc.ERR_INVALID_INPUT, f"tags max {MAX_TAGS}")
        for t in tags:
            if not TAG_RE.match(t) or len(t) > MAX_TAG_LEN:
                return tc.err(tc.ERR_INVALID_INPUT, f"invalid tag {t!r}, format: [a-z][a-z0-9_-]{{0,31}}")
        confidence = value.get("confidence", 1.0)
        if not isinstance(confidence, (int, float)) or not (0.0 <= confidence <= 1.0):
            return tc.err(tc.ERR_INVALID_INPUT, "confidence must be 0.0-1.0")
        refs = value.get("references", [])
        if not isinstance(refs, list) or len(refs) > MAX_REFS:
            return tc.err(tc.ERR_INVALID_INPUT, f"references max {MAX_REFS}")
        for r in refs:
            if not isinstance(r, str) or len(r) > MAX_REF_LEN:
                return tc.err(tc.ERR_INVALID_INPUT, f"reference too long: {r[:50]}")
        expires_at = value.get("expires_at")
        if expires_at is not None:
            if not isinstance(expires_at, (int, float)) or expires_at < time.time():
                return tc.err(tc.ERR_INVALID_INPUT, "expires_at must be future timestamp")
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entries = data.setdefault("entries", {})
            if len(entries) >= MAX_ENTRIES and key not in entries:
                return tc.err(tc.ERR_INVALID_INPUT, f"namespace {namespace} at max {MAX_ENTRIES} entries")
            version = entries.get(key, {}).get("version", 0) + 1
            now = time.time()
            entry = {
                "content": content,
                "summary": summary,
                "tags": tags,
                "source_agent": actor,
                "confidence": float(confidence),
                "references": refs,
                "expires_at": expires_at,
                "created_at": entries.get(key, {}).get("created_at", now),
                "updated_at": now,
                "version": version,
            }
            entries[key] = entry
            _rebuild_index(data)
            # Update embeddings for new/updated entry
            _compute_embeddings(namespace, data)
            tc.atomic_write(ns_path, json.dumps(data, indent=2, sort_keys=True))
        return tc.ok(namespace=namespace, key=key, created_at=entry["created_at"], updated_at=now, version=version)

    if op == "get":
        key = req.get("key")
        if not key or not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key required")
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entry = data.get("entries", {}).get(key)
            if not entry:
                return tc.err(tc.ERR_INVALID_INPUT, f"entry {key!r} not found in {namespace}")
            if entry.get("expires_at", 0) and entry["expires_at"] <= time.time():
                return tc.err(tc.ERR_INVALID_INPUT, f"entry {key!r} expired")
        return tc.ok(namespace=namespace, key=key, value=entry, created_at=entry["created_at"], updated_at=entry["updated_at"], version=entry["version"], tags=entry.get("tags", []))

    if op == "drop":
        key = req.get("key")
        if not key or not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key required")
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entries = data.get("entries", {})
            if key not in entries:
                return tc.err(tc.ERR_INVALID_INPUT, f"entry {key!r} not found")
            del entries[key]
            _rebuild_index(data)
            _compute_embeddings(namespace, data)
            tc.atomic_write(ns_path, json.dumps(data, indent=2, sort_keys=True))
        return tc.ok(namespace=namespace, key=key, dropped_at=time.time())

    if op == "tag":
        key = req.get("key")
        tags = req.get("tags", [])
        if not key or not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key required")
        if not isinstance(tags, list):
            return tc.err(tc.ERR_INVALID_INPUT, "tags must be list")
        for t in tags:
            if not TAG_RE.match(t) or len(t) > MAX_TAG_LEN:
                return tc.err(tc.ERR_INVALID_INPUT, f"invalid tag {t!r}")
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entry = data.get("entries", {}).get(key)
            if not entry:
                return tc.err(tc.ERR_INVALID_INPUT, f"entry {key!r} not found")
            existing = set(entry.get("tags", []))
            for t in tags:
                existing.add(t)
            if len(existing) > MAX_TAGS:
                return tc.err(tc.ERR_INVALID_INPUT, f"max {MAX_TAGS} tags per entry")
            entry["tags"] = sorted(existing)
            entry["updated_at"] = time.time()
            _rebuild_index(data)
            _compute_embeddings(namespace, data)
            tc.atomic_write(ns_path, json.dumps(data, indent=2, sort_keys=True))
        return tc.ok(namespace=namespace, key=key, tags=entry["tags"])

    if op == "untag":
        key = req.get("key")
        tags = req.get("tags", [])
        if not key or not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key required")
        if not isinstance(tags, list):
            return tc.err(tc.ERR_INVALID_INPUT, "tags must be list")
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entry = data.get("entries", {}).get(key)
            if not entry:
                return tc.err(tc.ERR_INVALID_INPUT, f"entry {key!r} not found")
            existing = set(entry.get("tags", []))
            for t in tags:
                existing.discard(t)
            entry["tags"] = sorted(existing)
            entry["updated_at"] = time.time()
            _rebuild_index(data)
            _compute_embeddings(namespace, data)
            tc.atomic_write(ns_path, json.dumps(data, indent=2, sort_keys=True))
        return tc.ok(namespace=namespace, key=key, tags=entry["tags"])

    if op == "list":
        limit = min(max(1, int(req.get("limit", 20))), 100)
        offset = max(0, int(req.get("offset", 0)))
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            entries = data.get("entries", {})
            now = time.time()
            items = []
            for key, entry in sorted(entries.items(), key=lambda x: x[1].get("updated_at", 0), reverse=True):
                if entry.get("expires_at", 0) and entry["expires_at"] <= now:
                    continue
                items.append({
                    "namespace": namespace,
                    "key": key,
                    "summary": entry.get("summary", ""),
                    "tags": entry.get("tags", []),
                    "source_agent": entry.get("source_agent"),
                    "confidence": entry.get("confidence", 1.0),
                    "created_at": entry.get("created_at"),
                    "updated_at": entry.get("updated_at"),
                    "version": entry.get("version", 1),
                })
        return tc.ok(entries=items[offset:offset + limit])

    if op == "search":
        query = req.get("query", "")
        tags_filter = req.get("tags", [])
        ns_filter = req.get("namespace")
        limit = min(max(1, int(req.get("limit", 20))), 100)
        offset = max(0, int(req.get("offset", 0)))
        sort_by = req.get("sort_by", "relevance")
        use_semantic = req.get("semantic", True)
        
        if ns_filter and ns_filter != namespace:
            other_path = _ns_file(ns_filter)
            if other_path.exists():
                with tc.file_lock(other_path):
                    other_data = _load_json(other_path)
                    _purge_expired(other_data, ns_filter)
                    results = _hybrid_search(other_data, query, tags_filter, ns_filter, limit, offset, sort_by)
                    return tc.ok(results=results)
            return tc.ok(results=[])
        
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _purge_expired(data, namespace)
            if use_semantic and query:
                results = _hybrid_search(data, query, tags_filter, namespace, limit, offset, sort_by)
            else:
                results = _search(data, query, tags_filter, namespace, limit, offset, sort_by)
        return tc.ok(results=results)

    if op == "rebuild_embeddings":
        with tc.file_lock(ns_path):
            data = _load_json(ns_path)
            _compute_embeddings(namespace, data)
        return tc.ok(namespace=namespace, rebuilt=True)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))