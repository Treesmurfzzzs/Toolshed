#!/usr/bin/env python3
"""context_compressor - compress context by deduplication and pattern encoding.

Storage: none (stateless)
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

MAX_CONTENT = 100000
MAX_DICT_ENTRIES = 100
MIN_PATTERN_LEN = 4
MAX_PATTERN_LEN = 50

DEDUP_MARKER = "[[REF:{0}]]"
PATTERN_MARKER = "{{{0}}}"


def _deduplicate(content, preserve_structure):
    lines = content.splitlines(keepends=True)
    seen = {}
    output = []
    ref_map = {}
    ref_id = 0
    for i, line in enumerate(lines):
        stripped = line.rstrip("\n\r")
        if not stripped and preserve_structure:
            output.append(line)
            continue
        if stripped in seen:
            ref = seen[stripped]
            output.append(DEDUP_MARKER.format(ref))
        else:
            seen[stripped] = ref_id
            ref_map[ref_id] = stripped
            output.append(line)
            ref_id += 1
    return "".join(output), ref_map


def _find_patterns(content, min_len, max_len, max_entries):
    # Find repeated substrings
    patterns = Counter()
    for length in range(min_len, min(max_len, len(content) // 2) + 1):
        for i in range(len(content) - length + 1):
            sub = content[i:i+length]
            if sub.count(sub) > 1:
                patterns[sub] += 1
    # Filter by savings
    scored = []
    for pat, count in patterns.items():
        if count < 2:
            continue
        savings = (len(pat) - 6) * count  # 6 = {{}} overhead
        if savings > 10:
            scored.append((savings, pat, count))
    scored.sort(reverse=True)
    return scored[:max_entries]


def _apply_patterns(content, patterns):
    pattern_dict = {}
    token_id = 0
    for savings, pat, count in patterns:
        token = f"P{token_id}"
        pattern_dict[token] = pat
        content = content.replace(pat, PATTERN_MARKER.format(token))
        token_id += 1
    return content, pattern_dict


def _restore_patterns(content, pattern_dict):
    for token, pat in pattern_dict.items():
        content = content.replace(PATTERN_MARKER.format(token), pat)
    return content


def _restore_dedup(content, ref_map):
    for ref, text in ref_map.items():
        content = content.replace(DEDUP_MARKER.format(ref), text + "\n")
    return content


def run(req):
    op = req.get("operation")
    if op not in ("compress", "decompress", "analyze"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    if op == "compress":
        content = req.get("content")
        if not content or not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content string required")
        if len(content) > MAX_CONTENT:
            return tc.err(tc.ERR_INVALID_INPUT, f"content exceeds {MAX_CONTENT} chars")
        method = req.get("method", "hybrid")
        preserve_structure = req.get("preserve_structure", True)
        level = min(max(int(req.get("compression_level", 2)), 1), 3)
        custom_dict = req.get("dictionary", {})

        original_size = len(content)
        dict_map = dict(custom_dict)
        next_token = len(dict_map)

        if method in ("dedup", "hybrid"):
            content, ref_map = _deduplicate(content, preserve_structure)
            for ref, text in ref_map.items():
                token = f"D{next_token}"
                dict_map[token] = text
                content = content.replace(DEDUP_MARKER.format(ref), PATTERN_MARKER.format(token))
                next_token += 1

        if method in ("pattern", "hybrid"):
            min_len = 10 if level == 1 else (6 if level == 2 else 4)
            max_len = 30 if level == 1 else (50 if level == 2 else 100)
            patterns = _find_patterns(content, min_len, max_len, MAX_DICT_ENTRIES - next_token)
            content, pat_dict = _apply_patterns(content, patterns)
            dict_map.update(pat_dict)

        compressed_size = len(content)
        return tc.ok(
            compressed=content,
            original_size=original_size,
            compressed_size=compressed_size,
            compression_ratio=round(compressed_size / max(original_size, 1), 3),
            dictionary=dict_map,
        )

    elif op == "decompress":
        content = req.get("content")
        if not content or not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content string required")
        dict_map = req.get("dictionary", {})
        if not isinstance(dict_map, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "dictionary object required")
        content = _restore_patterns(content, dict_map)
        # Dedup markers should have been converted to pattern markers
        return tc.ok(decompressed=content)

    elif op == "analyze":
        content = req.get("content")
        if not content or not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content string required")
        if len(content) > MAX_CONTENT:
            return tc.err(tc.ERR_INVALID_INPUT, f"content exceeds {MAX_CONTENT} chars")
        level = min(max(int(req.get("compression_level", 2)), 1), 3)
        min_len = 10 if level == 1 else (6 if level == 2 else 4)
        max_len = 30 if level == 1 else (50 if level == 2 else 100)
        patterns = _find_patterns(content, min_len, max_len, 20)
        return tc.ok(
            patterns_found=[
                {"pattern": p, "count": c, "savings": s}
                for s, p, c in patterns
            ],
            original_size=len(content),
        )

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))