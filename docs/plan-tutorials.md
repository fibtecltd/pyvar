# Plan: the pyvar tutorial series

**Goal.** Make it easy for a new user to get a first useful result, and then a real one: task-based tutorials for the eight domains over the four ways in (REST API, `pyvar-client`, `pyvar-jupyter`, Claude Code through `pyvar-mcp` and the plugins), published in the official documentation and in a Medium article.

**Decisions (owner, 2026-12-16).** Plugin tutorials cover the 9 user-facing plugins (the 8 domain plugins and `pyvar-mcp`); the marketplace lists 14, the 5 architecture plugins being for contributors. Publish in this repository and on Medium first, and put the tutorials on the portal in one batch, because portal pages ship in the image and each change costs a pipeline run and a Prod approval. Start with a pilot: market risk and credit risk, two tutorials each.

## What already exists, and the gap

The portal has a guide for REST, `pyvar-client`, `pyvar-jupyter` and the plugins, a page per domain, nine notebooks (about one per domain) and 28 plugin examples. They teach **one function at a time**. What is missing is the **workflow**: a job a risk team actually does, chaining three to six functions to something they can use, with the same call shown on every surface. That is what a tutorial is here.

## Format (fixed by the pilot)

- One page per use case, 15 to 20 minutes, a named result ("a daily VaR report", "the IFRS 9 provision"), then what to check before relying on it.
- Python with `pyvar-client` as the narrative; one small call per page is repeated over curl, as a `%%pyvar` notebook cell and as a Claude Code request, with the same numbers.
- **Every number is produced by running the page.** Sources are Markdown in `docs/tutorials/src/`; `python scripts/generate_tutorials.py` runs the code blocks against a local pyvar API, runs the surfaces through REST, the notebook magic and the real MCP server and fails if any differs, evaluates the numbers in the prose from the results, and fails if a hidden `check` assertion about the prose stops being true. A second build is byte-identical (`--check`).
- **A free key allows 20 calls a day** (`rate_limit_free_daily`), so a tutorial declares a call budget in its front matter, the build counts the calls and fails over budget, and a budget above 20 is refused. A reader can run a whole page and still have calls left.
- Data is synthetic and generated in the page (numpy, fixed seed); the page says which numpy produced the digits.
- `tests/test_tutorials_sources.py` (runs in CI) checks every function, namespace and parameter against `portal/functions.json`, the surfaces blocks, links, the free-tier budget and that no key is typed into a page.

## Catalogue

All sixteen are written, built and checked (the first four in the pilot, the other twelve in the second batch). Each chains the functions named.

| Domain | Tutorial | Chains |
|---|---|---|
| Market risk ✔ | Your daily VaR report | `historical_simulation_var`, `parametric_delta_normal_var`, `cornish_fisher_var`, `filtered_historical_simulation_var`, `historical_expected_shortfall`, `component_var` |
| Market risk ✔ | Stress testing a book | `historical_scenario_replay`, `hypothetical_multi_factor_scenario`, `reverse_stress_testing` |
| Credit risk ✔ | IFRS 9 expected credit loss | `ifrs_9_staging_criteria_assessment`, `ifrs_9_12_month_ecl_stage_1`, `ifrs_9_lifetime_ecl_stage_2_3`, `ifrs_9_scenario_weighted_ecl` |
| Credit risk ✔ | Standardised or IRB capital | `basel_standardised_approach_rwa`, `irb_foundation_approach_capital`, `irb_advanced_approach_capital`, `downturn_lgd_adjustment` |
| Liquidity ✔ | Monitor LCR and NSFR | `hqla_level_1_asset_classifier` and its siblings, `retail_deposit_runoff_rate`, `liquidity_coverage_ratio_lcr`, `available_stable_funding_asf_calc`, `required_stable_funding_rsf_calc`, `net_stable_funding_ratio_nsfr` |
| Liquidity ✔ | How long do we survive a run? | `cash_flow_ladder_30_day`, `combined_stress_scenario`, `survival_horizon_calculator`, `liquidity_buffer_sizing` |
| Operational risk ✔ | From loss data to OpVaR | `frequency_distribution_fitting`, `severity_distribution_fitting`, `loss_distribution_approach_lda`, `operational_var_opvar` |
| Operational risk ✔ | KRIs, breaches and SMA capital | `key_risk_indicator_kri_library`, `kri_threshold_breach_detection`, `kri_trend_analysis`, `basel_standardised_measurement_sma` |
| Portfolio analytics ✔ | Build a portfolio | `mean_variance_optimisation`, `maximum_sharpe_ratio_portfolio`, `risk_parity_portfolio`, `black_litterman_model` |
| Portfolio analytics ✔ | Judge the result | `sharpe_ratio`, `sortino_ratio`, `maximum_drawdown`, `return_attribution_brinson`, `tracking_error` |
| Regulatory ✔ | Capital ratios against the minimum | `basel_iii_cet1_ratio`, `basel_iii_leverage_ratio`, `combined_buffer_requirement`, `basel_iv_output_floor` |
| Regulatory ✔ | An ICAAP capital assessment | `icaap_capital_assessment`, `pillar_2a_capital`, `pillar_2b_stress_buffer`, `srep_capital_add_on` |
| Derivatives ✔ | Price an option and read its Greeks | `black_scholes_european_option`, `black_scholes_greeks`, `american_option_lsm`, `monte_carlo_option_pricer` |
| Derivatives ✔ | A curve, a bond and a swap | `bootstrap_yield_curve`, `bond_pricer_fixed_coupon`, `duration_macaulay`, `interest_rate_swap_irs_pricer` |
| ALM ✔ | IRRBB: the six shocks | `irrbb_six_standard_rate_shocks`, `economic_value_of_equity_eve`, `nii_sensitivity_rate_shock`, `alm_stress_test` |
| ALM ✔ | Deposits and transfer prices | `behavioural_modelling_nmds`, `core_deposit_duration`, `ftp_curve_construction`, `funds_transfer_pricing_ftp` |

