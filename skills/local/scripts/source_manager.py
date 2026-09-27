#!/usr/bin/env python3
"""source_manager - Ingest, chunk, embed, index, and retrieve knowledge sources.

Storage: <toolshed_root>/state/stores/source_manager/
  sources.json          - source metadata
  chunks.json           - chunk metadata + text
  embeddings.npy        - embeddings matrix (FAISS)
  index.faiss           - FAISS index
  bm25_index.pkl        - BM25 index for hybrid search
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import config_entries

# Optional dependencies
try:
    import fitz  # PyMuPDF for PDF
except ImportError:
    fitz = None
try:
    from docx import Document
except ImportError:
    Document = None
try:
    import yt_dlp
except ImportError:
    yt_dlp = None
try:
    import faiss
except ImportError:
    faiss = None
try:
    import numpy as np
except ImportError:
    np = None
try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None
try:
    from rank_bm25 import BM25Okapi
except ImportError:
    BM25Okapi = None

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "source_manager"
SOURCES_FILE = STORE_DIR / "sources.json"
CHUNKS_FILE = STORE_DIR / "chunks.json"
EMBEDDINGS_FILE = STORE_DIR / "embeddings.npy"
INDEX_FILE = STORE_DIR / "index.faiss"
BM25_FILE = STORE_DIR / "bm25_index.pkl"

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".xml", ".rtf",
    ".cs", ".java", ".go", ".rs", ".cpp", ".c", ".h", ".hpp", ".rb",
    ".php", ".swift", ".kt", ".scala", ".clj", ".ex", ".exs", ".sh",
    ".ps1", ".bat", ".cmd", ".dockerfile", ".toml", ".ini", ".cfg"
}

MAX_SOURCES = 100
MAX_CHUNKS_PER_SOURCE = 1000
MAX_TOTAL_CHUNKS = 50000
MAX_FETCH_BYTES = 10 * 1024 * 1024          # cap on any single URL / subtitle download
GITHUB_REPO = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\.git)?/?$")
GIT_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def _read_capped(resp):
    data = resp.read(MAX_FETCH_BYTES + 1)
    if len(data) > MAX_FETCH_BYTES:
        raise ValueError(f"download exceeds {MAX_FETCH_BYTES // (1024 * 1024)} MB")
    return data
DEFAULT_CHUNK_SIZE = 512
DEFAULT_CHUNK_OVERLAP = 50
DEFAULT_EMBEDDER = "local"
DEFAULT_VECTOR_STORE = "faiss"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    for f, default in [(SOURCES_FILE, {}), (CHUNKS_FILE, {})]:
        if not f.exists():
            tc.atomic_write(f, json.dumps(default, indent=2))


def _load_sources() -> Dict:
    try:
        return json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_sources(sources: Dict):
    with tc.file_lock(SOURCES_FILE):
        tc.atomic_write(SOURCES_FILE, json.dumps(sources, indent=2, sort_keys=True))


def _load_chunks() -> Dict:
    try:
        return json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_chunks(chunks: Dict):
    with tc.file_lock(CHUNKS_FILE):
        tc.atomic_write(CHUNKS_FILE, json.dumps(chunks, indent=2, sort_keys=True))


def _get_config() -> Dict:
    return tc.load_config_section("notebook.yaml", "source_manager") or {}


def _get_embedder_config() -> Dict:
    cfg = _get_config()
    return {
        "strategy": cfg.get("chunk_strategy", "semantic"),
        "chunk_size": cfg.get("chunk_size", DEFAULT_CHUNK_SIZE),
        "chunk_overlap": cfg.get("chunk_overlap", DEFAULT_CHUNK_OVERLAP),
        "embedder": cfg.get("embedder", DEFAULT_EMBEDDER),
        "vector_store": cfg.get("vector_store", DEFAULT_VECTOR_STORE),
        "max_sources": cfg.get("max_sources", MAX_SOURCES),
        "max_chunks_per_source": cfg.get("max_chunks_per_source", MAX_CHUNKS_PER_SOURCE),
    }


def _extract_text_from_file(filepath: Path) -> str:
    ext = filepath.suffix.lower()
    try:
        if ext == ".pdf":
            if not fitz:
                raise RuntimeError("PyMuPDF not installed (pip install pymupdf)")
            doc = fitz.open(filepath)
            text = "\n".join(page.get_text() for page in doc)
            doc.close()
            return text
        elif ext == ".docx":
            if not Document:
                raise RuntimeError("python-docx not installed (pip install python-docx)")
            doc = Document(filepath)
            return "\n".join(p.text for p in doc.paragraphs)
        elif ext in {".txt", ".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml",
                     ".csv", ".html", ".htm", ".xml", ".rtf", ".cs", ".java", ".go",
                     ".rs", ".cpp", ".c", ".h", ".hpp", ".rb", ".php", ".swift",
                     ".kt", ".scala", ".clj", ".ex", ".exs", ".sh", ".ps1", ".bat",
                     ".cmd", ".dockerfile", ".toml", ".ini", ".cfg"}:
            return filepath.read_text(encoding="utf-8", errors="replace")
        else:
            raise ValueError(f"Unsupported file type: {ext}")
    except Exception as e:
        raise RuntimeError(f"Failed to extract text from {filepath}: {e}")


def _chunk_text(text: str, strategy: str, chunk_size: int, chunk_overlap: int) -> List[str]:
    if strategy == "fixed":
        return _chunk_fixed(text, chunk_size, chunk_overlap)
    elif strategy == "recursive":
        return _chunk_recursive(text, chunk_size, chunk_overlap)
    elif strategy == "semantic":
        return _chunk_semantic(text, chunk_size, chunk_overlap)
    else:
        return _chunk_recursive(text, chunk_size, chunk_overlap)


def _chunk_fixed(text: str, size: int, overlap: int) -> List[str]:
    chunks = []
    for i in range(0, len(text), size - overlap):
        chunk = text[i:i + size]
        if len(chunk.strip()) > 50:
            chunks.append(chunk)
    return chunks


def _chunk_recursive(text: str, size: int, overlap: int) -> List[str]:
    separators = ["\n\n", "\n", ". ", "! ", "? ", "; ", ", ", " ", ""]
    chunks = []

    def _split(text: str, seps: List[str]) -> List[str]:
        if not seps or len(text) <= size:
            return [text] if text.strip() else []
        sep = seps[0]
        parts = text.split(sep)
        result = []
        current = ""
        for part in parts:
            candidate = current + (sep if current else "") + part
            if len(candidate) <= size:
                current = candidate
            else:
                if current:
                    result.extend(_split(current, seps[1:]))
                current = part
        if current:
            result.extend(_split(current, seps[1:]))
        return result

    raw_chunks = _split(text, separators)
    # Merge small chunks with overlap
    merged = []
    for chunk in raw_chunks:
        if len(chunk) < size // 4 and merged:
            merged[-1] += "\n" + chunk
        else:
            merged.append(chunk)
    return [c for c in merged if len(c.strip()) > 50]


def _chunk_semantic(text: str, size: int, overlap: int) -> List[str]:
    # Simple semantic: split by paragraphs, then merge to target size
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 <= size:
            current += ("\n\n" if current else "") + para
        else:
            if current:
                chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return chunks


def _load_local_embedder(model_name: str = "all-MiniLM-L6-v2"):
    if not SentenceTransformer:
        raise RuntimeError("sentence-transformers not installed (pip install sentence-transformers)")
    return SentenceTransformer(model_name)


def _embed_local(texts: List[str], model_name: str = "all-MiniLM-L6-v2") -> np.ndarray:
    model = _load_local_embedder(model_name)
    embeddings = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
    return embeddings.astype(np.float32)


def _embed_openai(texts: List[str], model: str = "text-embedding-3-small") -> np.ndarray:
    import openai
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set")
    client = openai.OpenAI(api_key=api_key)
    response = client.embeddings.create(model=model, input=texts)
    embeddings = np.array([d.embedding for d in response.data], dtype=np.float32)
    return embeddings


def _embed_cohere(texts: List[str], model: str = "embed-english-v3.0") -> np.ndarray:
    import cohere
    api_key = os.environ.get("COHERE_API_KEY")
    if not api_key:
        raise RuntimeError("COHERE_API_KEY not set")
    client = cohere.Client(api_key)
    response = client.embed(texts=texts, model=model, input_type="search_document")
    return np.array(response.embeddings, dtype=np.float32)


def _get_embedder(embedder_type: str):
    if embedder_type == "local":
        return lambda texts: _embed_local(texts)
    elif embedder_type == "openai":
        return lambda texts: _embed_openai(texts)
    elif embedder_type == "cohere":
        return lambda texts: _embed_cohere(texts)
    else:
        raise ValueError(f"Unknown embedder: {embedder_type}")


def _build_faiss_index(embeddings: np.ndarray) -> faiss.Index:
    if not faiss:
        raise RuntimeError("faiss not installed (pip install faiss-cpu)")
    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)  # Inner product (cosine with normalized vectors)
    faiss.normalize_L2(embeddings)
    index.add(embeddings)
    return index


def _save_faiss_index(index: faiss.Index, path: Path):
    if not faiss:
        raise RuntimeError("faiss not installed")
    faiss.write_index(index, str(path))


def _load_faiss_index(path: Path) -> Optional[faiss.Index]:
    if not faiss or not path.exists():
        return None
    return faiss.read_index(str(path))


def _build_bm25_index(chunks: List[str]):
    if not BM25Okapi:
        return None
    tokenized = [c.split() for c in chunks]
    return BM25Okapi(tokenized)


def _save_bm25_index(bm25, path: Path):
    import pickle
    with open(path, "wb") as f:
        pickle.dump(bm25, f)


def _load_bm25_index(path: Path):
    import pickle
    if not path.exists():
        return None
    with open(path, "rb") as f:
        return pickle.load(f)


def _rebuild_indexes():
    chunks = _load_chunks()
    if not chunks:
        return
    texts = [c["text"] for c in chunks.values()]
    cfg = _get_embedder_config()
    embedder = _get_embedder(cfg["embedder"])
    embeddings = embedder(texts)
    index = _build_faiss_index(embeddings)
    _save_faiss_index(index, INDEX_FILE)
    np.save(EMBEDDINGS_FILE, embeddings)
    bm25 = _build_bm25_index(list(chunks.values()))
    if bm25:
        import pickle
        with open(BM25_FILE, "wb") as f:
            pickle.dump(bm25, f)


def _search_faiss(query_embedding: np.ndarray, index: faiss.Index, top_k: int):
    faiss.normalize_L2(query_embedding.reshape(1, -1))
    scores, indices = index.search(query_embedding.reshape(1, -1), top_k)
    return scores[0], indices[0]


def _search_bm25(query: str, bm25, top_k: int):
    if not bm25:
        return [], []
    scores = bm25.get_scores(query.split())
    top_indices = np.argsort(scores)[::-1][:top_k]
    return scores[top_indices], top_indices


def _keyword_search(query, chunk_list, top_k):
    """Stdlib TF-IDF over chunk texts: [(score, chunk)], best first."""
    import math
    from collections import Counter
    terms = set(re.findall(r"\w+", query.lower()))
    docs = [(c, Counter(re.findall(r"\w+", c.get("text", "").lower()))) for c in chunk_list]
    if not terms or not docs:
        return []
    df = {t: sum(1 for _, words in docs if words[t]) for t in terms}
    scored = []
    for chunk, words in docs:
        total = sum(words.values())
        score = sum(words[t] / total * math.log(1 + len(docs) / df[t]) for t in terms if total and words[t])
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda pair: -pair[0])
    return scored[:top_k]


def _hybrid_search(query: str, query_embedding: np.ndarray, top_k: int, hybrid: bool):
    chunks = _load_chunks()
    if not chunks:
        return []
    chunk_list = list(chunks.values())
    index = _load_faiss_index(INDEX_FILE)
    bm25 = _load_bm25_index(BM25_FILE)

    if not index:
        return []

    faiss_scores, faiss_indices = _search_faiss(query_embedding, index, top_k * 2)
    results = []

    if hybrid and bm25:
        bm25_scores, bm25_indices = _search_bm25(query, bm25, top_k * 2)
        # Combine scores (normalize and weight)
        all_indices = set(faiss_indices) | set(bm25_indices)
        for idx in all_indices:
            if idx >= len(chunk_list):
                continue
            faiss_score = faiss_scores[list(faiss_indices).index(idx)] if idx in faiss_indices else 0
            bm25_score = bm25_scores[list(bm25_indices).index(idx)] if idx in bm25_indices else 0
            # Normalize BM25 (rough)
            bm25_norm = min(bm25_score / 10.0, 1.0) if bm25_score > 0 else 0
            combined = 0.7 * faiss_score + 0.3 * bm25_norm
            results.append((combined, idx))
        results.sort(key=lambda x: x[0], reverse=True)
        return [chunk_list[idx] for _, idx in results[:top_k]]
    else:
        return [chunk_list[idx] for idx in faiss_indices[:top_k]]


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("ingest_file", "ingest_url", "ingest_youtube", "ingest_github",
                   "chunk", "embed", "index", "search", "list_sources", "get_source",
                   "delete_source", "reindex"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    cfg = _get_embedder_config()
    sources = _load_sources()
    chunks = _load_chunks()

    if op == "ingest_file":
        path = req.get("path")
        if not path:
            return tc.err(tc.ERR_INVALID_INPUT, "path required")
        filepath = tc.contained(path, tc.load_config_section("local.yaml", "local").get("sandbox_roots", []))
        if not filepath or not filepath.exists():
            return tc.err(tc.ERR_PERMISSION_DENIED, "path outside sandbox or not found")
        if filepath.suffix.lower() not in SUPPORTED_EXTENSIONS:
            return tc.err(tc.ERR_INVALID_INPUT, f"unsupported file type: {filepath.suffix}")

        source_id = req.get("source_id") or f"src-{uuid.uuid4().hex[:12]}"
        if source_id in sources:
            return tc.err(tc.ERR_CONFLICT, f"source_id {source_id} already exists")
        if len(sources) >= cfg["max_sources"]:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {cfg['max_sources']} sources")

        text = _extract_text_from_file(filepath)
        chunk_strategy = req.get("chunk_strategy", _get_embedder_config()["strategy"])
        chunk_size = req.get("chunk_size", _get_embedder_config()["chunk_size"])
        chunk_overlap = req.get("chunk_overlap", _get_embedder_config()["chunk_overlap"])
        chunk_texts = _chunk_text(text, chunk_strategy, chunk_size, chunk_overlap)

        if len(chunk_texts) > cfg["max_chunks_per_source"]:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"too many chunks ({len(chunk_texts)}), max {cfg['max_chunks_per_source']}")

        now = time.time()
        source_meta = {
            "source_id": source_id,
            "source_type": "file",
            "file_name": filepath.name,
            "file_path": str(filepath),
            "file_size": filepath.stat().st_size,
            "file_type": filepath.suffix.lower(),
            "chunk_count": len(chunk_texts),
            "chunk_strategy": chunk_strategy,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "created_at": now,
            "updated_at": now,
        }
        sources[source_id] = source_meta

        chunk_ids = []
        for i, chunk_text in enumerate(chunk_texts):
            chunk_id = f"{source_id}-{i}"
            chunks[chunk_id] = {
                "chunk_id": chunk_id,
                "source_id": source_id,
                "index": i,
                "text": chunk_text,
                "token_count": len(chunk_text.split()),
                "created_at": now,
            }
            chunk_ids.append(chunk_id)

        _save_sources(sources)
        _save_chunks(chunks)
        return tc.ok(source_id=source_id, source_type="file", file_name=filepath.name,
                     chunk_count=len(chunk_ids), created_at=now)

    elif op == "ingest_url":
        url = req.get("url")
        if not url or not url.startswith(("http://", "https://")):
            return tc.err(tc.ERR_INVALID_INPUT, "valid HTTP/HTTPS url required")

        source_id = req.get("source_id") or f"src-{uuid.uuid4().hex[:12]}"
        if source_id in sources:
            return tc.err(tc.ERR_CONFLICT, f"source_id {source_id} already exists")

        # Fetch URL content
        try:
            import urllib.request
            req_obj = urllib.request.Request(url, headers={"User-Agent": "Toolshed/1.0"})
            with urllib.request.urlopen(req_obj, timeout=30) as resp:
                content_type = resp.headers.get("Content-Type", "")
                html = _read_capped(resp).decode("utf-8", errors="replace")
        except Exception as e:
            return tc.err(tc.ERR_TIMEOUT, f"failed to fetch URL: {e}")

        # Simple HTML to text
        import re
        text = re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<style.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

        if len(text) < 100:
            return tc.err(tc.ERR_INVALID_INPUT, "URL content too short or empty")

        chunk_strategy = req.get("chunk_strategy", _get_embedder_config()["strategy"])
        chunk_size = req.get("chunk_size", _get_embedder_config()["chunk_size"])
        chunk_overlap = req.get("chunk_overlap", _get_embedder_config()["chunk_overlap"])
        chunk_texts = _chunk_text(text, chunk_strategy, chunk_size, chunk_overlap)

        if len(chunk_texts) > cfg["max_chunks_per_source"]:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"too many chunks ({len(chunk_texts)})")

        now = time.time()
        source_meta = {
            "source_id": source_id,
            "source_type": "url",
            "url": url,
            "chunk_count": len(chunk_texts),
            "chunk_strategy": chunk_strategy,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "created_at": now,
            "updated_at": now,
        }
        sources[source_id] = source_meta

        for i, chunk_text in enumerate(chunk_texts):
            chunk_id = f"{source_id}-{i}"
            chunks[chunk_id] = {
                "chunk_id": chunk_id,
                "source_id": source_id,
                "index": i,
                "text": chunk_text,
                "token_count": len(chunk_text.split()),
                "created_at": now,
            }

        _save_sources(sources)
        _save_chunks(chunks)
        return tc.ok(source_id=source_id, source_type="url", url=url,
                     chunk_count=len(chunk_texts), created_at=now)

    elif op == "ingest_youtube":
        video_id = req.get("video_id")
        if not video_id:
            return tc.err(tc.ERR_INVALID_INPUT, "video_id required")
        # Extract ID from URL if needed
        if "youtube.com" in video_id or "youtu.be" in video_id:
            import re
            match = re.search(r"(?:v=|/)([a-zA-Z0-9_-]{11})", video_id)
            if match:
                video_id = match.group(1)

        if not re.match(r"^[a-zA-Z0-9_-]{11}$", video_id):
            return tc.err(tc.ERR_INVALID_INPUT, "invalid YouTube video ID")

        if not yt_dlp:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, "yt-dlp not installed (pip install yt-dlp)")

        source_id = req.get("source_id") or f"src-{uuid.uuid4().hex[:12]}"
        if source_id in sources:
            return tc.err(tc.ERR_CONFLICT, f"source_id {source_id} already exists")

        try:
            ydl_opts = {
                "skip_download": True,
                "writeautomaticsub": True,
                "subtitleslangs": ["en"],
                "outtmpl": "/tmp/%(id)s.%(ext)s",
                "quiet": True,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"https://youtube.com/watch?v={video_id}", download=False)
                transcript = ""
                if "subtitles" in info and "en" in info["subtitles"]:
                    for sub in info["subtitles"]["en"]:
                        if sub.get("ext") == "vtt":
                            import urllib.request
                            with urllib.request.urlopen(sub["url"], timeout=30) as resp:
                                vtt = _read_capped(resp).decode("utf-8", errors="replace")
                                # Parse VTT
                                lines = vtt.split("\n")
                                for line in lines:
                                    if line and not line.startswith("WEBVTT") and "-->" not in line and not line[0].isdigit():
                                        transcript += line + " "
                text = transcript or info.get("description", "")
        except Exception as e:
            return tc.err(tc.ERR_TIMEOUT, f"failed to fetch YouTube transcript: {e}")

        if len(text) < 50:
            return tc.err(tc.ERR_INVALID_INPUT, "no transcript available")

        chunk_strategy = req.get("chunk_strategy", _get_embedder_config()["strategy"])
        chunk_size = req.get("chunk_size", _get_embedder_config()["chunk_size"])
        chunk_overlap = req.get("chunk_overlap", _get_embedder_config()["chunk_overlap"])
        chunk_texts = _chunk_text(text, chunk_strategy, chunk_size, chunk_overlap)

        now = time.time()
        source_meta = {
            "source_id": source_id,
            "source_type": "youtube",
            "video_id": video_id,
            "title": info.get("title", "") if "info" in locals() else "",
            "chunk_count": len(chunk_texts),
            "chunk_strategy": chunk_strategy,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "created_at": now,
            "updated_at": now,
        }
        sources[source_id] = source_meta

        for i, chunk_text in enumerate(chunk_texts):
            chunk_id = f"{source_id}-{i}"
            chunks[chunk_id] = {
                "chunk_id": chunk_id,
                "source_id": source_id,
                "index": i,
                "text": chunk_text,
                "token_count": len(chunk_text.split()),
                "created_at": now,
            }

        _save_sources(sources)
        _save_chunks(chunks)
        return tc.ok(source_id=source_id, source_type="youtube", video_id=video_id,
                     chunk_count=len(chunk_texts), created_at=now)

    elif op == "ingest_github":
        repo_url = req.get("repo_url")
        # Only public https GitHub repos: no local paths, file:// or other transports, and nothing that
        # git could read as an option.
        if not isinstance(repo_url, str) or not GITHUB_REPO.match(repo_url):
            return tc.err(tc.ERR_INVALID_INPUT, "repo_url must look like https://github.com/<owner>/<repo>")

        branch = req.get("branch", "main")
        if not isinstance(branch, str) or not GIT_REF.match(branch) or ".." in branch:
            return tc.err(tc.ERR_INVALID_INPUT, "branch must be a plain branch or tag name")
        patterns = req.get("file_patterns", ["**/*.py", "**/*.js", "**/*.ts", "**/*.md", "**/*.txt", "**/*.json", "**/*.yaml", "**/*.yml"])
        if not isinstance(patterns, list) or not all(isinstance(x, str) and x and ".." not in x
                                                     and not x.startswith(("/", "\\")) and ":" not in x
                                                     for x in patterns):
            return tc.err(tc.ERR_INVALID_INPUT, "file_patterns must be relative glob patterns without '..'")

        source_id = req.get("source_id") or f"src-{uuid.uuid4().hex[:12]}"
        if source_id in sources:
            return tc.err(tc.ERR_CONFLICT, f"source_id {source_id} already exists")

        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                # never prompt for credentials (a private repo must fail, not hang on a login window)
                env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
                subprocess.run(["git", "-c", "core.symlinks=false", "clone", "--depth", "1", "--branch", branch,
                                "--", repo_url, tmpdir],
                               check=True, capture_output=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
            except subprocess.CalledProcessError as e:
                return tc.err(tc.ERR_INVALID_INPUT, f"git clone failed: {e.stderr.decode(errors='replace')[:200]}")
            except subprocess.TimeoutExpired:
                return tc.err(tc.ERR_TIMEOUT, "git clone took longer than 120s")
            except FileNotFoundError:
                return tc.err(tc.ERR_NOT_IMPLEMENTED, "git is not installed")
            root = Path(tmpdir).resolve()

            all_text = []
            for pattern in patterns:
                for filepath in Path(tmpdir).rglob(pattern):
                    if filepath.is_symlink() or root not in filepath.resolve().parents:
                        continue       # a repo can't make us read files outside the clone
                    if filepath.is_file() and filepath.suffix.lower() in SUPPORTED_EXTENSIONS:
                        try:
                            text = _extract_text_from_file(filepath)
                            if text.strip():
                                all_text.append(f"# {filepath.relative_to(tmpdir)}\n{text}")
                        except Exception:
                            pass

        text = "\n\n---\n\n".join(all_text)
        if len(text) < 100:
            return tc.err(tc.ERR_INVALID_INPUT, "no readable content found in repo")

        chunk_strategy = req.get("chunk_strategy", _get_embedder_config()["strategy"])
        chunk_size = req.get("chunk_size", _get_embedder_config()["chunk_size"])
        chunk_overlap = req.get("chunk_overlap", _get_embedder_config()["chunk_overlap"])
        chunk_texts = _chunk_text(text, chunk_strategy, chunk_size, chunk_overlap)

        if len(chunk_texts) > cfg["max_chunks_per_source"]:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"too many chunks ({len(chunk_texts)})")

        now = time.time()
        source_meta = {
            "source_id": source_id,
            "source_type": "github",
            "repo_url": repo_url,
            "branch": branch,
            "patterns": patterns,
            "chunk_count": len(chunk_texts),
            "chunk_strategy": chunk_strategy,
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "created_at": now,
            "updated_at": now,
        }
        sources[source_id] = source_meta

        for i, chunk_text in enumerate(chunk_texts):
            chunk_id = f"{source_id}-{i}"
            chunks[chunk_id] = {
                "chunk_id": chunk_id,
                "source_id": source_id,
                "index": i,
                "text": chunk_text,
                "token_count": len(chunk_text.split()),
                "created_at": now,
            }

        _save_sources(sources)
        _save_chunks(chunks)
        return tc.ok(source_id=source_id, source_type="github", repo_url=repo_url,
                     chunk_count=len(chunk_texts), created_at=now)

    elif op == "chunk":
        source_id = req.get("source_id")
        if not source_id or source_id not in sources:
            return tc.err(tc.ERR_NOT_FOUND, f"source {source_id} not found")
        source_chunks = [c for c in chunks.values() if c["source_id"] == source_id]
        return tc.ok(source_id=source_id, chunk_count=len(source_chunks),
                     chunks=[{"chunk_id": c["chunk_id"], "index": c["index"],
                              "text": c["text"][:200] + "..."} for c in source_chunks])

    elif op == "embed":
        source_id = req.get("source_id")
        if not source_id or source_id not in sources:
            return tc.err(tc.ERR_NOT_FOUND, f"source {source_id} not found")
        source_chunks = [c for c in chunks.values() if c["source_id"] == source_id]
        texts = [c["text"] for c in source_chunks]
        embedder_type = req.get("embedder", cfg["embedder"])
        embedder = _get_embedder(embedder_type)
        embeddings = embedder(texts)
        return tc.ok(source_id=source_id, embedded_chunks=len(texts),
                     embedding_dim=embeddings.shape[1], embedder=embedder_type)

    elif op == "index":
        all_chunks = list(chunks.values())
        if not all_chunks:
            return tc.err(tc.ERR_INVALID_INPUT, "no chunks to index")
        texts = [c["text"] for c in all_chunks]
        embedder_type = req.get("embedder", cfg["embedder"])
        embedder = _get_embedder(embedder_type)
        embeddings = embedder(texts)
        index = _build_faiss_index(embeddings)
        _save_faiss_index(index, INDEX_FILE)
        np.save(EMBEDDINGS_FILE, embeddings)
        bm25 = _build_bm25_index([c["text"] for c in all_chunks])
        if bm25:
            import pickle
            with open(BM25_FILE, "wb") as f:
                pickle.dump(bm25, f)
        return tc.ok(indexed_chunks=len(all_chunks), embedding_dim=embeddings.shape[1],
                     index_path=str(INDEX_FILE), embedder=embedder_type)

    elif op == "search":
        query = req.get("query")
        if not query:
            return tc.err(tc.ERR_INVALID_INPUT, "query required")
        top_k = min(max(int(req.get("top_k", 10)), 1), 100)
        filters = req.get("filters", {})
        hybrid = req.get("hybrid", True)
        source_ids = req.get("source_ids")

        all_chunks = list(chunks.values())
        if source_ids:
            all_chunks = [c for c in all_chunks if c["source_id"] in source_ids]
        if filters.get("source_id"):
            all_chunks = [c for c in all_chunks if c["source_id"] == filters["source_id"]]
        if filters.get("file_type"):
            source_ids_filtered = {s["source_id"] for s in _load_sources().values()
                                   if s.get("file_type") == filters["file_type"]}
            all_chunks = [c for c in all_chunks if c["source_id"] in source_ids_filtered]

        if not all_chunks:
            return tc.ok(results=[])

        # Vector/hybrid search needs the optional embedding + FAISS packages and a built index;
        # without them, fall back to stdlib keyword scoring instead of failing.
        scored, mode = None, "vector"
        try:
            embedder = _get_embedder(req.get("embedder", cfg["embedder"]))
            query_embedding = embedder([query])[0]
            if _load_faiss_index(INDEX_FILE):
                scored = [(None, c) for c in _hybrid_search(query, query_embedding, top_k, hybrid)]
        except (RuntimeError, ImportError, OSError, NameError, AttributeError):
            scored = None
        if scored is None:
            scored, mode = _keyword_search(query, all_chunks, top_k), "keyword"

        output = []
        for score, chunk in scored[:top_k]:
            source = _load_sources().get(chunk["source_id"], {})
            output.append({
                "source_id": chunk["source_id"],
                "chunk_id": chunk["chunk_id"],
                "text": chunk["text"],
                "score": round(score, 4) if score is not None else None,
                "metadata": {
                    "source_type": source.get("source_type"),
                    "file_name": source.get("file_name"),
                    "url": source.get("url"),
                    "video_id": source.get("video_id"),
                    "repo_url": source.get("repo_url"),
                    "chunk_index": chunk["index"],
                }
            })
        return tc.ok(results=output, query=query, count=len(output), search_mode=mode)

    elif op == "list_sources":
        sources = _load_sources()
        return tc.ok(sources=[{
            "source_id": s["source_id"],
            "source_type": s["source_type"],
            "file_name": s.get("file_name"),
            "url": s.get("url"),
            "video_id": s.get("video_id"),
            "repo_url": s.get("repo_url"),
            "chunk_count": s["chunk_count"],
            "created_at": s["created_at"],
            "size_bytes": s.get("file_size", s.get("size_bytes", 0)),
        } for s in sources.values()])

    elif op == "get_source":
        source_id = req.get("source_id")
        if not source_id:
            return tc.err(tc.ERR_INVALID_INPUT, "source_id required")
        source = _load_sources().get(source_id)
        if not source:
            return tc.err(tc.ERR_NOT_FOUND, f"source {source_id} not found")
        source_chunks = [c for c in _load_chunks().values() if c["source_id"] == source_id]
        return tc.ok(**source, chunks=[{"chunk_id": c["chunk_id"], "index": c["index"],
                                         "text": c["text"][:200] + "..."} for c in source_chunks])

    elif op == "delete_source":
        source_id = req.get("source_id")
        if not source_id:
            return tc.err(tc.ERR_INVALID_INPUT, "source_id required")
        sources = _load_sources()
        if source_id not in sources:
            return tc.err(tc.ERR_NOT_FOUND, f"source {source_id} not found")
        # Remove chunks
        chunks = _load_chunks()
        chunks = {k: v for k, v in chunks.items() if v["source_id"] != source_id}
        del sources[source_id]
        _save_sources(sources)
        _save_chunks(chunks)
        return tc.ok(source_id=source_id, deleted=True)

    elif op == "reindex":
        _rebuild_indexes()
        return tc.ok(reindexed=True)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))