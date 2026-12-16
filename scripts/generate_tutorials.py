#!/usr/bin/env python3
"""scripts/generate_tutorials.py — build docs/tutorials/*.md from docs/tutorials/src/*.md.

Reasoning:
- A tutorial is only worth reading if its code runs and its numbers are real. The sources in
  docs/tutorials/src/ are Markdown with three kinds of block, and this script turns them into the
  published files by RUNNING them, so nothing a reader sees was typed by hand:
    ```python run      executed verbatim in one namespace per tutorial (pyvar-client against a real local
                       instance of the pyvar API); its printed output is added under it as a text block.
    `[[CALLS]]`        replaced by the number of API calls the tutorial's code made. Front matter `calls` is
                       its budget; the build fails over it, and a budget above the free tier's daily limit
                       is refused, so a tutorial can always be run in full on a free key.
    ```python check    run but not shown: assertions that the prose after it is true of the numbers.
    ```surfaces        a JSON spec for one small call from the tutorial. The same request is sent through
                       curl's wire format (httpx), the pyvar-jupyter magic and the real pyvar-mcp server over
                       stdio, and every surface must return exactly what the client returned, or the build
                       fails. The block is replaced by the curl, notebook and Claude Code versions.
    ```claude          a JSON spec for the call Claude makes from a plugin page (domain, function, params var,
                       result var, optional show list). The same arguments are sent to the real pyvar-mcp
                       server twice, to the generic `call_pyvar_function` tool and to the function's own named
                       tool, and both must equal the client's result. The block is replaced by the arguments
                       Claude sends (long lists shortened) and the result it reads back.
    plain text         prose. `{{ expr | format_spec }}` is evaluated in the tutorial's namespace, so a
                       number in a sentence is the number the API returned (`{{ var["var_abs"] | ,.0f }}`).
- Inputs are synthetic, generated in the tutorial's own code from a fixed seed (numpy), and nothing calls AWS
  or a real market-data source. Output is identical from run to run on the same numpy version.
- The sources and the generated files both live in the repository, under docs/, so a tutorial change never
  starts a pipeline run (CLAUDE.md, section 8.1).

Usage (from the repo root, with the app dependencies, numpy, pyvar-client, pyvar-jupyter and pyvar-mcp installed):
    python scripts/generate_tutorials.py                         # rebuild every tutorial
    python scripts/generate_tutorials.py market-risk-daily-var   # one tutorial (a substring of the file name)
    python scripts/generate_tutorials.py --base-url http://127.0.0.1:8000   # reuse a running local API
    python scripts/generate_tutorials.py --check                 # build in memory, fail if a file differs
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")

SRC_DIR = ROOT / "docs" / "tutorials" / "src"
OUT_DIR = ROOT / "docs" / "tutorials"
FUNCTIONS = {f["name"]: f for f in json.loads((ROOT / "portal" / "functions.json").read_text())}
PUBLIC_HOST = "https://www.pyvar.com"
# the catalogue's domain key -> the attribute of pyvar_client.Client (and the notebook magic's domain)
CLIENT_NAMESPACE = {
    "market-risk": "market_risk",
    "credit-risk": "credit_risk",
    "liquidity": "liquidity_risk",
    "operational": "operational_risk",
    "portfolio": "portfolio",
    "alm": "alm",
    "derivatives": "derivatives",
    "regulatory": "regulatory",
}

_BLOCK = re.compile(r"^```([A-Za-z0-9_+-]*)([^\n]*)\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
_TEMPLATE = re.compile(r"\{\{\s*(.+?)\s*(?:\|\s*([^|}]*?))?\s*\}\}")
_FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


# ── Small helpers ────────────────────────────────────────────────────────────


def pretty(obj: Any) -> str:
    """json.dumps(indent=2) with arrays of scalars collapsed onto one line."""
    text = json.dumps(obj, indent=2)
    return re.sub(
        r"\[\s+([^\[\]{}]*?)\s+\]",
        lambda m: "[" + re.sub(r"\s*\n\s*", " ", m.group(1)) + "]",
        text,
    )


def normalise(obj: Any) -> Any:
    """What a JSON round trip makes of an object, so two surfaces can be compared exactly."""
    return json.loads(json.dumps(obj))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextlib.contextmanager
def local_api() -> Iterator[str]:
    """A real uvicorn instance of the pyvar API on a free port; yields its base URL."""
    import httpx

    port = free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise RuntimeError("the local pyvar API did not start")
        yield base
    finally:
        server.terminate()
        server.wait(timeout=15)


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONT.match(text)
    if not match:
        raise ValueError("a tutorial source must start with a --- front matter block")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, text[match.end() :]


def fill(text: str, ns: dict[str, Any]) -> str:
    """Replace `{{ expr | spec }}` with the value of expr in the tutorial's namespace."""

    def one(match: re.Match[str]) -> str:
        value = eval(match.group(1), ns)  # nosec B307 -- our own tutorial sources, never user input
        spec = match.group(2)
        return format(value, spec.strip()) if spec else str(value)

    return _TEMPLATE.sub(one, text)