**Plugin track (9 pages, after the domain tutorials).** One per user-facing plugin: install it, ask for a use case in plain English, and show the tool call Claude makes and the result it reads back. The calls and results are generated and verified like the rest: a `claude` block sends the page's arguments to the real pyvar-mcp server, once through `call_pyvar_function` and once through the function's own tool, and the build fails unless both equal the Python client's result. Claude's own wording varies from run to run, so a page shows the request and the verified call and result, and does not quote a reply as if it were fixed. The page files are `plugin-<domain>-<name>.md`, with `kind: plugin` and `plugin: <name>` in the front matter; they are listed under "From Claude Code" in `docs/tutorials/README.md` and are not on the portal until all nine exist.

**What real Claude Code runs showed (2026-12-16), and what the pages are built around.** Before writing the pilot, a nested Claude Code session was run with the plugin and a local pyvar-mcp (`claude -p --plugin-dir ...`, about $0.15 to $0.40 a run), in four sessions:

- *Asked a question it could answer from the data in front of it, without naming pyvar, Claude answered itself*: it counted the breaches of a 250-row file with a script and never called a pyvar tool, and quoted a capital multiplier from memory. With "use pyvar" it loaded the skill (or went straight to ToolSearch for the named tools) and called pyvar. Every page therefore names pyvar in its request and tells the reader to look for the tool call.
- *Long inputs are unreliable.* On a 250-row backtest file, the first call's two lists differed in length in both runs that called pyvar (in one they were 250 and 247 values; the API refused them, 422); one run recovered at the second try, the other never got a result from that function. Plugin pages use small inputs (scalars and lists of a few dozen values at most) and point to the Python client for long series.
- *Claude sent dictionaries where a function's own tool said `object`.* pyvar-mcp 0.3.0 declared array parameters (`weights`, `cov_matrix`, ...) as `{"type": "object"}`, because `portal/functions.json` types any `anyOf` parameter `object`. Claude's first two calls for the pilot's request sent labelled dictionaries, pyvar refused them (422, "Input should be a valid list") and the next calls, with lists, worked. Fixed in pyvar-mcp 0.3.1: `scripts/generate_param_shapes.py` writes the real shapes from the OpenAPI schema, `scripts/generate_mcp_tools.py` uses them and `tests/test_mcp_tool_schemas.py` pins them; the same request run again against the fixed schemas sent lists at the first attempt. `portal/functions.json` still says `object` for those parameters (the portal's function pages read it): a separate decision.
- *Which tool Claude calls varies*: the generic `call_pyvar_function` (after loading the skill) in two runs, the function's own tool without loading the skill in another. The pages show the generic call and verify both.
- *Claude read "free tier: 10 calls per day" from the skills* (`scripts/sync_skills.py` writes it into every `plugins/*/SKILL.md`), but the free tier is 20 (`rate_limit_free_daily`, since A6). Fixed in the plugin-track pull request: the sentence now reads the limit from config, and the eight domain plugins' patch versions are bumped.

**Choosing use cases.** Prefer the 30 functions the no-key trial lane allows (`api/trial_whitelist.py`), so a reader can run the page with no sign-up, and inputs Claude can type reliably. Market risk: `parametric_delta_normal_var` and `component_var` on a three-position book (pilot).

**Screenshots (added 2026-12-16).** Each plugin page carries real Claude Code screenshots, 29 in all in `docs/tutorials/img/` (`<page>-<n>-answer.png` for the reply to request n, `<page>-<n>-tools.png` for the transcript opened with ctrl+o, which shows the tool call, its arguments and its result). How they were made, so they can be redone: an interactive Claude Code session (the terminal app, not claude.ai/code and not the desktop app) with the plugins installed from a local directory (`--plugin-dir`), run in a pseudo-terminal; the raw terminal bytes were replayed into xterm.js in headless Chromium (light theme, JetBrains Mono, device scale factor 2) and cropped from the prompt line to the "done" line; a filter refused any image whose text held a home or temp path, a key-shaped string or a token. Each image was scaled to 75% and quantised to 64 colours (3.2 MB for the 29). What they show and what they do not:

