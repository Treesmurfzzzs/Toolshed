#!/usr/bin/env python3
"""context_summarizer - summarize long content for context management.

Storage: none (stateless)
"""
import json
import os
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

MAX_CONTENT = 100000
MAX_MESSAGES = 1000
MAX_SUMMARY = 5000
MIN_SUMMARY = 100

VALID_FOCUS = {"decisions", "facts", "actions", "all"}
VALID_STYLE = {"bullet", "paragraph", "structured"}

SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+')
WORD_SPLIT = re.compile(r'\s+')
ENTITY_PATTERN = re.compile(r'\b(?:[A-Z][a-z]+(?:[_\-][A-Za-z]+)*|[A-Z]{2,}|[a-z]+[_\-][a-z]+|\\~?[A-Za-z]:[^\\s]+|\\/[^\\s]+)\b')


def _extract_sentences(text):
    sentences = SENTENCE_SPLIT.split(text.strip())
    return [s.strip() for s in sentences if len(s.strip()) > 10]


def _score_sentence(sentence, focus, keywords):
    score = 0
    words = set(WORD_SPLIT.findall(sentence.lower()))
    # Position bonus (first/last sentences)
    # Frequency bonus
    for kw in keywords:
        if kw in words:
            score += 2
    # Focus bonuses
    if focus in ("decisions", "all"):
        if any(w in sentence.lower() for w in ("decided", "decision", "choose", "selected", "will", "shall", "must")):
            score += 3
    if focus in ("actions", "all"):
        if any(w in sentence.lower() for w in ("action", "todo", "next", "need to", "should", "must", "implement", "fix", "create")):
            score += 3
    if focus in ("facts", "all"):
        if any(w in sentence.lower() for w in ("is", "are", "was", "were", "equals", "value", "result", "found", "shows")):
            score += 2
    # Entity bonus
    entities = ENTITY_PATTERN.findall(sentence)
    score += len(entities)
    return score


def _extract_keywords(text, top=20):
    words = WORD_SPLIT.findall(text.lower())
    freq = {}
    stop = {"the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", "is", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does", "did", "will", "would", "could", "should", "may", "might", "must", "can", "this", "that", "these", "those", "it", "its", "they", "them", "their", "we", "our", "you", "your", "i", "me", "my"}
    for w in words:
        if len(w) > 3 and w not in stop:
            freq[w] = freq.get(w, 0) + 1
    return sorted(freq, key=freq.get, reverse=True)[:top]


def _extract_entities(text):
    return list(set(ENTITY_PATTERN.findall(text)))


def _summarize_text(content, max_length, focus, style, preserve_entities):
    sentences = _extract_sentences(content)
    if not sentences:
        return "", [], []
    keywords = _extract_keywords(content)
    scored = [(s, _score_sentence(s, focus, keywords)) for s in sentences]
    scored.sort(key=lambda x: x[1], reverse=True)
    selected = []
    total_len = 0
    for s, score in scored:
        if total_len + len(s) + 2 > max_length:
            break
        selected.append(s)
        total_len += len(s) + 2
    # Restore original order
    selected_set = set(selected)
    ordered = [s for s in sentences if s in selected_set]
    entities = _extract_entities(content) if preserve_entities else []
    if style == "bullet":
        summary = "\n".join(f"- {s}" for s in ordered)
    elif style == "paragraph":
        summary = " ".join(ordered)
    else:  # structured
        summary = json.dumps({"summary": ordered, "entities": entities}, indent=2)
    key_points = ordered[:10]
    return summary, key_points, entities


def _summarize_messages(messages, max_length, focus, style, preserve_entities):
    # Convert messages to text
    text = "\n".join(f"[{m.get('role', 'unknown')}] {m.get('content', '')}" for m in messages)
    return _summarize_text(text, max_length, focus, style, preserve_entities)


def run(req):
    op = req.get("operation")
    if op not in ("summarize", "summarize_file", "summarize_messages"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    max_length = min(max(int(req.get("max_length", 500)), MIN_SUMMARY), MAX_SUMMARY)
    focus = req.get("focus", "all")
    if focus not in VALID_FOCUS:
        return tc.err(tc.ERR_INVALID_INPUT, f"focus must be one of {sorted(VALID_FOCUS)}")
    style = req.get("style", "bullet")
    if style not in VALID_STYLE:
        return tc.err(tc.ERR_INVALID_INPUT, f"style must be one of {sorted(VALID_STYLE)}")
    preserve_entities = req.get("preserve_entities", True)

    if op == "summarize":
        content = req.get("content")
        if not content or not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content string required")
        if len(content) > MAX_CONTENT:
            return tc.err(tc.ERR_INVALID_INPUT, f"content exceeds {MAX_CONTENT} chars")
        summary, key_points, entities = _summarize_text(content, max_length, focus, style, preserve_entities)

    elif op == "summarize_file":
        path = req.get("path")
        if not path:
            return tc.err(tc.ERR_INVALID_INPUT, "path required")
        roots = tc.load_config_section("local.yaml", "local").get("sandbox_roots", [])
        contained = tc.contained(path, roots)
        if not contained:
            return tc.err(tc.ERR_PERMISSION_DENIED, "path outside sandbox")
        try:
            content = contained.read_text(encoding="utf-8")
        except Exception as e:
            return tc.err(tc.ERR_INVALID_INPUT, f"cannot read file: {e}")
        if len(content) > MAX_CONTENT:
            return tc.err(tc.ERR_INVALID_INPUT, f"file content exceeds {MAX_CONTENT} chars")
        summary, key_points, entities = _summarize_text(content, max_length, focus, style, preserve_entities)

    elif op == "summarize_messages":
        messages = req.get("messages")
        if not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
            return tc.err(tc.ERR_INVALID_INPUT, f"messages array required, max {MAX_MESSAGES}")
        for m in messages:
            if not isinstance(m, dict) or "content" not in m:
                return tc.err(tc.ERR_INVALID_INPUT, "each message must have content")
        summary, key_points, entities = _summarize_messages(messages, max_length, focus, style, preserve_entities)

    original_length = len(req.get("content") or req.get("path") and Path(req["path"]).read_text(encoding="utf-8") or "\n".join(m.get("content", "") for m in req.get("messages", [])))
    return tc.ok(
        summary=summary,
        original_length=original_length,
        summary_length=len(summary),
        compression_ratio=round(len(summary) / max(original_length, 1), 3),
        key_points=key_points,
        entities=entities,
    )


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))