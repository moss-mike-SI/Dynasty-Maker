"""Tool definitions for Ollama, generated from the pydantic models in dynasty.tools."""

from __future__ import annotations

from typing import Any

from dynasty.tools import TOOLS


def _clean(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline simple Optional[...] (anyOf with null) so small models read the schema easily."""
    props = {}
    for name, p in schema.get("properties", {}).items():
        p = dict(p)
        p.pop("title", None)
        if "anyOf" in p:
            kinds = [x for x in p.pop("anyOf") if x.get("type") != "null"]
            if len(kinds) == 1:
                p.update(kinds[0])
        props[name] = p
    return {"type": "object", "properties": props, "required": schema.get("required", [])}


def tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": _clean(model.model_json_schema()),
            },
        }
        for name, (_, model, desc) in TOOLS.items()
    ]
