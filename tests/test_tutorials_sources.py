"""tests/test_tutorials_sources.py — the tutorial sources stay true to the API they teach.

Reasoning:
- docs/tutorials/src/*.md are built into docs/tutorials/*.md by scripts/generate_tutorials.py, which runs
  them against a local pyvar API and fails when a surface disagrees or a prose claim stops being true. That
  needs a server and numpy, so it is run by hand (`--check`), not in CI. These tests are the cheap half that CI
  can always run: they read the sources and check, against the function catalogue (portal/functions.json),
  that every function a tutorial calls exists in the namespace it is called on, that every keyword it passes
  is a real parameter, that no required parameter is forgotten, that each surfaces block names a real function
  and variables the tutorial defines, that a tutorial's call budget fits the free tier's daily limit (a reader
  with a free key must be able to run the whole page), that links resolve and that no key is typed into a page.
- A catalogue change that renames a function or a parameter therefore fails here, in the same pull request,
  instead of leaving a tutorial that no longer runs.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from config import get_settings

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "docs" / "tutorials" / "src"
OUT_DIR = ROOT / "docs" / "tutorials"
SOURCES = sorted(SRC_DIR.glob("*.md"))
FUNCTIONS = {f["name"]: f for f in json.loads((ROOT / "portal" / "functions.json").read_text())}

# the catalogue's domain key -> the attribute of pyvar_client.Client that serves it
NAMESPACE = {
    "market-risk": "market_risk",
    "credit-risk": "credit_risk",
    "liquidity": "liquidity_risk",
    "operational": "operational_risk",
    "portfolio": "portfolio",
    "alm": "alm",
    "derivatives": "derivatives",
    "regulatory": "regulatory",
}
BLOCK = re.compile(r"^```([A-Za-z0-9_+-]*)([^\n]*)\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
TEMPLATE = re.compile(r"\{\{\s*(.+?)\s*(?:\|\s*([^|}]*?))?\s*\}\}")


def _meta(text: str) -> dict[str, str]:
    match = FRONT.match(text)
    assert match, "a tutorial source must start with a --- front matter block"
    return {
        k.strip(): v.strip()
        for k, _, v in (line.partition(":") for line in match.group(1).splitlines())
    }


def _blocks(text: str) -> list[tuple[str, list[str], str]]:
    return [(m.group(1), m.group(2).split(), m.group(3)) for m in BLOCK.finditer(text)]


def _client_calls(code: str) -> list[tuple[str, str, list[str], bool]]:
    """(namespace, function, keyword names, has **splat) for every call on a client namespace.

    Both `client.<ns>.<fn>(...)` and a call through an alias assigned from it (`reg = client.regulatory`,
    then `reg.<fn>(...)`) are recognised, because the tutorials use both.
    """
    tree = ast.parse(code)
    namespaces = set(NAMESPACE.values())
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "client"
            and node.value.attr in namespaces
        ):
            aliases[node.targets[0].id] = node.value.attr
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = node.func.value
        namespace = None
        if (
            isinstance(owner, ast.Attribute)
            and isinstance(owner.value, ast.Name)
            and owner.value.id == "client"
        ):
            namespace = owner.attr
        elif isinstance(owner, ast.Name) and owner.id in aliases:
            namespace = aliases[owner.id]
        if namespace is None:
            continue
        kwargs = [k.arg for k in node.keywords if k.arg]
        splat = any(k.arg is None for k in node.keywords)
        found.append((namespace, node.func.attr, kwargs, splat))
    return found


def test_there_are_tutorial_sources():
    assert SOURCES, "docs/tutorials/src has no tutorials"


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_front_matter_is_complete_and_the_call_budget_fits_the_free_tier(source: Path):
    meta = _meta(source.read_text(encoding="utf-8"))
    for key in ("title", "domain", "level", "minutes", "calls", "short", "summary"):
        assert meta.get(key), f"{source.name}: front matter lacks `{key}`"
    assert meta.get("kind", "domain") in {"domain", "plugin"}
    if meta.get("kind") == "plugin":
        assert meta.get("plugin", "").startswith("pyvar-"), f"{source.name}: no `plugin` named"
        assert source.name.startswith(
            "plugin-"
        ), "a plugin tutorial's file name starts with plugin-"
    assert meta["domain"] in NAMESPACE
    assert meta["level"] in {"beginner", "intermediate", "advanced"}
    free_daily = get_settings().rate_limit_free_daily
    assert (
        0 < int(meta["calls"]) <= free_daily
    ), f"{source.name}: {meta['calls']} calls do not fit the free tier's {free_daily} a day"


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_every_call_names_a_real_function_with_real_parameters(source: Path):
    text = source.read_text(encoding="utf-8")
    meta = _meta(text)
    domain = meta["domain"]
    # one page is one namespace of code: an alias such as `reg = client.regulatory` is defined in an
    # early block and used in later ones, so the blocks are parsed together. A plugin page makes its
    # client calls in hidden `check` blocks (the reader's calls are Claude's), so those count too.
    kinds = {"run", "check"} if meta.get("kind") == "plugin" else {"run"}
    page_code = "\n".join(
        code for lang, flags, code in _blocks(text) if lang == "python" and kinds & set(flags)
    )
    calls = _client_calls(page_code)
    for namespace, function, kwargs, splat in calls:
        spec = FUNCTIONS.get(function)
        assert spec, f"{source.name}: `{function}` is not in the function catalogue"
        assert NAMESPACE[spec["domain"]] == namespace, (
            f"{source.name}: `{function}` is called on client.{namespace}, "
            f"but it belongs to client.{NAMESPACE[spec['domain']]}"
        )
        names = {p["name"] for p in spec["params"]}
        assert set(kwargs) <= names, f"{function}: unknown parameters {set(kwargs) - names}"
        if not splat:
            required = {p["name"] for p in spec["params"] if p["required"]}
            assert required <= set(kwargs), f"{function}: missing {required - set(kwargs)}"
    assert calls, f"{source.name} makes no client calls"
    assert domain in NAMESPACE


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_each_surfaces_block_names_a_real_function_and_variables_the_page_defines(source: Path):
    text = source.read_text(encoding="utf-8")
    plugin = _meta(text).get("kind") == "plugin"
    kinds = {"run", "check"} if plugin else {"run"}
    code = "\n".join(
        c for lang, flags, c in _blocks(text) if lang == "python" and kinds & set(flags)
    )
    # a domain page shows one call on every surface; a plugin page shows the call Claude makes
    wanted = "claude" if plugin else "surfaces"
    specs = [json.loads(c) for lang, _, c in _blocks(text) if lang == wanted]
    assert specs, f"{source.name} has no {wanted} block"
    for spec in specs:
        if (
            "tool" in spec
        ):  # a pyvar-mcp tool that is not a risk function, e.g. list_pyvar_functions
            assert spec["tool"] == "list_pyvar_functions" and spec["store"].isidentifier()
            continue
        function = FUNCTIONS.get(spec["function"])
        assert function, f"{wanted} names an unknown function `{spec['function']}`"
        assert spec["domain"] == function["domain"], f"{wanted} domain does not match the catalogue"
        for key in ("params", "result"):
            name = spec[key]
            assert re.search(
                rf"^{re.escape(name)}\s*=", code, re.MULTILINE
            ), f"{source.name}: {wanted} `{key}` is `{name}`, which no code block assigns"
        if not plugin:
            assert spec["prompt"].strip()
            assert len(spec["prompt"]) < 400


@pytest.mark.parametrize(
    "source",
    [p for p in SOURCES if p.name.startswith("plugin-")],
    ids=lambda p: p.stem,
)
def test_a_plugin_page_asks_for_pyvar_by_name_and_says_to_look_for_the_tool_call(source: Path):
    """What a real Claude Code run showed (docs/plan-tutorials.md): asked a question it can answer from the
    file, Claude answers itself and never calls pyvar. Every plugin page names pyvar in its request and
    tells the reader where to see that a tool was called."""
    text = BLOCK.sub("", source.read_text(encoding="utf-8"))
    prompts = [line[2:] for line in text.splitlines() if line.startswith("> ")]
    assert prompts, f"{source.name} shows no request to type"
    assert any("pyvar" in line.lower() for line in prompts[:1]), "the first request must name pyvar"
    assert "tool call" in text.lower(), "the page must say to look for the tool call"
    assert "/plugin install" in source.read_text(encoding="utf-8")


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_template_expressions_parse_and_every_run_block_is_valid_python(source: Path):
    text = source.read_text(encoding="utf-8")
    body = BLOCK.sub("", text)
    for match in TEMPLATE.finditer(body):
        ast.parse(match.group(1), mode="eval")
    for lang, flags, code in _blocks(text):
        if lang == "python" and ({"run", "check"} & set(flags)):
            ast.parse(code)


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_no_api_key_is_typed_into_a_tutorial(source: Path):
    text = source.read_text(encoding="utf-8")
    assert not re.search(r"pyvar_[A-Za-z0-9]{20,}", text), "a key-shaped string is in the source"
    assert "PYVAR_API_KEY=pyvar_..." in text or "PYVAR_API_KEY" in text


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_relative_links_resolve(source: Path):
    text = BLOCK.sub("", source.read_text(encoding="utf-8"))
    for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        assert (SRC_DIR.parent / target).resolve().exists(), f"{source.name}: broken link {target}"


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_a_generated_page_exists_for_every_source_and_says_it_is_generated(source: Path):
    page = OUT_DIR / source.name
    assert page.exists(), f"{page.name} is missing: run python scripts/generate_tutorials.py"
    first = page.read_text(encoding="utf-8").splitlines()[0]
    assert "Generated by scripts/generate_tutorials.py" in first
    assert "{{" not in page.read_text(encoding="utf-8"), "an unfilled template expression is left"
    assert "[[CALLS]]" not in page.read_text(encoding="utf-8")


def test_the_index_lists_every_tutorial():
    index = (OUT_DIR / "README.md").read_text(encoding="utf-8")
    for source in SOURCES:
        assert f"]({source.name})" in index, f"{source.name} is not in docs/tutorials/README.md"


def _minimum_python(pyproject: Path) -> tuple[int, int]:
    found = re.search(r'requires-python\s*=\s*"[^"]*>=\s*(\d+)\.(\d+)', pyproject.read_text())
    assert found, f"{pyproject}: no requires-python"
    return int(found.group(1)), int(found.group(2))


@pytest.mark.parametrize("source", SOURCES, ids=lambda p: p.stem)
def test_the_python_version_a_tutorial_asks_for_is_what_the_packages_require(source: Path):
    """The tutorials install pyvar-client (and the notebook and MCP packages): asking for an older Python
    than they require sends a reader on 3.10 into a failed pip install. Found by reading the three
    pyproject.toml files, not typed: the tutorial must name the highest of their minimums."""
    wanted = max(
        _minimum_python(ROOT / path)
        for path in (
            "pyvar-client/pyproject.toml",
            "pyvar-jupyter/pyproject.toml",
            "plugins/mcp/pyproject.toml",
        )
    )
    text = source.read_text(encoding="utf-8")
    claims = re.findall(r"Python (\d+)\.(\d+) or later", text)
    reader_runs_python = any(
        lang == "python" and "run" in flags for lang, flags, _ in _blocks(text)
    )
    if not reader_runs_python and not claims:
        return  # a plugin page whose reader only types into Claude Code needs no Python
    assert claims, f"{source.name} does not say which Python it needs"
    assert all((int(a), int(b)) == wanted for a, b in claims), (claims, wanted)


IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


@pytest.mark.parametrize(
    "source",
    [p for p in SOURCES if p.name.startswith("plugin-")],
    ids=lambda p: p.stem,
)
def test_a_plugin_pages_screenshots_exist_are_described_and_stay_small(source: Path):
    """The screenshots are real Claude Code sessions (docs/plan-tutorials.md says how they were made); each
    needs alt text a reader who cannot see it can use, and a file that is not oversized."""
    text = BLOCK.sub("", source.read_text(encoding="utf-8"))
    images = IMAGE.findall(text)
    assert images, f"{source.name} has no screenshot"
    assert any(
        path.endswith("-1-answer.png") for _, path in images
    ), "no screenshot of the first reply"
    for alt, path in images:
        file = (SRC_DIR.parent / path).resolve()
        assert file.is_file(), f"{source.name}: {path} does not exist"
        assert path.startswith("img/") and path.startswith(f"img/{source.stem}-"), path
        assert len(alt) >= 60, f"{source.name}: the alt text of {path} is too short to describe it"
        assert (
            file.stat().st_size < 400_000
        ), f"{path} is {file.stat().st_size} bytes: scale it down"


@pytest.mark.parametrize(
    "source",
    [p for p in SOURCES if p.name.startswith("plugin-")],
    ids=lambda p: p.stem,
)
def test_a_plugin_page_reads_the_keyless_limits_from_the_lane_and_does_not_repeat_them(
    source: Path,
):
    """The no-sign-up lane's numbers change by decision (they were doubled on 2026-12-16); a page that typed them
    would go stale, so it uses {{ TRIAL_DAILY }} and {{ TRIAL_TOTAL }}, which the generator reads from config.
    """
    text = BLOCK.sub("", source.read_text(encoding="utf-8"))
    assert not re.search(r"\b\d+ (calls )?a day, \d+ in all", text), source.name