# ── The four surfaces for one call ───────────────────────────────────────────


class Surfaces:
    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url
        self.token = token

    def rest(self, function: str, params: dict[str, Any]) -> dict[str, Any]:
        import httpx

        path = FUNCTIONS[function]["path"]
        resp = httpx.post(
            self.base_url + path,
            json=params,
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=60,
        )
        resp.raise_for_status()
        return dict(resp.json())

    def jupyter(self, domain: str, function: str, params: dict[str, Any]) -> tuple[str, Any]:
        """The cell magic: `%%pyvar domain.function` with the request body as JSON in the cell."""
        from pyvar_jupyter._magics import PyvarMagics

        line = f"{CLIENT_NAMESPACE[domain]}.{function}"
        env = {"PYVAR_API_KEY": self.token, "PYVAR_API_BASE_URL": self.base_url}
        with patch.dict(os.environ, env):
            out = PyvarMagics(shell=None).pyvar(line, cell=json.dumps(params))
        return line, out.data

    def mcp(self, function: str, params: dict[str, Any]) -> Any:
        """The function's own named tool on the pyvar-mcp server."""
        return self._mcp_call(function, params)

    def mcp_generic(self, domain: str, function: str, params: dict[str, Any]) -> Any:
        """The generic `call_pyvar_function` tool, the one the plugins' skills tell Claude to use first."""
        args = {"domain": domain, "function_name": function, "params": params}
        return self._mcp_call("call_pyvar_function", args)

    def mcp_input_schema(self, tool: str) -> dict[str, Any]:
        """The JSON schema the pyvar-mcp server publishes for one tool's arguments."""
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def go() -> dict[str, Any]:
            env = {**os.environ, "PYVAR_API_KEY": self.token, "PYVAR_API_BASE_URL": self.base_url}
            command = str(Path(sys.executable).parent / "pyvar-mcp")
            async with (
                stdio_client(StdioServerParameters(command=command, env=env)) as (r, w),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                tools = {t.name: t for t in (await session.list_tools()).tools}
                return dict(tools[tool].input_schema)

        return asyncio.run(go())

    def mcp_keyless(self, tool: str, arguments: dict[str, Any]) -> Any:
        """A tool that needs no network, on a server started with no API key (a fresh plugin install)."""
        return self._mcp_call(tool, arguments, keyless=True)

    def _mcp_call(self, tool: str, arguments: dict[str, Any], keyless: bool = False) -> Any:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def go() -> Any:
            env = {
                **os.environ,
                "PYVAR_API_KEY": self.token,
                "PYVAR_API_BASE_URL": self.base_url,
            }
            if (
                keyless
            ):  # nothing is sent anywhere: these tools answer from the server's own catalogue
                env.pop("PYVAR_API_KEY")
                env["PYVAR_API_BASE_URL"] = "http://127.0.0.1:9"
                env.pop("CI", None)
            command = str(Path(sys.executable).parent / "pyvar-mcp")
            async with (
                stdio_client(StdioServerParameters(command=command, env=env)) as (r, w),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                result = await session.call_tool(tool, arguments)
                return json.loads(result.content[0].text)

        return asyncio.run(go())


def render_surfaces(spec: dict[str, Any], ns: dict[str, Any], surf: Surfaces) -> str:
    """Run one call through REST, the notebook magic and the MCP server; each must match the client."""
    function, domain = spec["function"], spec["domain"]
    params, expected = ns[spec["params"]], ns[spec["result"]]
    show = spec.get("show")

    def shown(body: Any) -> str:
        return pretty({k: body[k] for k in show} if show else body)

    line, notebook_result = surf.jupyter(domain, function, params)
    checks = {
        "curl": surf.rest(function, params),
        "notebook": notebook_result,
        "MCP": surf.mcp(function, params),
    }
    for name, body in checks.items():
        if normalise(body) != normalise(expected):
            raise RuntimeError(f"{function}: the {name} surface disagrees with the client")
    path = FUNCTIONS[function]["path"]
    body_json = pretty(params)
    curl = (
        f"curl -s -X POST {PUBLIC_HOST}{path} \\\n"
        '  -H "Authorization: Bearer $PYVAR_API_KEY" \\\n'
        '  -H "Content-Type: application/json" \\\n'
        f"  -d @- <<'JSON'\n{body_json}\nJSON"
    )
    notebook = f"%%pyvar {line}\n{body_json}"
    prompt = spec["prompt"]
    names = ", ".join(f"`{k}`" for k in params)
    trim_note = (
        f"The result is the same object; this page shows only {', '.join(f'`{k}`' for k in show)}."
        if show
        else "The result is the same object."
    )
    return "\n".join(
        [
            "#### Over REST (curl)",
            "",
            f"```bash\n{curl}\n```",
            "",
            f"```json\n{shown(expected)}\n```",
            "",
            "#### In a Jupyter notebook (pyvar-jupyter)",
            "",
            "Set `PYVAR_API_KEY` before you start the kernel, then load the extension in one cell and "
            "call the function in the next:",
            "",
            "```text\n%load_ext pyvar_jupyter\n```",
            "",
            f"```text\n{notebook}\n```",
            "",
            f"{trim_note}",
            "",
            "#### In Claude Code (the pyvar-mcp server or the plugin)",
            "",
            f"> {prompt}",
            "",
            f"Claude calls the `{function}` tool with the same arguments ({names}) and reads back "
            "the same result:",
            "",
            f"```json\n{shown(expected)}\n```",
            "",
            "All four surfaces were run for this page and returned identical numbers; "
            "the build fails if any one differs.",
            "",
        ]
    )


def abbreviate(value: Any, keep: int = 3, long_after: int = 6) -> str:
    """JSON-like text of a call's arguments with long lists shortened: `[a, b, c, ... 250 values]`."""
    if isinstance(value, list):
        if len(value) > long_after and all(not isinstance(v, (list, dict)) for v in value):
            head = ", ".join(json.dumps(v) for v in value[:keep])
            return f"[{head}, ... {len(value)} values]"
        return "[" + ", ".join(abbreviate(v, keep, long_after) for v in value) + "]"
    if isinstance(value, dict):
        inner = ", ".join(
            f"{json.dumps(k)}: {abbreviate(v, keep, long_after)}" for k, v in value.items()
        )
        return "{" + inner + "}"
    return json.dumps(value)


def render_tool(spec: dict[str, Any], ns: dict[str, Any], surf: Surfaces) -> str:
    """A pyvar-mcp tool that is not a risk function (`list_pyvar_functions`), run for real with no key.

    The result is stored in the page's namespace under `store`; the page shows the first `head` entries
    of its `functions` list."""
    tool, arguments, head = spec["tool"], spec.get("arguments", {}), int(spec.get("head", 3))
    result = surf.mcp_keyless(tool, arguments)
    ns[spec["store"]] = result
    entries = result["functions"]
    shown = {"functions": entries[:head]}
    more = len(entries) - head
    return "\n".join(
        [
            f"Claude calls `{tool}` with:",
            "",
            f"```text\n{abbreviate(arguments)}\n```",
            "",
            f"and reads back {len(entries)} entries, the first {head} of which are:",
            "",
            f"```json\n{pretty(shown)}\n```",
            "",
            f"followed by {more} more." if more > 0 else "",
            "",
        ]
    )


def render_claude(spec: dict[str, Any], ns: dict[str, Any], surf: Surfaces) -> str:
    """The call Claude makes from a plugin page, run for real through both MCP tools."""
    if "tool" in spec:
        return render_tool(spec, ns, surf)
    function, domain = spec["function"], spec["domain"]
    params, expected = ns[spec["params"]], ns[spec["result"]]
    show = spec.get("show")
    for name, body in {
        "generic call_pyvar_function tool": surf.mcp_generic(domain, function, params),
        f"named {function} tool": surf.mcp(function, params),
    }.items():
        if normalise(body) != normalise(expected):
            raise RuntimeError(f"{function}: the {name} disagrees with the client")
    shown = {k: expected[k] for k in show} if show else expected
    arguments = (
        f'{{"domain": {json.dumps(domain)}, "function_name": {json.dumps(function)}, '
        f'"params": {abbreviate(params)}}}'
    )
    shortened = "... " in arguments
    lead = (
        "Claude sends these arguments to pyvar, here to the generic `call_pyvar_function` tool "
        "(the function's own tool takes the `params` alone)"
    )
    lead += "; the long lists are shortened here, Claude sends every value:" if shortened else ":"
    return "\n".join(
        [
            lead,
            "",
            f"```text\n{arguments}\n```",
            "",
            "and reads back:",
            "",
            f"```json\n{pretty(shown)}\n```",
            "",
        ]
    )


# ── Building one tutorial ────────────────────────────────────────────────────


def build(source: Path, base_url: str, token: str) -> tuple[str, dict[str, str]]:
    import numpy as np

    import pyvar_client

    meta, body = split_front_matter(source.read_text(encoding="utf-8"))
    from api.tiers import policy_for
    from config import get_settings

    free_daily = get_settings().rate_limit_free_daily
    # what the no-sign-up lane allows a plugin install: read here so that no page repeats the numbers
    trial_daily = policy_for("trial").daily_requests
    trial_total = get_settings().trial_ticket_total_calls
    budget = int(meta.get("calls", "0"))
    if not 0 < budget <= free_daily:
        raise ValueError(
            f"{source.name}: front matter `calls` must be 1..{free_daily} (the free tier's daily limit)"
        )
    calls = [0]
    ns: dict[str, Any] = {
        "__name__": "__tutorial__",
        "NUMPY": np.__version__,
        "FREE_DAILY": free_daily,
        "TRIAL_DAILY": trial_daily,
        "TRIAL_TOTAL": trial_total,
    }
    surf = Surfaces(base_url, token)
    # a plugin page may state what a tool's schema says, or what a fresh keyless install answers
    ns["mcp_input_schema"] = surf.mcp_input_schema
    ns["mcp_keyless_call"] = surf.mcp_keyless
    out: list[str] = []
    pos = 0

    def with_local_api(original: Any) -> Any:
        def init(self: Any, *args: Any, **kwargs: Any) -> None:
            kwargs.setdefault("base_url", base_url)
            original(self, *args, **kwargs)

        return init

    original_request = pyvar_client.Client._request

    counting = [True]

    def counting_request(self: Any, *args: Any, **kwargs: Any) -> Any:
        if counting[0]:
            calls[0] += 1
        return original_request(self, *args, **kwargs)

    with (
        # a page may write a file (a plugin page makes the CSV Claude is asked about): in a scratch directory
        tempfile.TemporaryDirectory() as workdir,
        contextlib.chdir(workdir),
        patch.dict(os.environ, {"PYVAR_API_KEY": token}),
        patch.object(pyvar_client.Client, "__init__", with_local_api(pyvar_client.Client.__init__)),
        patch.object(pyvar_client.Client, "_request", counting_request),
    ):
        for block in _BLOCK.finditer(body):
            out.append(fill(body[pos : block.start()], ns))
            pos = block.end()
            lang, flags, code = block.group(1), block.group(2).split(), block.group(3)
            if lang == "python" and "run" in flags:
                out.append(f"```python\n{code}```\n\n")
                captured = io.StringIO()
                with contextlib.redirect_stdout(captured):
                    exec(
                        compile(code, source.name, "exec"), ns
                    )  # nosec B102 -- runs this repo's own tutorial sources, never user input
                printed = captured.getvalue().rstrip("\n")
                if printed:
                    out.append(f"```text\n{printed}\n```")
            elif lang == "python" and "check" in flags:
                # a hidden assertion about the prose that follows; it is run but never shown
                exec(
                    compile(code, source.name, "exec"), ns
                )  # nosec B102 -- runs this repo's own tutorial sources, never user input
            elif lang == "surfaces":
                counting[0] = False  # the surfaces re-run a call the tutorial already counted
                try:
                    out.append(render_surfaces(json.loads(code), ns, surf).rstrip("\n"))
                finally:
                    counting[0] = True
            elif lang == "claude":
                counting[0] = (
                    False  # the same call is made through the MCP tools, not counted twice
                )
                try:
                    out.append(render_claude(json.loads(code), ns, surf).rstrip("\n"))
                finally:
                    counting[0] = True
            else:
                out.append(block.group(0))
        out.append(fill(body[pos:], ns))
    print(f"  {source.name}: {calls[0]} API calls (budget {budget})")
    if calls[0] > budget:
        raise RuntimeError(f"{source.name}: {calls[0]} API calls, over its budget of {budget}")
    header = (
        f"<!-- Generated by scripts/generate_tutorials.py from docs/tutorials/src/{source.name}. "
        "Do not edit this file: change the source and rebuild. -->\n\n"
    )
    text = collapse_blank_lines("".join(out)).strip("\n").replace("[[CALLS]]", str(calls[0]))
    return header + text + "\n", meta


def collapse_blank_lines(text: str) -> str:
    """Three or more newlines become two, outside fenced blocks (a hidden check block leaves a gap)."""
    parts: list[str] = []
    pos = 0
    for block in _BLOCK.finditer(text):
        parts.append(re.sub(r"\n{3,}", "\n\n", text[pos : block.start()]))
        parts.append(block.group(0))
        pos = block.end()
    parts.append(re.sub(r"\n{3,}", "\n\n", text[pos:]))
    return "".join(parts)


def index_page(entries: list[tuple[Path, dict[str, str]]]) -> str:
    lines = [
        "<!-- Generated by scripts/generate_tutorials.py. Do not edit. -->",
        "",
        "# pyvar tutorials",
        "",
        "Task-based walk-throughs: each one takes a job a risk team actually does, chains the pyvar "
        "functions it needs, and shows the same call over REST, in a notebook and from Claude Code. "
        "Every output on these pages was produced by running the code on the page "
        "(`python scripts/generate_tutorials.py`), on synthetic data.",
        "",
        "| Tutorial | Domain | Level | Time |",
        "|---|---|---|---|",
    ]
    plugin_rows = []
    for path, meta in entries:
        row = (
            f"| [{meta['title']}]({path.name}) | {meta['domain']} | {meta['level']} "
            f"| {meta['minutes']} min |"
        )
        (plugin_rows if meta.get("kind") == "plugin" else lines).append(row)
    if plugin_rows:
        lines += [
            "",
            "## From Claude Code",
            "",
            "The same jobs, asked for in plain English with the pyvar plugins installed: each page "
            "shows the request, the tool call Claude makes and the result it reads back, run for real "
            "through the pyvar-mcp server.",
            "",
            "| Tutorial | Domain | Level | Time |",
            "|---|---|---|---|",
            *plugin_rows,
        ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "only", nargs="?", default="", help="build only sources whose name contains this"
    )
    parser.add_argument(
        "--base-url", default="", help="reuse a running local API instead of starting one"
    )
    parser.add_argument(
        "--check", action="store_true", help="fail if a generated file would change"
    )
    args = parser.parse_args()

    from api.middleware.auth import create_access_token

    token = create_access_token("tutorial-reader", "enterprise")
    sources = sorted(p for p in SRC_DIR.glob("*.md") if args.only in p.name)
    if not sources:
        print("no tutorial sources match", file=sys.stderr)
        return 2
    results: list[tuple[Path, str, dict[str, str]]] = []
    with contextlib.ExitStack() as stack:
        base_url = args.base_url or stack.enter_context(local_api())
        for source in sources:
            text, meta = build(source, base_url, token)
            results.append((OUT_DIR / source.name, text, meta))
            print(f"built {source.name}")
    files = {path: text for path, text, _ in results}
    if not args.only:
        files[OUT_DIR / "README.md"] = index_page([(p, m) for p, _, m in results])
    stale = [p for p, text in files.items() if not p.exists() or p.read_text() != text]
    if args.check:
        for path in stale:
            print(f"out of date: {path.relative_to(ROOT)}", file=sys.stderr)
        return 1 if stale else 0
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    print(f"wrote {len(files)} files to {OUT_DIR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
