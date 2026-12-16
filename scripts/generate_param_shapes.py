#!/usr/bin/env python3
"""scripts/generate_param_shapes.py — the real structure of every list or mapping parameter.

Reasoning:
- portal/functions.json gives every parameter one word for its type, taken from the OpenAPI schema's
  `type` key. A list parameter such as `weights` or `returns` is declared `anyOf [number[], number[][]]`,
  which has no `type` key, so the catalogue says `object` for it: 530 parameters, the large majority of
  the list inputs. The MCP tool schemas were generated from that word, so Claude Code was told that
  `weights` is an object, and in a recorded session it sent `{"equities": 0.5, ...}`, which the API
  refused (422, "Input should be a valid list").
- The truth is in the live OpenAPI schema, which sync_skills.py already reads for the skills' parameter
  tables. This script writes the structural part of it, for those 530 parameters only, to
  scripts/data/param_shapes.json: type, items, anyOf, additionalProperties, enum and item-count bounds,
  with `null` alternatives dropped (a parameter that may be omitted is simply not required) and titles,
  descriptions and defaults left out. The 11 distinct shapes are written once, under a readable name such
  as "number[] | number[][]", and each parameter points at one. scripts/generate_mcp_tools.py reads that file, so the MCP generator
  and its CI drift check stay standard-library only (CI installs nothing but black for it).
- tests/test_mcp_tool_schemas.py regenerates the shapes from the live app and fails when the committed file
  is stale, so a new or changed parameter cannot reach the MCP tools with the wrong type.
- portal/functions.json is left as it is: other consumers (the portal's function pages, the client
  generator) read its `type`, and changing that is a separate decision.

Usage (repo root, with the app's dependencies installed):
    python3 scripts/generate_param_shapes.py            # write scripts/data/param_shapes.json
    python3 scripts/generate_param_shapes.py --check    # fail if the committed file is stale
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
FUNCTIONS_JSON = REPO_ROOT / "portal" / "functions.json"
OUTPUT = REPO_ROOT / "scripts" / "data" / "param_shapes.json"

# the JSON Schema keywords that describe a value's structure
_STRUCTURAL = ("type", "enum", "minItems", "maxItems")


def clean(schema: dict[str, Any], components: dict[str, Any]) -> dict[str, Any]:
    """The structural part of one OpenAPI schema, with `null` alternatives dropped."""
    if "$ref" in schema:
        schema = components[schema["$ref"].rsplit("/", 1)[-1]]
    if "anyOf" in schema:
        alternatives = [clean(a, components) for a in schema["anyOf"] if a.get("type") != "null"]
        return alternatives[0] if len(alternatives) == 1 else {"anyOf": alternatives}
    out: dict[str, Any] = {k: schema[k] for k in _STRUCTURAL if k in schema}
    if "items" in schema:
        out["items"] = clean(schema["items"], components)
    extra = schema.get("additionalProperties")
    if isinstance(extra, dict):
        out["additionalProperties"] = clean(extra, components)
    elif extra is not None:
        out["additionalProperties"] = extra
    return out


def label(schema: dict[str, Any]) -> str:
    """A short readable name for a structure: `number[] | number[][]`, `{str: number}`, `object`."""
    if "anyOf" in schema:
        return " | ".join(label(a) for a in schema["anyOf"])
    kind = schema.get("type", "any")
    if kind == "array":
        return label(schema.get("items", {})) + "[]"
    if kind == "object":
        extra = schema.get("additionalProperties")
        return "{str: " + label(extra) + "}" if isinstance(extra, dict) else "object"
    return str(kind)


def build() -> dict[str, Any]:
    """The distinct shapes and, per function path, which one each object or array parameter has."""
    os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
    os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
    sys.path.insert(0, str(REPO_ROOT))
    from main import create_app

    spec = create_app().openapi()
    components = spec["components"]["schemas"]
    catalogue = {f["path"]: f for f in json.loads(FUNCTIONS_JSON.read_text())}
    shapes: dict[str, dict[str, Any]] = {}
    params: dict[str, dict[str, str]] = {}
    for path, entry in catalogue.items():
        post = spec["paths"][path]["post"]
        schema = post["requestBody"]["content"]["application/json"]["schema"]
        if "$ref" in schema:
            schema = components[schema["$ref"].rsplit("/", 1)[-1]]
        properties = schema.get("properties", {})
        for param in entry["params"]:
            if param["type"] in ("object", "array"):
                shape = clean(properties[param["name"]], components)
                shapes[label(shape)] = shape
                params.setdefault(path, {})[param["name"]] = label(shape)
    return {"shapes": shapes, "params": params}


def render(shapes: dict[str, Any]) -> str:
    return json.dumps(shapes, indent=1, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed file is stale")
    args = parser.parse_args()
    shapes = build()
    text = render(shapes)
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != text:
            print(f"{OUTPUT.relative_to(REPO_ROOT)} is stale: run {Path(__file__).name}")
            return 1
        return 0
    OUTPUT.write_text(text)
    total = sum(len(names) for names in shapes["params"].values())
    print(
        f"wrote {OUTPUT.relative_to(REPO_ROOT)}: {total} parameters of {len(shapes['params'])} "
        f"functions, {len(shapes['shapes'])} distinct shapes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
