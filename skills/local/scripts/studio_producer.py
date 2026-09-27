#!/usr/bin/env python3
"""studio_producer - Generate studio-quality productions from workspace sources.

Storage: <toolshed_root>/state/stores/studio_producer/
  productions/          - per-production state files
  templates/            - custom templates
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "studio_producer"
PRODUCTIONS_DIR = STORE_DIR / "productions"
TEMPLATES_DIR = STORE_DIR / "templates"

BUILTIN_TEMPLATES = {
    "podcast": {
        "name": "Podcast Script",
        "category": "audio",
        "description": "Two-host podcast dialogue from sources",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "host_names": {"type": "array", "items": {"type": "string"}, "default": ["Alex", "Jordan"]},
            "duration_minutes": {"type": "integer", "default": 15},
            "tone": {"type": "string", "enum": ["casual", "professional", "educational"], "default": "casual"},
        },
        "template": """# Podcast Script: {{ topic }}

**Hosts:** {% for name in host_names %}{{ name }}{% if not loop.last %}, {% endif %}{% endfor %}
**Duration:** {{ duration_minutes }} minutes
**Tone:** {{ tone }}

---

{% set sources = sources | sort(attribute='metadata.source_type') %}
{% for source in sources %}
## Source: {{ source.metadata.file_name or source.metadata.url or source.metadata.video_id or source.metadata.repo_url }}
{{ source.text[:2000] }}
---
{% endfor %}

## Script

**{{ host_names[0] }}:** Welcome to the show! Today we're diving into {{ topic }}.

**{{ host_names[1] }}:** That's right, {{ host_names[0] }}. We've got some fascinating insights from our research.

{% for source in sources %}
**{{ host_names[loop.index0 % 2] }}:** {{ source.text[:500] }}...
{% endfor %}

**{{ host_names[0] }}:** That wraps up our deep dive into {{ topic }}. Thanks for listening!

**{{ host_names[1] }}:** See you next time!
"""
    },
    "study_guide": {
        "name": "Study Guide",
        "category": "education",
        "description": "Structured learning material with sections and exercises",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "level": {"type": "string", "enum": ["beginner", "intermediate", "advanced"], "default": "intermediate"},
            "sections": {"type": "integer", "default": 5},
        },
        "template": """# Study Guide: {{ topic }}

**Level:** {{ level | capitalize }}
**Sections:** {{ sections }}

---

{% for i in range(sections) %}
## Section {{ i + 1 }}: {{ "Key Concepts" if i == 0 else "Deep Dive" if i < sections - 1 else "Summary & Exercises" }}

{% for source in sources %}
### From {{ source.metadata.file_name or source.metadata.url or "Source" }}
{{ source.text[:1000] }}

{% endfor %}

### Key Takeaways
- Point 1
- Point 2
- Point 3

### Exercise {{ i + 1 }}
1. Question 1
2. Question 2

---
{% endfor %}

## Summary
{{ topic }} covers essential concepts including...
"""
    },
    "faq": {
        "name": "FAQ Generator",
        "category": "reference",
        "description": "Extract Q&A pairs from sources",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "max_questions": {"type": "integer", "default": 10},
        },
        "template": """# FAQ: {{ topic }}

Generated from {{ sources | length }} sources.

---

{% for i in range(max_questions) %}
## Q{{ i + 1 }}: How does {{ topic }} work?

**A:** Based on our sources, {{ sources[i % sources | length].text[:300] }}...

---
{% endfor %}
"""
    },
    "timeline": {
        "name": "Timeline Generator",
        "category": "reference",
        "description": "Chronological event extraction from sources",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "date_format": {"type": "string", "default": "%Y-%m-%d"},
        },
        "template": """# Timeline: {{ topic }}

Events extracted from sources.

---

{% for source in sources %}
## {{ source.metadata.file_name or "Source" }}

{{ source.text[:500] }}

---
{% endfor %}

