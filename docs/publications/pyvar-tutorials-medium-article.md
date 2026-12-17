# From a free API key to a risk report: sixteen pyvar tutorials, and why every number in them is real

*Task-based walk-throughs for eight risk domains, from a daily VaR report to an ICAAP capital stack. Each one is run for real, and a build fails if a sentence stops being true of the numbers.*

![A smiling presenter beside a Pyvar scientific calculator whose display shows the integral of e to the minus x squared from 0 to 1, equal to 0.7468, wired to a Numba JIT compiler and a cloud of spot workers, under the banner Tutorials: From a Free API Key to a Risk Report in 8 Domains](./assets/tutorials/hero-1400x788.jpg)

---

[pyvar.com](https://www.pyvar.com) has 385 risk functions behind one REST API, a Python client, Jupyter magics, an MCP server and a set of Claude Code plugins. We have guides for each of those, and examples that show one function at a time. What they do not show is the thing a risk analyst actually has to produce: a **report**. A daily VaR page. An IFRS 9 provision. A liquidity monitor. Those take three to six functions chained together, a decision about which one to believe, and a check on whether the result makes sense.

So we wrote sixteen tutorials, two for each of the eight domains, and built them so that they cannot quietly go wrong.

## The short version

- **Sixteen tutorials, eight domains:** market risk, credit risk, liquidity, ALM, operational risk, portfolio analytics, regulatory capital and derivatives. Each takes 15 to 20 minutes and ends in something you could hand to a colleague.
- **Four ways in on every page:** the Python client carries the story; the same call is then shown over curl, as a Jupyter cell and as a Claude Code request, and a build checks that all four return exactly the same numbers.
- **Every number is produced by running the page.** The code blocks are executed against the real API code, the output is pasted in by the build, and the numbers inside sentences are computed from the results, not typed.
- **They fit a free key.** A free key allows 20 calls a day. The longest tutorial makes 11, and the build refuses a tutorial that needs more than 20.
- **They run on synthetic data** and say so on every page. They are not investment or regulatory advice.
- **Nine more are for Claude Code**, one for each plugin, with screenshots of a real install. They work with no key at all.

## What a tutorial looks like

Each page follows the same shape. It names a result you will build ("a daily VaR report", "the IFRS 9 provision for a three-loan book"). It says what you need, which is always the same: a free key, Python and `pip install pyvar-client`. Then it goes through the job in steps, with the code, what the code printed, and a paragraph on how to read it. Near the end the same call appears over REST, in a notebook and as a request to Claude Code. The last section is always **what to check before you rely on it**: the assumptions that are yours, not pyvar's.

Here is the start of the first one. This is the whole of the pyvar part:

```python
from pyvar_client import Client

client = Client()  # reads PYVAR_API_KEY

result = client.market_risk.historical_simulation_var(
    returns=book_returns.tolist(),      # the book's daily returns, built earlier on the page
    portfolio_value=10_000_000,
    confidence_level=0.99,
)
print(result["var_abs"])
```

## What the tutorials turned up

Writing a workflow instead of a single call keeps surfacing things that one call hides. These are the results the pages produce, each from a different domain.

**Four VaRs for one book disagree.** On a five-asset, 10,000,000 book with fat-tailed returns, the parametric VaR is 133,134, Cornish-Fisher gives 147,298, filtered historical simulation 163,151 and plain historical simulation 167,276: a spread of 26% from lowest to highest. Against a limit of 150,000, two methods say the book is inside and two say it is not. The component VaR then shows that equities, 40% of the book, are 79% of the risk. [Your daily VaR report](https://www.pyvar.com/tutorial-market-risk-daily-var-report.html)

**A bank can pass each liquidity shock and fail both.** The bank in [How long do we survive a run?](https://www.pyvar.com/tutorial-liquidity-survival-horizon.html) survives an idiosyncratic run with 1,500,000 to spare and a market-wide shock easily, and runs 15,750,000 short when the two arrive together. Its buffer lasts 20 full days of the 30 the LCR looks at. Run the shocks separately and you would have reported two passes.

**Foundation IRB can cost more than the standardised approach.** On a three-borrower book, [foundation IRB](https://www.pyvar.com/tutorial-credit-risk-sa-vs-irb-capital.html) needs 5.2% more capital than the standardised approach, and advanced IRB 15.8% less. The only difference between the two IRB columns is the loss given default: the saving comes from the bank's own LGD, not from having its own PD model.

**Interest rates can hurt EVE while helping NII.** A 200bp rise takes 23,908,703 off the economic value of equity, 13.3% of Tier 1 and inside the 15% outlier line, while the next 12 months of net interest income go up by 7,000,000. At a 300bp shock the same book is at 19.4% of Tier 1 and breaches the test. [IRRBB in practice](https://www.pyvar.com/tutorial-alm-irrbb-six-shocks.html) shows both measures side by side.

**A 99.9% quantile from 5,000 simulated years is a guess.** Twenty independent 5,000-year runs of the same operational-loss model give a 99.9% OpVaR anywhere from 9,543,570 to 12,742,437, a spread of 29% of the mean. Runs of 100,000 years vary by 7%. The tutorial works this out in plain numpy, next to the API's answer, so you can see the noise rather than take it on trust. [From loss data to operational VaR](https://www.pyvar.com/tutorial-operational-loss-data-to-opvar.html)

**The output floor can move a bank under its buffer while the buffer test says all is well.** After the Basel IV floor lifts its RWA, a bank's CET1 ratio falls from 10.40% to 9.20%. The conservation buffer alone, 7.0%, is comfortably met; the combined buffer requirement is 9.44%, and the bank is below it. [Capital ratios, buffers and the output floor](https://www.pyvar.com/tutorial-regulatory-capital-ratios-and-buffers.html) walks through why a check against the conservation buffer alone would have missed it.

Two more are worth the click. In [Build a portfolio](https://www.pyvar.com/tutorial-portfolio-build-a-portfolio.html), changing one expected return by one percentage point cuts the maximum-Sharpe portfolio's equity weight from 17.1% to 5.6%. In [Judge the result](https://www.pyvar.com/tutorial-portfolio-judge-the-result.html), a fund's information ratio of 0.19 over five years gives a rough t-statistic of 0.42: the outperformance is not distinguishable from luck.

## Nine more, for Claude Code

The sixteen tutorials show the Claude Code request as one of four ways to make a call. The plugins deserve pages of their own, because what Claude does with a request is the part nobody controls, so we ran it. There are nine, one for each plugin you can install: market risk, credit risk, liquidity, operational risk, portfolio analytics, regulatory capital, derivatives, ALM and pyvar-mcp itself. Each shows the request to type, the tool call Claude makes and the result it reads back. They are checked like the rest: the build sends each page's arguments to the real pyvar-mcp server, once through the generic tool and once through the function's own tool, and fails unless both return what the Python client returns.

They need no key. With none set, pyvar-mcp asks pyvar.com for an anonymous ticket at the first call that needs one, and the ticket runs 30 of the functions: 10 calls a day, 30 in all. The screenshots below are one real session, on a fresh install from the marketplace, with no key, in Claude Code's terminal app. Every call was answered by pyvar.com.

![The /mcp screen in Claude Code: one plugin MCP server, plugin:pyvar-mcp:pyvar, connected, with 387 tools.](./assets/tutorials/plugin-1-mcp-connected.png)

*After `/plugin marketplace add fibtecltd/pyvar` and `/plugin install pyvar-mcp@pyvar-marketplace`, `/mcp` shows the server connected. No key was entered.*

Asking is plain English. The detailed transcript (`ctrl+o`) shows what Claude sent and what came back, here for a request to run `wholesale_funding_concentration` for five counterparties funding the bank 400, 250, 150, 100 and 100 million:

![The detailed transcript in Claude Code: the wholesale_funding_concentration call with the five amounts, its JSON result with an HHI of 0.265, and Claude's reply with a table and notes.](./assets/tutorials/plugin-2-keyless-call.png)

*The funding is concentrated: an HHI of 0.265, 40% with the largest counterparty, 3.8 effective counterparties. The call is the function's own tool, with the amounts as a list.*

The market-risk page asks for a 99% one-day parametric VaR on a 10,000,000 book of 50% equities, 30% bonds and 20% FX, and which position contributes most. Claude made two calls:

![The detailed transcript in Claude Code: parametric_delta_normal_var and component_var, each with the weights and the covariance matrix as lists, their JSON results, and Claude's reply: a VaR of 139,581, of which equities contribute 133,998.](./assets/tutorials/plugin-3-var-transcript.png)

*The VaR is 139,581, and equities contribute 133,998 of it. The bonds contribute -2,792 and FX 8,375.*

**What running them turned up.**

- **Claude answers from the data in front of it unless you name pyvar.** Given a question it could work out from the numbers in the request, Claude did the arithmetic itself, never called pyvar, and quoted a capital multiplier from memory. Every page says "use pyvar" and tells the reader to look for the tool call.
- **Long inputs are unreliable.** On a 250-row backtest file, the two lists Claude sent had 250 and 247 values, and pyvar refused them. The pages use inputs short enough to type and point to the Python client for long series.
- **The tool schemas told Claude the wrong thing.** pyvar-mcp 0.3.0 declared list parameters such as `weights` as objects, and in a recorded session Claude sent labelled dictionaries that pyvar refused. We fixed the schemas in 0.3.1: the same request then sent lists at the first attempt, as the screenshot above shows.
- **Claude's commentary is not the result.** In one run it said the market value of equity contributed most to an Altman Z-score, when sales over total assets did; in another it counted 39 liquidity functions where the listing has 40. The tool results were right both times. The pages keep those replies, with a note under each image.

## How we keep them true

A tutorial is only useful if you can paste it and get the same answer. The sources are Markdown with three kinds of block, and `scripts/generate_tutorials.py` turns them into the published pages by running them:

- **Code blocks run** against a local instance of the API code in the repository, in one namespace per tutorial, and the printed output is added under each block.
- **The same call is made four ways.** The curl request, the `%%pyvar` notebook cell and the MCP tool call must each return exactly what the Python client returned, or the build fails.
- **Hidden assertions guard the prose.** A sentence like "the parametric figure is the lowest" is backed by an assertion the reader never sees; if a result changes so that the sentence is false, the build stops.

This matters because we are not infallible. While the sixteen were written, the build or a re-read caught claims that a plausible sentence would otherwise have carried: that a slower-fading run exhausts a liquidity buffer sooner (it is the faster one), that the equal-weight portfolio's risk is mostly equities (equities and commodities carry about 31% each), that bootstrapped zero rates are annually compounded (they are continuous), and the foundation IRB result above, which was the opposite of what we expected. Each of those is now a check.

A second set of tests runs on every pull request. It reads each tutorial and checks, against the function catalogue, that every function and parameter it uses exists, that no key is typed into a page, and that each tutorial's call budget fits the free tier.

## What the free tier means for a tutorial

A new user should be able to run a page from top to bottom. Free keys are limited to 20 calls a day, so each tutorial declares how many calls it makes, the build counts them, and the build fails if a tutorial goes over. The pages use between 5 and 11. A reader who runs one in full still has calls left to change a number and see what happens, which is the best way to learn what a function does.

## What is not here yet

- **The plugin pages on pyvar.com.** The nine are in the repository, with their screenshots, and will join the sixteen on the site in a later release. Until then they are linked from the sources below.
- **Real market data.** Every input is synthetic, generated in the page from a fixed seed. The exact digits depend on the numpy version, and each page says which one it was built with.
- **Advice.** The functions compute figures. The loss thresholds, risk weights, run-off rates and scenarios in a real report are your institution's decisions, and each page lists the ones to take from your own rulebook.

## Try it

You need Python 3.11 or later.

```bash
pip install pyvar-client numpy
export PYVAR_API_KEY=pyvar_...
```

To try the plugins first, with no key, type this into Claude Code and then ask it to use pyvar for something:

```text
/plugin marketplace add fibtecltd/pyvar
/plugin install pyvar-mcp@pyvar-marketplace
```

You can get a free key by signing in at [pyvar.com](https://www.pyvar.com). Start with [the daily VaR report](https://www.pyvar.com/tutorial-market-risk-daily-var-report.html) if you work in market risk, or pick any of the sixteen from the [index](https://www.pyvar.com/tutorials.html). To rebuild every page yourself, run `python scripts/generate_tutorials.py` from the repository root.

## Sources

- [`docs/tutorials/`](https://github.com/fibtecltd/pyvar/tree/master/docs/tutorials): the sixteen tutorials and their index.
- [`docs/tutorials/src/`](https://github.com/fibtecltd/pyvar/tree/master/docs/tutorials/src): the sources the pages are built from.
- [The market-risk plugin page](https://github.com/fibtecltd/pyvar/blob/master/docs/tutorials/plugin-market-risk-var-and-drivers.md) and [the pyvar-mcp page](https://github.com/fibtecltd/pyvar/blob/master/docs/tutorials/plugin-mcp-browse-and-call.md): the two behind the screenshots. The other seven plugin pages sit beside them in `docs/tutorials/`.
- [`scripts/generate_tutorials.py`](https://github.com/fibtecltd/pyvar/blob/master/scripts/generate_tutorials.py): the build that runs the code and checks the four surfaces.
- [`docs/plan-tutorials.md`](https://github.com/fibtecltd/pyvar/blob/master/docs/plan-tutorials.md): the plan, the conventions and the list of what remains.
- [`tests/test_tutorials_sources.py`](https://github.com/fibtecltd/pyvar/blob/master/tests/test_tutorials_sources.py): the checks that run on every pull request.
