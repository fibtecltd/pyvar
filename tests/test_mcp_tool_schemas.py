"""tests/test_mcp_tool_schemas.py — the MCP tools tell Claude the truth about their list parameters.

Reasoning:
- portal/functions.json calls a list parameter such as `weights` an `object` (its OpenAPI schema is an
  anyOf, which has no `type`), and the MCP tool schemas were generated from that word. In a recorded Claude
  Code session Claude read it literally and sent `{"equities": 0.5, ...}` for `weights`; the API refused it
  (422, "Input should be a valid list"). scripts/generate_param_shapes.py now writes the real structure
  of those parameters from the live OpenAPI schema, and scripts/generate_mcp_tools.py uses it.
- These tests pin the result: the committed shapes are the live ones, every tool's schema is valid JSON
  Schema, the trial lane's example for every function it allows passes its own tool's schema, and the
  mistake that was seen (a dictionary where a list belongs) is rejected by the schema, not only by the API.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

jsonschema = pytest.importorskip("jsonschema")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "plugins" / "mcp"))

import generate_param_shapes as shapes_script  # noqa: E402

from pyvar_mcp._generated import FUNCTIONS  # noqa: E402

TOOLS = {f["tool_name"]: f for f in FUNCTIONS}
CATALOGUE = {f["name"]: f for f in json.loads((ROOT / "portal" / "functions.json").read_text())}
TRIAL_EXAMPLES = json.loads((ROOT / "api" / "trial_examples.json").read_text())


def test_the_committed_parameter_shapes_are_the_live_ones():
    committed = (ROOT / "scripts" / "data" / "param_shapes.json").read_text()
    assert committed == shapes_script.render(shapes_script.build()), (
        "scripts/data/param_shapes.json is stale: run python3 scripts/generate_param_shapes.py, "
        "then python3 scripts/generate_mcp_tools.py"
    )


def test_there_is_a_tool_for_every_catalogue_function():
    assert set(TOOLS) == set(CATALOGUE)


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_every_tool_schema_is_valid_json_schema(name: str):
    jsonschema.Draft202012Validator.check_schema(TOOLS[name]["input_schema"])


def test_no_list_parameter_is_described_as_a_bare_object():
    """A parameter the API only accepts as a list must not be offered to the model as `object`."""
    shapes = json.loads((ROOT / "scripts" / "data" / "param_shapes.json").read_text())
    bare = {"type": "object", "additionalProperties": True}
    offenders = []
    for path, params in shapes["params"].items():
        name = path.rsplit("/", 1)[-1]
        for param, label in params.items():
            prop = TOOLS[name]["input_schema"]["properties"][param]
            if "[]" in label and (prop.get("type") == "object" or prop == bare):
                offenders.append(f"{name}.{param}")
    assert not offenders, f"list parameters still described as object: {offenders[:5]}"


def test_weights_and_covariance_are_lists_to_the_model_and_a_dictionary_is_refused():
    schema = TOOLS["parametric_delta_normal_var"]["input_schema"]
    body = {
        "weights": [0.5, 0.3, 0.2],
        "cov_matrix": [[0.000144, 0.0, 0.0], [0.0, 0.000016, 0.0], [0.0, 0.0, 0.000036]],
        "portfolio_value": 10_000_000,
    }
    jsonschema.validate(body, schema)
    for wrong in ({"equities": 0.5, "bonds": 0.3, "fx": 0.2}, "0.5, 0.3, 0.2"):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**body, "weights": wrong}, schema)


def test_an_optional_number_is_a_number_not_an_object():
    """`skewness` is `number | null` in the API; the old catalogue word for it was `object`."""
    prop = TOOLS["cornish_fisher_var"]["input_schema"]["properties"]["skewness"]
    assert prop["type"] == "number"


@pytest.mark.parametrize("name", sorted(TRIAL_EXAMPLES))
def test_the_trial_example_for_a_function_passes_its_own_tools_schema(name: str):
    example: dict[str, Any] = TRIAL_EXAMPLES[name]
    jsonschema.validate(example, TOOLS[name]["input_schema"])