## Chronological Summary

| Date | Event | Source |
|------|-------|--------|
| TBD  | Event 1 | Source 1 |
| TBD  | Event 2 | Source 2 |
"""
    },
    "briefing": {
        "name": "Executive Briefing",
        "category": "business",
        "description": "Executive summary with key points and recommendations",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "audience": {"type": "string", "default": "executives"},
            "max_points": {"type": "integer", "default": 5},
        },
        "template": """# Executive Briefing: {{ topic }}

**Audience:** {{ audience }}
**Date:** {{ now().strftime("%Y-%m-%d") }}
**Classification:** Internal

---

## Executive Summary

Based on analysis of {{ sources | length }} sources, here are the key findings:

## Key Findings

{% for i in range(max_points) %}
{{ i + 1 }}. **Finding {{ i + 1 }}:** {{ sources[i % sources | length].text[:200] }}...
{% endfor %}

## Recommendations

1. Immediate action on...
2. Further investigation into...
3. Stakeholder alignment on...

## Risks & Considerations

- Risk 1: Description
- Risk 2: Description

---

*Prepared by Toolshed Studio Producer*
"""
    },
    "report": {
        "name": "Structured Report",
        "category": "analysis",
        "description": "Structured analysis with findings and evidence",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "sections": {"type": "integer", "default": 4},
        },
        "template": """# Report: {{ topic }}

## Abstract

This report analyzes {{ topic }} based on {{ sources | length }} sources.

## Methodology

Sources were ingested via Toolshed Source Manager and analyzed using Agent Orchestrator.

## Findings

{% for i in range(sections) %}
### Section {{ i + 1 }}

{% for source in sources %}
{{ source.text[:500] }}

---
{% endfor %}

## Conclusions

Based on the analysis...

## Appendices

- Source List
- Methodology Details
"""
    },
    "newsletter": {
        "name": "Newsletter Digest",
        "category": "content",
        "description": "Curated digest format for regular updates",
        "parameters": {
            "topic": {"type": "string", "required": True},
            "issue_number": {"type": "integer", "default": 1},
            "date": {"type": "string", "default": "today"},
        },
        "template": """# {{ topic }} Weekly - Issue #{{ issue_number }}

*{{ date }}*

---

## This Week's Highlights

{% for i, source in enumerate(sources[:5]) %}
### {{ i + 1 }}. {{ source.metadata.file_name or "Update" }}

{{ source.text[:300] }}...

