"""Chat loop: send the question, run tool calls, feed results back, stop at the round limit."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel

from dynasty.agent.prompts import SYSTEM_PROMPT
from dynasty.agent.schemas import tool_definitions
from dynasty.config import env, settings
from dynasty.tools import ToolError, call


class AgentError(RuntimeError):
    pass


def _client(host: str | None = None):
    import ollama

    return ollama.Client(host=host or env().ollama_host or None)


def _capabilities(client, model: str) -> list[str]:
    info = client.show(model)
    caps = getattr(info, "capabilities", None)
    if caps is None and isinstance(info, dict):
        caps = info.get("capabilities")
    return list(caps or [])


def pick_model(client) -> str:
    """settings.yaml agent.model, or else the first installed model that supports tool calling."""
    configured = settings().agent.model
    if configured:
        caps = _capabilities(client, configured)
        if "tools" not in caps:
            raise AgentError(
                f"Model {configured} does not support tool calling (capabilities: {caps})."
            )
        return configured
    listed = client.list()
    models = getattr(listed, "models", None) or (
        listed.get("models", []) if isinstance(listed, dict) else []
    )
    names = [getattr(m, "model", None) or m.get("model") or m.get("name") for m in models]
    for name in names:
        try:
            if "tools" in _capabilities(client, name):
                return name
        except Exception:
            continue
    raise AgentError(
        "No installed Ollama model supports tool calling. Pull one (for example "
        "`ollama pull qwen3:8b` or `ollama pull llama3.1:8b`) and set agent.model in "
        "config/settings.yaml."
    )


def compact(result: BaseModel, max_items: int = 8) -> str:
    """Tool output as compact JSON: rounded numbers, long lists trimmed to the top rows."""

    def trim(x: Any) -> Any:
        if isinstance(x, float):
            return round(x, 2)
        if isinstance(x, list):
            return [trim(i) for i in x[:max_items]]
        if isinstance(x, dict):
            return {k: trim(v) for k, v in x.items() if v not in (None, [], "")}
        return x

    return json.dumps(trim(result.model_dump(mode="json")), separators=(",", ":"))


def _tool_calls(message: Any) -> list[tuple[str, dict]]:
    calls = getattr(message, "tool_calls", None) or (
        message.get("tool_calls") if isinstance(message, dict) else None
    )
    out = []
    for c in calls or []:
        fn = getattr(c, "function", None) or c.get("function", {})
        name = getattr(fn, "name", None) or fn.get("name")
        args = getattr(fn, "arguments", None) if not isinstance(fn, dict) else fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
            except json.JSONDecodeError:
                args = {}
        out.append((name, dict(args or {})))
    return out


def _content(message: Any) -> str:
    return (
        getattr(message, "content", None)
        if not isinstance(message, dict)
        else message.get("content")
    ) or ""


def run(
    question: str, history: list[dict] | None = None, client=None, model: str | None = None
) -> Iterator[dict]:
    """Yields events: {"type": "tool_call"|"tool_result"|"answer"|"error", ...}."""
    client = client or _client()
    cfg = settings().agent
    try:
        model = model or pick_model(client)
    except Exception as e:  # noqa: BLE001 - shown to the user as-is
        yield {"type": "error", "text": f"Ollama: {e}"}
        return
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages += [
        m for m in (history or []) if m.get("role") in ("user", "assistant") and m.get("content")
    ]
    messages.append({"role": "user", "content": question})
    tools = tool_definitions()
    for _ in range(cfg.max_rounds):
        resp = client.chat(
            model=model, messages=messages, tools=tools, options={"temperature": cfg.temperature}
        )
        msg = getattr(resp, "message", None) or resp["message"]
        calls = _tool_calls(msg)
        if not calls:
            yield {"type": "answer", "text": _content(msg), "model": model}
            return
        messages.append(
            {
                "role": "assistant",
                "content": _content(msg),
                "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls],
            }
        )
        for name, args in calls:
            yield {"type": "tool_call", "name": name, "arguments": args}
            try:
                payload = compact(call(name, args))
            except (ToolError, ValueError) as e:
                payload = json.dumps({"error": str(e)})
            yield {"type": "tool_result", "name": name, "content": payload}
            messages.append({"role": "tool", "content": payload, "tool_name": name})
    yield {
        "type": "answer",
        "model": model,
        "text": "I hit the limit of tool calls for one question. Try asking something narrower.",
    }


def ask(question: str, history: list[dict] | None = None, client=None) -> dict:
    """Run to completion. Returns {"answer", "tools": [names], "events": [...]}."""
    events = list(run(question, history, client))
    final = next((e for e in reversed(events) if e["type"] in ("answer", "error")), {"text": ""})
    return {
        "answer": final.get("text", ""),
        "tools": [e["name"] for e in events if e["type"] == "tool_call"],
        "events": events,
        "model": final.get("model"),
    }