- The tools answered from a local copy of the pyvar API running the same code as pyvar.com, not from pyvar.com. The pages say so ("a local copy of the pyvar API").
- The terminal app only. The install steps (`/plugin marketplace add`, `/plugin install`, `/mcp`) and the keyless listing against pyvar.com were not reproduced here: they need a real install, and are the owner's list (the v2 request file).
- Claude's wording is its own, and two replies are not right. The credit page's first reply says market value of equity (X4) contributes most to the score, but the function's weights make sales over assets the largest term; the operational page's second reply typed the capital as 331,305649, a slip Claude corrected in its next reply. Both stay in, with a note under the image saying what was wrong, because the pages teach reading the tool result, not Claude's commentary.
- `plugin-mcp-browse-and-call-a-1-tools` (the ctrl+o view of a 40-function listing) was too long to crop and is not used.

`tests/test_tutorials_sources.py` pins that each plugin page has at least one screenshot of the first reply, that every image file exists under `img/<page>-`, that its alt text is at least 60 characters and that no file is over 400 KB. The portal converter still refuses images: when the plugin pages join the portal, it needs image support and a copy of `img/` into `portal/`.

## Publishing

1. **Pilot** (PR #513, merged): the format, the generator, four tutorials.
2. **The other twelve domain tutorials** (this batch): liquidity, ALM, operational risk, portfolio analytics, regulatory and derivatives, two each. Same script, same checks; the call budgets are 5 to 11 of the free tier's 20.
3. **Medium**: one flagship article that introduces the series and walks through the headline tutorials (`scripts/build_medium_html.py` makes the paste-ready HTML), not 16 separate articles.
4. **Portal**: one pull request adds a tutorials index and a page per tutorial (a small generator from the same Markdown into the guide pages' template), updates the sitemap and the guides index, and is checked by the portal tests. It touches `portal/`, so it starts one pipeline run and needs one Prod approval.
5. **Plugin track** (9 pages, written 2026-12-16): `plugin-market-risk-var-and-drivers.md` (the pilot), `plugin-credit-risk-borrower-and-provision.md`, `plugin-liquidity-how-long-does-the-buffer-last.md`, `plugin-operational-risk-sma-capital-and-a-kri.md`, `plugin-portfolio-three-funds-and-their-weights.md`, `plugin-regulatory-where-does-the-bank-stand.md`, `plugin-derivatives-price-a-call-and-read-its-greeks.md`, `plugin-alm-duration-gap-and-the-six-shocks.md` and `plugin-mcp-browse-and-call.md`. Each shows the request, the verified tool call and the verified result for one use case per user-facing plugin, with functions that work with no key and inputs short enough to type. Not on the portal yet: the portal generator and the SEO script skip `plugin-*` sources until the owner decides to publish them there (one more pipeline run), and the Medium article stays on hold until the owner decides to include them (the pages now have screenshots).

**How the eight pages after the pilot were checked.** Each page's own request was run in a nested Claude Code session (the plugin, plus the matching domain plugin, against a local API), one session per page with its follow-ups resumed in the same session, and the tool calls compared with the page's. In every session Claude called the function the page names with the page's arguments, and the numbers it reported were the page's. What differed, and what the pages say about it: Claude sometimes loads the domain skill first and sometimes goes straight to the function's own tool (the pages show the generic call and verify both); on the regulatory page it sent billions (9.6, 80) where the page sends full amounts, which gives the same ratios; on the liquidity page it re-ran the buffer sizing after the stress as well, and the page shows that call; and on the operational page a KRI follow-up that did not name pyvar was answered without any tool call, with Claude saying so, which is why that request now says "use pyvar". The keyless listing on the pyvar-mcp page was run the same way on a server with no key.

## Risks and rules

- **Accuracy.** A tutorial states a result of a function; it does not restate a regulation beyond what the function documents. Where a number depends on an input the reader must source (a risk weight, a threshold), the page says so. Regulatory logic (`CLAUDE.md` section 4) is never simplified to make a page shorter.
- **Prose that outlives its numbers.** Claims in the text are computed or asserted by a check block, so a changed engine result fails the build instead of leaving a false sentence. The pilot caught two such cases while being written (foundation IRB is dearer than the standardised approach for most of the book, not cheaper; a stage 2 trigger was the watchlist, not days past due).
- **What the checks caught while the sixteen were written.** Wrong claims that a sentence would otherwise have carried: that a slower-fading run exhausts a buffer sooner (it is the faster one); that a function's `terminal_buffer` is the balance at day 30 (it is the balance on the first negative day); that the bootstrapped zero rates are annually compounded (they are continuous); that equities dominate the equal-weight risk (equities and commodities each carry about 31%); that foundation IRB saves capital (it costs more than the standardised approach on most of that book). Each is now computed or asserted in the build.
- **Numpy drift.** Random draws can change with the numpy version. The page names the version; the build runs on one.
- **Not advice.** Every page ends with what to check and says the data is synthetic.
- **Keys.** No page contains a key; the test rejects key-shaped strings.