[Read more](#)
---
{% endfor %}

## Quick Links

- [Source 1](url)
- [Source 2](url)

---

*Stay informed with Toolshed Studio*
"""
    },
}

DEFAULT_CONFIG = {
    "tts_provider": "openai",
    "templates_dir": "studio_templates",
    "max_productions": 100,
}


def _ensure_store():
    PRODUCTIONS_DIR.mkdir(parents=True, exist_ok=True)
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    for tid, tmpl in BUILTIN_TEMPLATES.items():
        tf = TEMPLATES_DIR / f"{tid}.json"
        if not tf.exists():
            tc.atomic_write(tf, json.dumps({
                "template_id": tid,
                "name": tmpl["name"],
                "category": tmpl["category"],
                "description": tmpl["description"],
                "parameters": tmpl["parameters"],
                "template": tmpl["template"],
                "builtin": True,
                "created_at": time.time(),
            }, indent=2))


def _production_file(production_id: str) -> Path:
    return PRODUCTIONS_DIR / f"{production_id}.json"


def _template_file(template_id: str) -> Path:
    return TEMPLATES_DIR / f"{template_id}.json"


def _load_production(production_id: str) -> Optional[Dict]:
    path = _production_file(production_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_production(production_id: str, data: Dict):
    path = _production_file(production_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_template(template_id: str) -> Optional[Dict]:
    # Check builtin first
    if template_id in BUILTIN_TEMPLATES:
        return {"template_id": template_id, **BUILTIN_TEMPLATES[template_id], "builtin": True}
    path = _template_file(template_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_template(template_id: str, data: Dict):
    path = _template_file(template_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _list_templates() -> List[Dict]:
    templates = []
    # Builtin
    for tid, tmpl in BUILTIN_TEMPLATES.items():
        templates.append({
            "template_id": tid,
            "name": tmpl["name"],
            "category": tmpl["category"],
            "description": tmpl["description"],
            "builtin": True,
        })
    # Custom
    for f in TEMPLATES_DIR.glob("*.json"):
        tid = f.stem
        if tid not in BUILTIN_TEMPLATES:
            try:
                t = json.loads(f.read_text(encoding="utf-8"))
                templates.append({
                    "template_id": t.get("template_id", tid),
                    "name": t.get("name", tid),
                    "category": t.get("category", "custom"),
                    "description": t.get("description", ""),
                    "builtin": False,
                })
            except Exception:
                pass
    return templates


def _render_template(template: str, context: Dict) -> str:
    try:
        from jinja2 import Template, Environment, BaseLoader
        env = Environment(loader=BaseLoader())
        env.globals.update({"now": lambda: time.strftime("%Y-%m-%d")})
        template_obj = env.from_string(template)
        return template_obj.render(**context)
    except ImportError:
        # Fallback: simple string replacement
        result = template
        for key, value in context.items():
            if isinstance(value, (str, int, float, bool)):
                result = result.replace(f"{{{{ {key} }}}}", str(value))
        return result


def _gather_sources(workspace_id: Optional[str], source_ids: Optional[List[str]]) -> List[Dict]:
    sources = []
    if source_ids:
        for sid in source_ids:
            result = rt_dispatch("source_manager", {"operation": "get_source", "source_id": sid})
            if result.get("status") == "ok":
                for chunk in result.get("chunks", []):
                    sources.append({"source_id": sid, "chunk_id": chunk["chunk_id"], "text": chunk["text"], "metadata": {"source_id": sid}})
    elif workspace_id:
        ws_result = rt_dispatch("workspace_manager", {"operation": "open", "workspace_id": workspace_id})
        if ws_result.get("status") == "ok":
            for sid in ws_result.get("source_ids", []):
                result = rt_dispatch("source_manager", {"operation": "get_source", "source_id": sid})
                if result.get("status") == "ok":
                    for chunk in result.get("chunks", []):
                        sources.append({"source_id": sid, "chunk_id": chunk["chunk_id"], "text": chunk["text"], "metadata": {"source_id": sid}})
    return sources


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("generate", "preview", "export", "list_templates", "create_template", "delete_template"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    if op == "list_templates":
        return tc.ok(templates=_list_templates())

    if op == "create_template":
        template_id = req.get("template_id") or req.get("template_name", "").lower().replace(" ", "-")
        if not template_id:
            return tc.err(tc.ERR_INVALID_INPUT, "template_id or template_name required")
        if template_id in BUILTIN_TEMPLATES or _template_file(template_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"template {template_id} already exists")
        template_content = req.get("template_content")
        if not template_content:
            return tc.err(tc.ERR_INVALID_INPUT, "template_content required")
        name = req.get("template_name", template_id)
        template = {
            "template_id": template_id,
            "name": req.get("template_name", template_id),
            "category": req.get("template_category", "custom"),
            "description": req.get("template_description", ""),
            "parameters": req.get("parameters", {}),
            "template": template_content,
            "builtin": False,
            "created_at": time.time(),
        }
        _save_template(template_id, template)
        return tc.ok(template_id=template_id, name=name, created_at=template["created_at"])

    if op == "delete_template":
        template_id = req.get("template_id")
        if not template_id:
            return tc.err(tc.ERR_INVALID_INPUT, "template_id required")
        if template_id in BUILTIN_TEMPLATES:
            return tc.err(tc.ERR_INVALID_INPUT, "cannot delete builtin template")
        path = _template_file(template_id)
        if not path.exists():
            return tc.err(tc.ERR_NOT_FOUND, f"template {template_id} not found")
        path.unlink()
        return tc.ok(template_id=template_id, deleted=True)

    template_id = req.get("template_id")
    if not template_id:
        return tc.err(tc.ERR_INVALID_INPUT, "template_id required")
    template = _load_template(template_id)
    if not template:
        return tc.err(tc.ERR_NOT_FOUND, f"template {template_id!r} not found")

    # Validate parameters
    params = req.get("parameters", {})
    for p_name, p_def in template.get("parameters", {}).items():
        if p_def.get("required") and p_name not in params:
            return tc.err(tc.ERR_INVALID_INPUT, f"parameter {p_name} required")

    workspace_id = req.get("workspace_id")
    source_ids = req.get("source_ids")

    # Gather sources
    sources = _gather_sources(workspace_id, source_ids)
    if not sources:
        return tc.err(tc.ERR_INVALID_INPUT, "no sources available for generation")

    # Prepare context
    context = {
        "topic": params.get("topic", "Untitled"),
        "sources": sources,
        "params": params,
        "now": lambda: time.strftime("%Y-%m-%d"),
    }
    # Add template-specific params
    for k, v in params.items():
        context[k] = v

    if op == "generate":
        production_id = req.get("production_id") or f"prod-{uuid.uuid4().hex[:8]}"
        format = req.get("format", "markdown")
        
        content = _render_template(template["template"], context)
        
        metadata = {
            "template_id": template_id,
            "template_name": template.get("name", template_id),
            "parameters": params,
            "source_count": len(sources),
            "format": format,
        }
        
        production = {
            "production_id": production_id,
            "template_id": template_id,
            "workspace_id": workspace_id,
            "source_ids": [s["source_id"] for s in sources],
            "parameters": params,
            "content": content,
            "format": format,
            "metadata": metadata,
            "created_at": time.time(),
            "created_by": os.environ.get("TOOLSHED_ACTOR", "unattributed"),
        }
        
        PRODUCTIONS_DIR.mkdir(parents=True, exist_ok=True)
        _save_production(production_id, production)
        
        return tc.ok(production_id=production_id, content=content, format=format, metadata=metadata)

    elif op == "preview":
        content = _render_template(template["template"], context)
        preview = content[:1000] + ("..." if len(content) > 1000 else "")
        return tc.ok(template_id=template_id, preview=preview, total_length=len(content))

    elif op == "export":
        format = req.get("format", "markdown")
        production_id = req.get("production_id") or f"prod-{uuid.uuid4().hex[:8]}"
        
        content = _render_template(template["template"], context)
        
        # Export
        BUILDS_DIR = Path(os.environ.get("TOOLSHED_BUILDS", "D:/toolshed_builds"))
        export_dir = BUILDS_DIR / "studio_exports" / production_id
        export_dir.mkdir(parents=True, exist_ok=True)
        
        if format == "markdown":
            export_path = export_dir / f"{production_id}.md"
            export_path.write_text(content, encoding="utf-8")
        elif format == "html":
            export_path = export_dir / f"{production_id}.html"
            # Simple markdown to HTML
            html = content.replace("\n\n", "</p><p>").replace("\n", "<br>")
            html = f"<html><body><p>{html}</p></body></html>"
            export_path.write_text(html, encoding="utf-8")
        elif format == "pdf":
            # Would need external tool
            return tc.err(tc.ERR_NOT_IMPLEMENTED, "PDF export requires external tool")
        elif format == "audio":
            # Would need TTS
            return tc.err(tc.ERR_NOT_IMPLEMENTED, "audio export requires TTS provider")
        else:
            return tc.err(tc.ERR_INVALID_INPUT, f"format {format} not supported")
        
        return tc.ok(production_id=production_id, export_path=str(export_path), format=format)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))