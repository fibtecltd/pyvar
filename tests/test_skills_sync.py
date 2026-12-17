"""The published Claude skills must stay true to the API they describe.

Reasoning:
- The eight domain skills are rendered by scripts/sync_skills.py from the function
  catalog (portal/functions.json) and the live OpenAPI schema. If a function is
  added, renamed or re-parameterised, the skill is stale and Claude would call an
  endpoint that no longer exists (26 of market-risk's 68 names had already drifted
  that way). These tests fail until `python3 scripts/sync_skills.py` is re-run.
- plugins/* is a generated copy of .claude/skills/*; the plugins CI job checks the
  same thing, but a plain pytest run should catch it too.
- Every worked example in a skill is executed in tests/test_skill_examples.py.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

sync_skills = importlib.import_module("sync_skills")
generate_plugins = importlib.import_module("generate_plugins")

DOMAIN_SKILLS = sync_skills.DOMAIN_SKILLS
ARCH_SKILLS = (
    "arch-api-gateway",
    "arch-compute",
    "arch-data-ingestion",
    "arch-observability",
    "arch-storage",
)
PLUGIN_PATH = {s: s for s in DOMAIN_SKILLS} | {s: "arch/" + s[len("arch-") :] for s in ARCH_SKILLS}
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
MAX_DESCRIPTION_CHARS = 1024  # the Agent Skills limit on the frontmatter description


def _frontmatter(skill: str) -> dict[str, str]:
    text = (REPO / ".claude" / "skills" / skill / "SKILL.md").read_text()
    block = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert block, f"{skill}: missing frontmatter"
    name = re.search(r"^name:\s*(\S+)", block.group(1), re.MULTILINE)
    version = re.search(r'^version:\s*"?([^"\n]+)"?', block.group(1), re.MULTILINE)
    desc = re.search(r"^description: >\n((?:  .*\n?)+)", block.group(1) + "\n", re.MULTILINE)
    assert name and version and desc, f"{skill}: frontmatter missing name/version/description"
    return {
        "name": name.group(1),
        "version": version.group(1),
        "description": " ".join(desc.group(1).split()),
    }


@pytest.fixture(scope="module")
def rendered() -> dict[str, str]:
    """What sync_skills.py would write right now, keyed by repo-relative path."""
    return {str(p.relative_to(REPO)): content for p, content in sync_skills._targets()}


def test_domain_skills_are_in_sync_with_the_catalog(rendered: dict[str, str]) -> None:
    stale = [path for path, content in rendered.items() if (REPO / path).read_text() != content]
    assert (
        not stale
    ), "stale skill files, run `python3 scripts/sync_skills.py` and commit: " + ", ".join(stale)


def test_every_catalogued_function_is_in_exactly_one_skill() -> None:
    catalog = json.loads((REPO / "portal" / "functions.json").read_text())
    expected: dict[str, int] = {}
    for entry in catalog:
        expected[entry["domain"]] = expected.get(entry["domain"], 0) + 1
    assert sum(expected.values()) == 385
    seen: set[tuple[str, str]] = set()
    for skill in DOMAIN_SKILLS:
        spec = json.loads((REPO / "scripts" / "skill_specs" / f"{skill}.json").read_text())
        names = [fn for g in spec["groups"] for fn in g["functions"]]
        assert len(names) == len(set(names)), f"{skill}: duplicate function"
        assert len(names) == expected[spec["domain"]], f"{skill}: function count != catalog"
        seen |= {(spec["domain"], n) for n in names}
    assert seen == {(e["domain"], e["name"]) for e in catalog}


@pytest.mark.parametrize("skill", DOMAIN_SKILLS + ARCH_SKILLS)
def test_frontmatter_is_valid_and_matches_the_plugin(skill: str) -> None:
    fm = _frontmatter(skill)
    assert fm["name"] == f"pyvar-{skill}"
    assert SEMVER.match(fm["version"])
    assert len(fm["description"]) <= MAX_DESCRIPTION_CHARS
    plugin = json.loads(
        (REPO / "plugins" / PLUGIN_PATH[skill] / ".claude-plugin" / "plugin.json").read_text()
    )
    assert plugin["name"] == fm["name"]
    assert plugin["version"] == fm["version"]


@pytest.mark.parametrize("skill", DOMAIN_SKILLS)
def test_domain_skill_tells_claude_how_to_run_a_function(skill: str) -> None:
    text = (REPO / ".claude" / "skills" / skill / "SKILL.md").read_text()
    assert "API key" in _frontmatter(skill)["description"]
    for needle in (
        "call_pyvar_function",
        "list_pyvar_functions",
        f"{sync_skills.SIGNUP_URL}",
        "pyvar-client",
        "429",
        "pyvar_",
    ):
        assert needle in text, f"{skill}: setup section lost {needle!r}"
    # The skill never reads the key from the user's machine: Anthropic's directory holds a plugin
    # that does (rule "Update adds credential forward"). It uses the pyvar tools only if the session
    # already has them, and otherwise the user runs the request themselves with their own key. It
    # names no server to install: see test_plugin_directory_policy.py.
    for forbidden in ("PYVAR_API_KEY", "os.environ", "$PYVAR", "in the environment"):
        assert (
            forbidden not in text
        ), f"{skill}: reads a credential from the machine ({forbidden!r})"
    # the old stub style gave no parameters and a Python namespace that does not exist
    assert "**params" not in text
    # keys used to be 60-minute session JWTs; the skill must not tell Claude that any more
    assert "60 minutes" not in text and "short-lived" not in text
    assert not re.search(
        r"\bpyvar\.(market_risk|credit_risk|liquidity|operational|portfolio)\.", text
    )
    assert "references/functions.md" in text


@pytest.mark.parametrize("skill", DOMAIN_SKILLS)
def test_domain_skill_says_what_runs_with_no_key(skill: str) -> None:
    """With no key the pyvar tools run only the no-sign-up trial's functions, within its allowance.

    The skills said every function needs a key, which stopped being true when the trial lane opened
    (docs/plan-trial-lane-throttle.md). The names and the numbers are read from the lane's own whitelist
    and limits at sync time, so this test fails when the lane changes and the skills are not re-synced.
    """
    sys.path.insert(0, str(REPO))
    from api.tiers import policy_for
    from api.trial_whitelist import WHITELIST
    from config import get_settings

    spec = json.loads((REPO / "scripts" / "skill_specs" / f"{skill}.json").read_text())
    text = " ".join((REPO / ".claude" / "skills" / skill / "SKILL.md").read_text().split())
    catalog = sync_skills._load_catalog()
    keyless = sorted(n for (d, n) in catalog if d == spec["domain"] and n in WHITELIST)
    assert keyless, f"{skill}: no keyless function, the sentence would be the 'none' one"
    for name in keyless:
        assert f"`{name}`" in text, f"{skill}: does not name {name}, which runs with no key"
    allowance = f"{policy_for('trial').daily_requests} calls a day, "
    assert allowance + f"{get_settings().trial_ticket_total_calls} in all" in text
    assert "`available_without_key`" in text and "free pyvar API key" in text
    assert "a few functions also run with no key" in _frontmatter(skill)["description"]


def test_every_keyless_function_is_named_by_exactly_one_domain_skill() -> None:
    sys.path.insert(0, str(REPO))
    from api.trial_whitelist import WHITELIST

    catalog = sync_skills._load_catalog()
    named: list[str] = []
    for skill in DOMAIN_SKILLS:
        spec = json.loads((REPO / "scripts" / "skill_specs" / f"{skill}.json").read_text())
        named += [n for (d, n) in catalog if d == spec["domain"] and n in WHITELIST]
    assert sorted(named) == sorted(WHITELIST) and len(WHITELIST) == 30


def test_the_mcp_readme_does_not_say_install_asks_for_a_key() -> None:
    """Claude Code 2.1.351 installed pyvar-mcp without asking (seen 2026-12-17); the key is a setting."""
    readme = (REPO / "plugins" / "mcp" / "README.md").read_text()
    assert "You'll be asked for a pyvar API key during install" not in readme
    flat = " ".join(readme.split())
    assert "installing does not stop to ask for it" in flat and "Configure options" in flat


@pytest.mark.parametrize("skill", ARCH_SKILLS)
def test_arch_skills_say_they_are_for_contributors(skill: str) -> None:
    text = (REPO / ".claude" / "skills" / skill / "SKILL.md").read_text()
    assert _frontmatter(skill)["description"].startswith("Architecture notes for contributors")
    assert "Who this is for" in text


def test_directory_skill_md_cuts_the_frontmatter_and_keeps_the_body() -> None:
    source = (
        "---\n"
        "name: pyvar-x\n"
        "description: >\n"
        "  First line of the description\n"
        "  and a second line.\n"
        'version: "1.2.3"\n'
        'author: "Someone"\n'
        "tags: [a, b]\n"
        "---\n"
        "\n# Body\n\nversion: 9 stays in the body\n"
    )
    assert generate_plugins.directory_skill_md(source) == (
        "---\n"
        "name: pyvar-x\n"
        "description: >\n"
        "  First line of the description\n"
        "  and a second line.\n"
        "---\n"
        "\n# Body\n\nversion: 9 stays in the body\n"
    )
    with pytest.raises(ValueError):
        generate_plugins.directory_skill_md("no frontmatter here\n")


@pytest.mark.parametrize("skill", DOMAIN_SKILLS + ARCH_SKILLS)
def test_plugin_copy_matches_the_skill_source(skill: str) -> None:
    src = REPO / ".claude" / "skills" / skill
    dst = REPO / "plugins" / PLUGIN_PATH[skill]
    # The plugin's copy has the same body; only the frontmatter is cut to the keys the directory
    # accepts (see scripts/generate_plugins.py). The source keeps version, author and tags.
    assert (dst / "SKILL.md").read_text() == generate_plugins.directory_skill_md(
        (src / "SKILL.md").read_text()
    )
    src_refs = (
        sorted(p.name for p in (src / "references").glob("*"))
        if (src / "references").is_dir()
        else []
    )
    dst_refs = (
        sorted(p.name for p in (dst / "references").glob("*"))
        if (dst / "references").is_dir()
        else []
    )
    assert src_refs == dst_refs
    for name in src_refs:
        assert (dst / "references" / name).read_text() == (src / "references" / name).read_text()
