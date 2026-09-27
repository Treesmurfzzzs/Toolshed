---
name: context_compressor
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Compress context by removing redundancy, deduplicating repeated information, and encoding common patterns. Reduces token usage while preserving semantic meaning for agent context windows.

## Input Contract
- operation (enum: compress|decompress|analyze, required)
- content (string, required for compress, decompress) - text to compress/decompress
- method (enum: dedup|pattern|hybrid, optional, default hybrid) - compression method
- preserve_structure (boolean, optional, default true) - keep paragraph/code boundaries
- dictionary (object, optional) - custom pattern dictionary for pattern method
- compression_level (integer, optional, default 2) - 1=light, 2=medium, 3=aggressive

## Output Contract
- compressed (string, for compress) - compressed content with markers
- decompressed (string, for decompress) - restored content
- original_size (integer)
- compressed_size (integer)
- compression_ratio (number)
- patterns_found (array[object], for analyze) - {pattern, count, savings}
- dictionary (object, for compress) - generated pattern dictionary

## Validation Rules
- content required, max 100KB
- method must be valid
- compression_level 1-3
- dictionary keys must be strings, values strings

## Retry Logic
- Transient errors: up to 3 attempts (read-only)
- Permanent errors: fail immediately

## Side Effects
- Event emitted: skill.action_performed
- Audit entry: logged
- No persistent storage

## Error Codes
- ERR_INVALID_INPUT: Invalid arguments, content too large, invalid dictionary
- ERR_PERMISSION_DENIED: ACL check failed
- ERR_TIMEOUT: Operation exceeded timeout

## Notes
- Dedup: removes duplicate lines/blocks, replaces with references
- Pattern: finds repeated substrings, builds dictionary, replaces with tokens
- Hybrid: applies dedup then pattern
- Markers use [[REF:n]] format for dedup, {{TOKEN}} for patterns
- Integrates with: token_budget_manager, context_summarizer
- Use before sending large context to LLMs