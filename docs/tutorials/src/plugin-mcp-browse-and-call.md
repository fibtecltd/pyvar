---
title: Browse the pyvar catalogue from Claude Code: the pyvar-mcp plugin, with and without a key
domain: liquidity
kind: plugin
plugin: pyvar-mcp
level: beginner
minutes: 10
calls: 1
short: Browse the catalogue from Claude Code
summary: Install pyvar-mcp on its own, ask Claude Code which pyvar functions cover a topic and which work with no key, call one, and learn what a key adds.
---

# Browse the pyvar catalogue from Claude Code: the pyvar-mcp plugin, with and without a key

The domain plugins on the other pages tell Claude which function fits a question. Underneath all of them is one plugin that does the calling: **pyvar-mcp**, a small server that gives Claude every pyvar function as a tool. This page is about that plugin on its own: how to find a function you do not know the name of, how to call it, and what you can do before you have a key and after.

**You will** install pyvar-mcp, ask Claude Code which functions cover a topic and which of them work with no sign-up, call one, and see what setting a key changes.

**You need** [Claude Code](https://code.claude.com/docs/en/overview) and [uv](https://docs.astral.sh/uv/) on your PATH: the plugin starts its server with `uvx`, which downloads it from PyPI on first use. If tool calls fail with a "command not found" style error, a missing uv is almost certainly why.

## 1. Install pyvar-mcp

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
```

Adding the marketplace and installing the plugin look like this:

![Claude Code after '/plugin marketplace add fibtecltd/pyvar': the confirmation 'Added marketplace: pyvar-marketplace', followed by Claude Code reloading its plugins.](img/plugin-mcp-browse-and-call-install-1-marketplace-add.png)

![Claude Code after '/plugin install pyvar-mcp@pyvar-marketplace': 'Installed pyvar-mcp. Plugin is now active.'](img/plugin-mcp-browse-and-call-install-2-installed.png)

`/plugin` then lists it under Installed, with its version, 0.3.1 here:

![The plugin manager's page for pyvar-mcp: status on, marketplace pyvar-marketplace, scope user, version 0.3.1, author Fibtec Limited, one MCP server, pyvar.](img/plugin-mcp-browse-and-call-install-3-version.png)

The pyvar API key is optional, and in this version of Claude Code (2.1.351) the install does not stop to ask for it: it is a plugin option, under Installed, pyvar-mcp, Configure options. Leave it empty to try the plugin now (other versions may ask at install time; the answer is the same).

![The plugin manager's 'Configure pyvar-mcp' page with an empty 'pyvar API key' field and the note: Optional. Leave empty to try 30 functions with no sign-up (a few calls a day). For every function and higher limits, sign in at pyvar.com, create a key on the dashboard.](img/plugin-mcp-browse-and-call-install-4-key-optional.png)

If the tools do not show up, run `/reload-plugins`, and check that `/mcp` lists `pyvar` as connected:

![The /mcp screen: one plugin MCP server, plugin:pyvar-mcp:pyvar, connected, with 387 tools.](img/plugin-mcp-browse-and-call-install-5-mcp-connected.png)

The plugin gives Claude two generic tools and one tool per function. The generic ones are the first choice: `list_pyvar_functions` browses the catalogue, and `call_pyvar_function(domain, function_name, params)` calls any function by name. The 385 named tools, one for each function, carry a precise schema for each parameter, and Claude uses them when it already knows exactly which function it wants.

## 2. Ask what exists

You do not need to know a function's name. Type this to Claude Code:

> Use pyvar to list its liquidity functions, and tell me which of them I can try without an API key.

![Claude Code's reply to the request to list the liquidity functions: it says 39 functions (the listing has 40), three of which run without an API key (liquidity_buffer_sizing, survival_horizon_calculator and wholesale_funding_concentration), in a table.](img/plugin-mcp-browse-and-call-1-answer.png)

*The screenshots on this page are one real Claude Code session in a terminal (the terminal app, version 2.1.351), on a fresh install of pyvar-mcp 0.3.1 from the marketplace, with no key set. Every call was answered by pyvar.com. Your reply will differ in wording, and the numbers should not.*

Read Claude's count with care: it says 39 liquidity functions, but the listing it read has 40, as the call below shows. The three keyless functions it names are the right ones. The listing has the numbers; the summary around them is Claude's.

Claude's first move is the listing. Here is that call, run for real by the pyvar-mcp server on a fresh install with no key set, which is how it answers for a new user:

```claude
{"tool": "list_pyvar_functions", "arguments": {"domain": "liquidity"}, "store": "listing", "head": 3}
```

```python check
from pyvar_client import Client

keyless = [f["function_name"] for f in listing["functions"] if f["available_without_key"]]
assert len(listing["functions"]) == 40 and sorted(keyless) == [
    "liquidity_buffer_sizing",
    "survival_horizon_calculator",
    "wholesale_funding_concentration",
]

catalogue = mcp_keyless_call("list_pyvar_functions", {})["functions"]
assert len(catalogue) == 385 and sum(f["available_without_key"] for f in catalogue) == 30
assert len({f["domain"] for f in catalogue}) == 8
```

Each entry names the domain and the function, summarises it, lists the parameters it requires, and says whether it is `available_without_key`. The liquidity domain has {{ len(listing["functions"]) }} functions, and {{ len(keyless) }} of them are open to a keyless install: `{{ keyless[0] }}`, `{{ keyless[1] }}` and `{{ keyless[2] }}`. Across all {{ len({f["domain"] for f in catalogue}) }} domains the count is {{ len(catalogue) }} functions, {{ sum(f["available_without_key"] for f in catalogue) }} of them keyless. Ask Claude for another domain, or for a topic ("which functions deal with intraday liquidity?"), and it filters the same list.

## 3. Call one

Pick a keyless function and ask for it:

> Use pyvar to run wholesale_funding_concentration for five counterparties funding us 400, 250, 150, 100 and 100 million. How concentrated are we?

![Claude Code's reply to the wholesale funding concentration request: an HHI of 0.265, 3.8 effective counterparties and a largest counterparty at 40%.](img/plugin-mcp-browse-and-call-2-answer.png)

This is the first call that needs a ticket, so it is the one where the plugin first asks pyvar.com for an anonymous ticket (section 4); the call itself then runs on pyvar.com.

The detailed transcript (`ctrl+o`) shows the call and its result:

![The detailed transcript showing the wholesale_funding_concentration call with its five amounts and its result.](img/plugin-mcp-browse-and-call-2-tools.png)

```python check
client = Client()  # reads PYVAR_API_KEY

concentration_params = {"counterparty_amounts": [400, 250, 150, 100, 100]}
concentration = client.liquidity_risk.wholesale_funding_concentration(**concentration_params)
assert concentration["top1_share"] == 0.4 and abs(concentration["hhi"] - 0.265) < 1e-9
assert abs(concentration["effective_counterparties"] - 1 / concentration["hhi"]) < 1e-3
```

```claude
{"domain": "liquidity", "function": "wholesale_funding_concentration", "params": "concentration_params", "result": "concentration"}
```

The largest counterparty provides {{ concentration["top1_share"] | .0%}} of the funding. The Herfindahl-Hirschman index, the sum of the squared shares, is {{ concentration["hhi"] | .3f }}, which means the funding behaves as if it came from {{ concentration["effective_counterparties"] | .1f }} equal counterparties rather than five. The function's description is the reference: a higher index means more concentrated funding.

## 4. With no key, and with one

With no key set, the first call that needs one makes the plugin ask pyvar.com for an anonymous installation ticket. The plugin's README sets out exactly what that sends and stores: a solved proof-of-work puzzle and nothing else, with the ticket kept in the plugin's own data directory. The ticket lasts 72 hours and allows {{ TRIAL_DAILY }} calls a day, {{ TRIAL_TOTAL }} in all, on the 30 keyless functions. When the allowance is spent the answer says so and points to a free key. Nothing is requested when the server starts or when tools are listed, so the listing in step 2 costs nothing.

A free key lifts those limits and opens every function. Sign in at [pyvar.com](https://www.pyvar.com#get-api-key) with an emailed link or Google, create a key on the dashboard (it starts with `pyvar_`, is shown once, lasts a year and can be revoked there), and set it in the plugin's settings. Do not paste it into the chat. A key you set is always the one the plugin uses, and a free key allows {{ FREE_DAILY }} calls a day across all functions.

## What to check before you rely on it

- **The inputs are yours.** pyvar computes what the function computes from the figures you give it; the domain pages in this series show what each answer does and does not mean.
- **Look for the tool call.** If the transcript shows no call to a pyvar tool, the answer did not come from pyvar. Ask Claude to show you the arguments it sent, and name pyvar in your request.
- **Everything else in the reply is Claude's.** Commentary that the tool results do not contain comes from Claude's memory: check it before you act on it.
- **Keyless calls are limited.** {{ TRIAL_DAILY }} a day, {{ TRIAL_TOTAL }} in all, on 30 functions. If Claude reports that the allowance is spent, that is the reason; a key removes it.

The data in this tutorial is synthetic and the page is not investment or regulatory advice.

## Where next

- [Ask Claude Code for a VaR and what drives it](plugin-market-risk-var-and-drivers.md) adds the market-risk plugin on top of this one.
- [The REST API guide](https://www.pyvar.com/guide-rest-api.html) and [the Python client guide](https://www.pyvar.com/guide-pyvar-client.html) cover the other ways in.
- The [plugins guide](https://www.pyvar.com/guide-claude-plugins.html) explains how the 14 plugins fit together.
