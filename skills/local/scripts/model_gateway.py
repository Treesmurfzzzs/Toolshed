#!/usr/bin/env python3
"""model_gateway - Unified LLM gateway for multiple providers.

Storage: <toolshed_root>/state/stores/model_gateway/usage.json
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Generator
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "model_gateway"
USAGE_FILE = STORE_DIR / "usage.json"

DEFAULT_CONFIG = {
    "default_provider": "openai",
    "providers": {
        "openai": {
            "api_key_env": "OPENAI_API_KEY",
            "base_url": "https://api.openai.com/v1",
            "models": {
                "gpt-4o": {"context_window": 128000, "pricing": {"input": 5.0, "output": 15.0}},
                "gpt-4o-mini": {"context_window": 128000, "pricing": {"input": 0.15, "output": 0.6}},
                "o1-preview": {"context_window": 128000, "pricing": {"input": 15.0, "output": 60.0}},
                "text-embedding-3-small": {"context_window": 8191, "pricing": {"input": 0.02}},
                "text-embedding-3-large": {"context_window": 8191, "pricing": {"input": 0.13}},
            }
        },
        "anthropic": {
            "api_key_env": "ANTHROPIC_API_KEY",
            "base_url": "https://api.anthropic.com/v1",
            "models": {
                "claude-3-5-sonnet-20241022": {"context_window": 200000, "pricing": {"input": 3.0, "output": 15.0}},
                "claude-3-opus-20240229": {"context_window": 200000, "pricing": {"input": 15.0, "output": 75.0}},
                "claude-3-haiku-20240307": {"context_window": 200000, "pricing": {"input": 0.25, "output": 1.25}},
            }
        },
        "google": {
            "api_key_env": "GOOGLE_API_KEY",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "models": {
                "gemini-1.5-pro": {"context_window": 2000000, "pricing": {"input": 3.5, "output": 10.5}},
                "gemini-1.5-flash": {"context_window": 1000000, "pricing": {"input": 0.075, "output": 0.3}},
            }
        },
        "cohere": {
            "api_key_env": "COHERE_API_KEY",
            "base_url": "https://api.cohere.ai/v1",
            "models": {
                "command-r-plus": {"context_window": 128000, "pricing": {"input": 3.0, "output": 15.0}},
                "command-r": {"context_window": 128000, "pricing": {"input": 0.5, "output": 1.5}},
                "embed-english-v3.0": {"context_window": 512, "pricing": {"input": 0.1}},
            }
        },
        "ollama": {
            "base_url": "http://localhost:11434",
            "models": {
                "llama3.1": {"context_window": 128000},
                "codellama": {"context_window": 16000},
                "mistral": {"context_window": 32000},
            }
        },
        "llamacpp": {
            "base_url": "http://localhost:8080",
            "models": {}
        }
    },
    "routing": {
        "reasoning": "o1-preview",
        "coding": "claude-3-5-sonnet-20241022",
        "creative": "gpt-4o",
        "fast": "gpt-4o-mini",
        "local": "ollama/llama3.1",
        "embedding": "text-embedding-3-small"
    },
    "cost_tracking": {"enabled": True},
    "fallbacks": {
        "reasoning": ["claude-3-5-sonnet-20241022", "gpt-4o"],
        "coding": ["gpt-4o", "claude-3-5-sonnet-20241022"],
        "creative": ["claude-3-5-sonnet-20241022", "gpt-4o"],
        "fast": ["claude-3-haiku-20240307", "gpt-4o-mini"],
    }
}


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    if not USAGE_FILE.exists():
        tc.atomic_write(USAGE_FILE, json.dumps({"total_cost_usd": 0.0, "by_model": {}, "by_provider": {}, "entries": []}, indent=2))


def _load_usage() -> Dict:
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"total_cost_usd": 0.0, "by_model": {}, "by_provider": {}, "entries": []}


def _save_usage(usage: Dict):
    with tc.file_lock(USAGE_FILE):
        tc.atomic_write(USAGE_FILE, json.dumps(usage, indent=2, sort_keys=True))


def _record_usage(provider: str, model: str, prompt_tokens: int, completion_tokens: int, cost_usd: float):
    usage = _load_usage()
    usage["total_cost_usd"] += cost_usd
    usage["by_model"][model] = usage["by_model"].get(model, 0.0) + cost_usd
    usage["by_provider"][provider] = usage["by_provider"].get(provider, 0.0) + cost_usd
    usage["entries"].append({
        "timestamp": time.time(),
        "provider": provider,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": cost_usd,
    })
    _save_usage(usage)


def _get_config() -> Dict:
    cfg = tc.load_config_section("notebook.yaml", "model_gateway")
    if not cfg:
        return DEFAULT_CONFIG
    # Merge with defaults
    merged = DEFAULT_CONFIG.copy()
    merged.update(cfg)
    if "providers" in cfg:
        merged["providers"] = {**DEFAULT_CONFIG["providers"], **cfg["providers"]}
    if "routing" in cfg:
        merged["routing"] = {**DEFAULT_CONFIG["routing"], **cfg["routing"]}
    if "fallbacks" in cfg:
        merged["fallbacks"] = {**DEFAULT_CONFIG["fallbacks"], **cfg["fallbacks"]}
    return merged


def _resolve_model(task_type: Optional[str], model: Optional[str], provider: Optional[str], cfg: Dict) -> tuple:
    """Resolve (provider, model) from task_type, model override, provider override."""
    if model and provider:
        return provider, model
    if model:
        # Find provider for model
        for p, p_cfg in cfg["providers"].items():
            if model in p_cfg.get("models", {}):
                return p, model
        # Not found, assume first provider that has it or default
        for p, p_cfg in cfg["providers"].items():
            if model in p_cfg.get("models", {}):
                return p, model
        return cfg["default_provider"], model
    if task_type:
        model = cfg["routing"].get(task_type)
        if model:
            # Find provider
            for p, p_cfg in cfg["providers"].items():
                if model in p_cfg.get("models", {}):
                    return p, model
    return cfg["default_provider"], cfg["routing"].get("fast", "gpt-4o-mini")


def _get_provider_client(provider: str, cfg: Dict):
    p_cfg = cfg["providers"].get(provider)
    if not p_cfg:
        raise RuntimeError(f"Provider {provider} not configured")
    
    if provider == "openai":
        import openai
        api_key = os.environ.get(p_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"{p_cfg['api_key_env']} not set")
        return openai.OpenAI(api_key=api_key, base_url=p_cfg.get("base_url"))
    elif provider == "anthropic":
        import anthropic
        api_key = os.environ.get(p_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"{p_cfg['api_key_env']} not set")
        return anthropic.Anthropic(api_key=api_key, base_url=p_cfg.get("base_url"))
    elif provider == "google":
        import google.generativeai as genai
        api_key = os.environ.get(p_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"{p_cfg['api_key_env']} not set")
        genai.configure(api_key=api_key)
        return genai
    elif provider == "cohere":
        import cohere
        api_key = os.environ.get(p_cfg["api_key_env"])
        if not api_key:
            raise RuntimeError(f"{p_cfg['api_key_env']} not set")
        return cohere.Client(api_key=api_key)
    elif provider == "ollama":
        import ollama
        return ollama.Client(host=p_cfg.get("base_url", "http://localhost:11434"))
    elif provider == "llamacpp":
        # Use openai-compatible API
        import openai
        return openai.OpenAI(base_url=p_cfg.get("base_url", "http://localhost:8080/v1"), api_key="not-needed")
    else:
        raise RuntimeError(f"Unsupported provider: {provider}")


def _call_openai(client, model: str, messages: List[Dict], **kwargs):
    return client.chat.completions.create(model=model, messages=messages, **kwargs)


def _call_anthropic(client, model: str, messages: List[Dict], **kwargs):
    # Convert messages format
    system = None
    anthropic_messages = []
    for m in messages:
        if m["role"] == "system":
            system = m["content"]
        else:
            anthropic_messages.append({"role": m["role"], "content": m["content"]})
    kwargs.pop("tools", None)  # TODO: tool conversion
    kwargs.pop("tool_choice", None)
    return client.messages.create(model=model, messages=anthropic_messages, system=system, **kwargs)


def _call_google(client, model: str, messages: List[Dict], **kwargs):
    # Use generativeai
    gm = client.GenerativeModel(model)
    # Convert messages
    contents = []
    for m in messages:
        if m["role"] == "user":
            contents.append({"role": "user", "parts": [m["content"]]})
        elif m["role"] == "assistant":
            contents.append({"role": "model", "parts": [m["content"]]})
    return gm.generate_content(contents, **kwargs)


def _call_cohere(client, model: str, messages: List[Dict], **kwargs):
    # Cohere chat API
    chat_history = []
    message = ""
    for m in messages:
        if m["role"] == "user":
            message = m["content"]
        elif m["role"] == "assistant":
            chat_history.append({"role": "CHATBOT", "message": m["content"]})
    return client.chat(message=message, chat_history=chat_history, model=model, **kwargs)


def _call_ollama(client, model: str, messages: List[Dict], **kwargs):
    return client.chat(model=model, messages=messages, **kwargs)


def _call_llamacpp(client, model: str, messages: List[Dict], **kwargs):
    return client.chat.completions.create(model=model, messages=messages, **kwargs)


PROVIDER_CALLS = {
    "openai": _call_openai,
    "anthropic": _call_anthropic,
    "google": _call_google,
    "cohere": _call_cohere,
    "ollama": _call_ollama,
    "llamacpp": _call_llamacpp,
}


def _estimate_cost(provider: str, model: str, prompt_tokens: int, completion_tokens: int, cfg: Dict) -> float:
    pricing = cfg["providers"].get(provider, {}).get("models", {}).get(model, {}).get("pricing")
    if not pricing:
        return 0.0
    input_cost = pricing.get("input", 0) * prompt_tokens / 1_000_000
    output_cost = pricing.get("output", 0) * completion_tokens / 1_000_000
    return input_cost + output_cost


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("chat", "complete", "embed", "list_models", "estimate_cost", "stream"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    cfg = _get_config()

    if op == "list_models":
        result = []
        for provider, p_cfg in cfg["providers"].items():
            for model_id, m_cfg in p_cfg.get("models", {}).items():
                result.append({
                    "provider": provider,
                    "model_id": model_id,
                    "context_window": m_cfg.get("context_window"),
                    "capabilities": m_cfg.get("capabilities", []),
                    "pricing": m_cfg.get("pricing"),
                })
        return tc.ok(models=result)

    if op == "embed":
        texts = req.get("texts")
        if not texts or not isinstance(texts, list):
            return tc.err(tc.ERR_INVALID_INPUT, "texts array required")
        model = req.get("model", cfg["routing"]["embedding"])
        provider, model = _resolve_model("embedding", model, req.get("provider"), cfg)
        # For simplicity, only support OpenAI embeddings here
        if provider == "openai":
            try:
                client = _get_provider_client(provider, cfg)
            except (RuntimeError, ImportError) as e:
                return tc.err(tc.ERR_NOT_IMPLEMENTED, f"{provider} unavailable: {e} (pip install {provider}, set its API key)")
            response = client.embeddings.create(model=model, input=texts)
            return tc.ok(embeddings=[d.embedding for d in response.data], model=model, provider=provider)
        else:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"embeddings not implemented for {provider}")

    # For chat/complete/stream, resolve model
    task_type = req.get("task_type")
    model = req.get("model")
    provider = req.get("provider")
    provider, model = _resolve_model(task_type, model, provider, cfg)
    p_cfg = cfg["providers"].get(provider, {})
    model_cfg = p_cfg.get("models", {}).get(model, {})

    if op == "estimate_cost":
        prompt_tokens = req.get("prompt_tokens", 0)
        completion_tokens = req.get("completion_tokens", 0)
        cost = _estimate_cost(provider, model, prompt_tokens, completion_tokens, cfg)
        return tc.ok(estimated_cost_usd=cost, provider=provider, model=model,
                     prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)

    # Prepare common params
    temperature = req.get("temperature", 0.7)
    max_tokens = req.get("max_tokens")
    stream = req.get("stream", False)

    if op == "complete":
        prompt = req.get("prompt")
        if not prompt:
            return tc.err(tc.ERR_INVALID_INPUT, "prompt required")
        messages = [{"role": "user", "content": prompt}]
    else:  # chat or stream
        messages = req.get("messages")
        if not messages or not isinstance(messages, list):
            return tc.err(tc.ERR_INVALID_INPUT, "messages array required")

    # Validate messages
    for m in messages:
        if "role" not in m or "content" not in m:
            return tc.err(tc.ERR_INVALID_INPUT, "each message must have role and content")

    # Get client
    try:
        client = _get_provider_client(provider, cfg)
    except (RuntimeError, ImportError) as e:      # SDK not installed or no API key
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"{provider} unavailable: {e} (pip install {provider}, set its API key)")

    # Call provider with fallbacks
    fallbacks = cfg["fallbacks"].get(task_type, []) if task_type else []
    attempt_providers = [provider] + [p for p in fallbacks if p != provider]
    last_error = None

    for attempt_provider in attempt_providers:
        if attempt_provider != provider:
            # Re-resolve model for fallback provider
            attempt_provider, attempt_model = _resolve_model(task_type, None, attempt_provider, cfg)
        else:
            attempt_model = model

        try:
            client = _get_provider_client(attempt_provider, cfg)
            call_fn = PROVIDER_CALLS.get(attempt_provider)
            if not call_fn:
                continue

            kwargs = {"temperature": temperature}
            if max_tokens:
                kwargs["max_tokens"] = max_tokens
            if stream:
                kwargs["stream"] = True

            if op == "stream":
                # Streaming response
                def stream_generator():
                    try:
                        if attempt_provider == "openai":
                            for chunk in call_fn(client, attempt_model, messages, **kwargs):
                                delta = chunk.choices[0].delta if chunk.choices else {}
                                yield {"delta": {"content": delta.content} if delta.content else {}, "finish_reason": chunk.choices[0].finish_reason if chunk.choices else None}
                        elif attempt_provider == "anthropic":
                            # Anthropic streaming
                            with client.messages.stream(model=attempt_model, messages=[{"role": m["role"], "content": m["content"]} for m in messages], **kwargs) as stream:
                                for text in stream.text_stream:
                                    yield {"delta": {"content": text}}
                        elif attempt_provider == "ollama":
                            for chunk in call_fn(client, attempt_model, messages, stream=True, **kwargs):
                                yield {"delta": {"content": chunk.get("message", {}).get("content", "")}}
                        else:
                            yield {"error": f"streaming not implemented for {attempt_provider}"}
                    except Exception as e:
                        yield {"error": str(e)}
                return tc.ok(stream=stream_generator())
            else:
                response = call_fn(client, attempt_model, messages, **kwargs)
                # Normalize response
                if attempt_provider == "openai":
                    content = response.choices[0].message.content
                    tool_calls = response.choices[0].message.tool_calls if hasattr(response.choices[0].message, "tool_calls") else None
                    usage = response.usage
                elif attempt_provider == "anthropic":
                    content = response.content[0].text if response.content else ""
                    tool_calls = None
                    usage = response.usage
                elif attempt_provider == "google":
                    content = response.text if hasattr(response, "text") else str(response)
                    tool_calls = None
                    usage = None
                elif attempt_provider == "ollama":
                    content = response["message"]["content"]
                    tool_calls = None
                    usage = {"prompt_tokens": response.get("prompt_eval_count", 0), "completion_tokens": response.get("eval_count", 0)}
                else:
                    content = str(response)
                    tool_calls = None
                    usage = None

                # Record usage
                if usage and cfg.get("cost_tracking", {}).get("enabled", True):
                    prompt_tokens = usage.get("prompt_tokens", 0)
                    completion_tokens = usage.get("completion_tokens", 0)
                    cost = _estimate_cost(attempt_provider, attempt_model, prompt_tokens, completion_tokens, cfg)
                    _record_usage(attempt_provider, attempt_model, prompt_tokens, completion_tokens, cost)

                return tc.ok(
                    response={"id": str(uuid.uuid4()), "model": attempt_model, "choices": [{
                        "message": {"role": "assistant", "content": content, "tool_calls": tool_calls},
                        "finish_reason": "stop"
                    }], "usage": usage},
                    provider=attempt_provider,
                    model=attempt_model,
                )
        except Exception as e:
            last_error = e
            continue

    return tc.err(tc.ERR_PROVIDER_ERROR, f"all providers failed: {last_error}")

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))