"""scripts/stress/golden.py: the accuracy passes of the stress test (`stress_load.py --profile golden --pass <name>`).

Reasoning (docs/stress/PLAN.md section 5):
- Three comparisons, none of which trusts the deployed API alone: the API against the same functions called IN PROCESS
  in the same image (pass `engine`), the API against itself (pass `serial`: the noise floor), and the API under
  concurrency against a serial baseline taken before the load (pass `concurrent`). Independent reference values are
  the 685 tests of tests/validation, run on the image by the agent (they are not repeated here).
- A number is compared after rounding to 12 significant digits, with a relative tolerance of 1e-9 and an absolute one
  of 1e-12; keys that are timings or ids are ignored. Concurrency is declared a contaminator only above 10 times the
  measured serial noise floor (Numba reductions can differ in the last bits).
- The regulatory thresholds are never parameters (CLAUDE.md section 4): only the INPUT data of the boundary cases
  change (the Basel traffic light at 4, 5, 9 and 10 breaches of 250 days; LCR exactly 100%). The P&L-attribution zone
  edges and the six IRRBB shocks are NOT covered by this version: the script says so in its output.
- Output is counts and function names only (never a request or a response body): the lines go to the log group.
"""

from __future__ import annotations

import asyncio
import math
import random
import re
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from stress_load import Runner

IGNORED_KEYS = frozenset(
    {
        "duration_ms",
        "elapsed_ms",
        "latency_ms",
        "runtime_ms",
        "time_ms",
        "computed_at",
        "timestamp",
        "request_id",
        "task_id",
        "started_at",
        "completed_at",
    }
)
REL_TOL, ABS_TOL, DIGITS = 1e-9, 1e-12, 12
# The homogeneity pass. At the payloads' own notional (1.0) the engine's rounding of amounts (to a cent, and to a whole unit for
# emir_margin_requirement) is a large share of an amount, so "doubled to 1e-12" cannot hold: run st-20261209 flagged 11
# functions, and measured on the real engine every offending leaf is an amount off by exactly 0.01 (or 1.0) whatever the
# notional, never by a share of its value. The pass now runs at a realistic notional and allows the rounding on amounts only:
# a number above AMOUNT_ABOVE is rounded to at most a unit, so 2 x round(x) and round(2x) differ by at most ROUNDING_ALLOWANCE;
# a smaller number (a percentage, a count, a flag) must still scale exactly.
HOMOGENEITY_NOTIONAL = 100_000_000.0
AMOUNT_ABOVE = 1_000.0
ROUNDING_ALLOWANCE = 1.5


def var_abs_matches(var_abs: float, var_pct: float, portfolio_value: float) -> bool:
    """var_abs is var_pct times the portfolio value, to the engine's own rounding.

    The engine returns var_pct rounded to 6 decimals and var_abs = round(the unrounded var_pct x portfolio_value, 2)
    (engine/montecarlo.py), so the two cannot agree to 1e-12: in run st-20261209 all 12 jobs were "bad" on that
    tolerance, and a real scaling error would have shown the same 12 of 12. They agree to within half a unit of the
    last decimal of each: 5e-7 on the ratio, and half a cent on the amount (0.005 / portfolio_value on the ratio).
    A real error (a factor, a missing portfolio value) is many orders of magnitude outside that.
    """
    if portfolio_value <= 0:
        return False
    return abs(var_abs / portfolio_value - var_pct) <= 5e-7 + 0.005 / portfolio_value + 1e-12


HEAVY_ROUTES = (
    "/api/v1/market-risk/monte_carlo_expected_shortfall",
    "/api/v1/derivatives/asian_option_pricer",
    "/api/v1/derivatives/heston_stochastic_volatility_model",
)
HEAVY_SIZES = (20_000, 40_000, 60_000, 100_000)
TRAFFIC_ROUTE = "/api/v1/market-risk/traffic_light_backtesting"
LCR_ROUTE = "/api/v1/liquidity/liquidity_coverage_ratio_lcr"
NOT_COVERED = ("pat_zone_edges", "irrbb_six_shocks")


def round_sig(value: float, digits: int = DIGITS) -> float:
    """A float rounded to `digits` significant digits (zero, nan and inf pass through)."""
    if value == 0 or not math.isfinite(value):
        return value
    return round(value, digits - 1 - int(math.floor(math.log10(abs(value)))))


def normalise(obj: Any) -> Any:
    """The same structure without the ignored keys and with floats rounded to 12 significant digits."""
    if isinstance(obj, dict):
        return {k: normalise(v) for k, v in sorted(obj.items()) if k not in IGNORED_KEYS}
    if isinstance(obj, list):
        return [normalise(v) for v in obj]
    if isinstance(obj, float):
        return round_sig(obj)
    return obj


_PATH_PART = re.compile(r"\.([^.\[\]]+)|\[(\d+)\]")


def leaf(obj: Any, path: str) -> Any:
    """The value at a json path as `diffs` names it (".price", ".rows[2].x"); "<missing>" when the path is not there."""
    for key, index in _PATH_PART.findall(path):
        try:
            obj = obj[int(index)] if index else obj[key]
        except (KeyError, IndexError, TypeError):
            return "<missing>"
    return obj


def short(value: Any, width: int = 60) -> str:
    """repr(value), cut to `width` characters: a golden-diff line shows the two values and never a whole answer."""
    text = repr(value)
    return text if len(text) <= width else text[: width - 3] + "..."


def rel_diff(a: float, b: float) -> float:
    """The relative difference of two numbers (absolute when both are tiny)."""
    scale = max(abs(a), abs(b))
    return abs(a - b) if scale < 1.0 else abs(a - b) / scale


def diffs(a: Any, b: Any, path: str = "") -> list[tuple[str, float]]:
    """(json path, relative difference) of every leaf that differs beyond the tolerance; inf for a different shape."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return [] if a == b else [(path, math.inf)]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL):
            return []
        return [(path, rel_diff(float(a), float(b)))]
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[tuple[str, float]] = []
        for key in sorted(set(a) | set(b)):
            if key in IGNORED_KEYS:
                continue
            if key not in a or key not in b:
                out.append((f"{path}.{key}", math.inf))
            else:
                out += diffs(a[key], b[key], f"{path}.{key}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [(path, math.inf)]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += diffs(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [(path, math.inf)]


def fn_name(route: str) -> str:
    return route.rsplit("/", 1)[-1]


def build_cases(payloads: dict[str, dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """All the benchmark payloads (one per function) and the 12 heavy inline cases (3 routes x 4 sizes)."""
    cases: list[tuple[str, dict[str, Any]]] = [
        (route, dict(body)) for route, body in payloads.items()
    ]
    for route in HEAVY_ROUTES:
        for size in HEAVY_SIZES:
            body = dict(payloads[route])
            if route != HEAVY_ROUTES[2]:
                body["n_simulations"] = size
            cases.append((route, body))
    return cases


def boundary_cases() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """(route, body, expectation) with the thresholds untouched: the Basel traffic light and LCR at exactly 100%."""
    out: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for breaches, zone in ((4, "green"), (5, "yellow"), (9, "yellow"), (10, "red")):
        returns = [-0.02] * breaches + [0.001] * (250 - breaches)
        body = {"actual_returns": returns, "var_estimates": [0.01] * 250}
        out.append(
            (TRAFFIC_ROUTE, body, {"zone": zone, "n_breaches": breaches, "n_observations": 250})
        )
    # net outflows = 800 - min(200, 0.75 x 800) = 600, so HQLA of 600 is a ratio of exactly 100%
    out.append(
        (
            LCR_ROUTE,
            {"hqla": 600.0, "gross_outflows": 800.0, "gross_inflows": 200.0},
            {"lcr": 100.0},
        )
    )
    return out


def check_boundary(route: str, data: dict[str, Any], expect: dict[str, Any]) -> list[str]:
    """What is wrong with one boundary answer (empty when exact)."""
    problems: list[str] = []
    if route == TRAFFIC_ROUTE:
        zone = str(data.get("basel_zone", "")).lower()
        if expect["zone"] not in zone:
            problems.append("zone")
        if data.get("n_breaches") != expect["n_breaches"]:
            problems.append("n_breaches")
        if data.get("n_observations") != expect["n_observations"]:
            problems.append("n_observations")
        multipliers = [
            v for k, v in data.items() if "multiplier" in k and isinstance(v, (int, float))
        ]
        bounds = {"green": (3.0, 3.0), "yellow": (3.4, 3.85), "red": (4.0, 4.0)}[expect["zone"]]
        for value in multipliers:
            if not bounds[0] - 1e-12 <= value <= bounds[1] + 1e-12:
                problems.append("multiplier")
    else:
        values = [v for k, v in data.items() if "lcr" in k.lower() and isinstance(v, (int, float))]
        if not any(abs(v - 100.0) <= 1e-12 or abs(v - 1.0) <= 1e-12 for v in values):
            problems.append("lcr_not_exactly_100_percent")
        flags = [v for k, v in data.items() if isinstance(v, bool) and "compl" in k.lower()]
        if flags and not all(flags):
            problems.append("lcr_flag_false")
    return problems


async def _send(
    runner: Runner, sem: asyncio.Semaphore, route: str, body: dict[str, Any], n: int, label: str
) -> tuple[int, dict[str, Any]]:
    async with sem:
        await runner.pace()
        started = time.monotonic()
        token = runner.token("enterprise", n % max(1, runner.args.subs))
        status, ms, response = await runner.call("POST", route, token=token, body=body)
        runner.recorder.record(label, status, ms, started - runner.t0)
        data: dict[str, Any] = {}
        if response is not None and status == 200:
            try:
                parsed = response.json()
                data = parsed if isinstance(parsed, dict) else {"value": parsed}
            except ValueError:
                data = {}
        return status, data


# A serial sweep that other answers are compared with sends a failed request again this many times.
SERIAL_RETRIES = 2


async def _serial(
    runner: Runner, cases: list[tuple[str, dict[str, Any]]], label: str
) -> list[tuple[int, dict[str, Any]]]:
    """One serial sweep whose failed requests (status 0, 5xx, anything but 200) are sent again, up to twice.

    Run st-20261209b: one request of the baseline sweep ended with status 0, a transport error. `_send` gave it the
    answer {}, which became that case's baseline, and every concurrent answer for the case (3 of 3 repeats, the service
    had answered each with a 200) then differed from it ("shape", `.price`, want "<missing>"): gate 4 FAIL for an
    answer that was never wrong. The run before had the same status 0 at the same point of its serial pass. A failed
    request says nothing about an answer, so it is sent again; one that still fails stays a non-200 in the result and
    its case is left out of the comparisons (see `_missing`).
    """
    results, _ = await _sweep(runner, cases, 1, label)
    one = asyncio.Semaphore(1)
    for _ in range(SERIAL_RETRIES):
        failed = [i for i, (status, _) in enumerate(results) if status != 200]
        if not failed or runner.stop.is_set():
            break
        await asyncio.sleep(1.0)
        for i in failed:
            if runner.stop.is_set():
                break
            results[i] = await _send(runner, one, cases[i][0], cases[i][1], i, label)
    return results


def _missing(results: list[tuple[int, dict[str, Any]]]) -> frozenset[int]:
    """The cases whose baseline answer is not a 200: there is nothing to compare their later answers with."""
    return frozenset(i for i, (status, _) in enumerate(results) if status != 200)


async def _sweep(
    runner: Runner,
    cases: list[tuple[str, dict[str, Any]]],
    inflight: int,
    label: str,
    shuffle: bool = False,
    rng: random.Random | None = None,
) -> tuple[list[tuple[int, dict[str, Any]]], list[int]]:
    """Send every case (serially when inflight is 1); the answers come back in the order of `cases`."""
    order = list(range(len(cases)))
    if shuffle and rng is not None:
        rng.shuffle(order)
    sem = asyncio.Semaphore(inflight)
    results: list[tuple[int, dict[str, Any]]] = [(0, {})] * len(cases)

    async def go(i: int) -> None:
        results[i] = await _send(runner, sem, cases[i][0], cases[i][1], i, label)

    if inflight == 1:
        for i in order:
            if runner.stop.is_set():
                break
            await go(i)
    else:
        await asyncio.gather(*(go(i) for i in order))
    return results, order


def _count_errors(results: list[tuple[int, dict[str, Any]]]) -> int:
    return sum(1 for status, _ in results if status == 0 or status >= 500)


def _compare(
    runner: Runner,
    cases: list[tuple[str, dict[str, Any]]],
    expected: list[dict[str, Any]],
    actual: list[tuple[int, dict[str, Any]]],
    allowed: float,
    label: str,
    skip: frozenset[int] = frozenset(),
) -> tuple[int, float]:
    """Compare every answer; one `golden-diff` line per mismatch (function and json path only). (count, worst).

    `skip` holds the cases that have no baseline (a failed serial request): they are not compared.
    """
    mismatches, worst = 0, 0.0
    for i, ((route, _), want, (status, got)) in enumerate(zip(cases, expected, actual)):
        if i in skip:
            continue
        if status != 200:
            mismatches += 1
            runner.recorder.line(
                cls="golden-diff", pass_=label, fn=fn_name(route), why=f"status {status}"
            )
            continue
        found = [d for d in diffs(normalise(want), normalise(got)) if d[1] > allowed]
        if found:
            mismatches += 1
            path, rel = max(found, key=lambda d: d[1])
            worst = max(worst, rel if math.isfinite(rel) else 1e9)
            # the two values at the path (run st-20261209: "shape" on asian_option_pricer .price, and nothing to say what
            # differed): benchmark answers, not user data, so a short repr of each is printed
            runner.recorder.line(
                cls="golden-diff",
                pass_=label,
                fn=fn_name(route),
                field=path,
                rel=rel if math.isfinite(rel) else "shape",
                want=short(leaf(normalise(want), path)),
                got=short(leaf(normalise(got), path)),
            )
    return mismatches, worst


async def run(
    runner: Runner, payloads: dict[str, dict[str, Any]] | None = None, inproc: Any = None
) -> None:
    """Run the pass named by `--pass` and print its counts."""
    args = runner.args
    if payloads is None:
        import trial_weight_bench  # noqa: PLC0415 - heavy import, only when the accuracy passes run

        payloads = trial_weight_bench.load_payloads()
    runner.payloads = payloads
    name = args.pass_name
    cases = build_cases(payloads)
    if args.limit:
        cases = cases[: args.limit]
    rng = random.Random(args.seed)  # nosec B311 - shuffle order, not a security use
    line = runner.recorder.line

    if name == "engine":
        if inproc is None:
            import trial_weight_bench  # noqa: PLC0415

            async with trial_weight_bench._client() as (client, headers):
                expected = [
                    (await client.post(r, json=b, headers=headers)).json() for r, b in cases
                ]
        else:
            expected = [await inproc(r, b) for r, b in cases]
        results = await _serial(runner, cases, "golden-engine")
        mismatches, worst = _compare(runner, cases, expected, results, REL_TOL, "engine")
        total = len(cases)
        line(
            cls="golden",
            pass_="engine",
            cases=total,
            mismatches=mismatches,
            worst=worst,
            errors=_count_errors(results),
        )
        if total and mismatches / total > 0.05:
            runner.abort("more than 5% of the API answers differ from the engine in process")

    elif name == "serial":
        first = await _serial(runner, cases, "golden-serial")
        base = [normalise(d) for _, d in first]
        missing = _missing(first)
        floor, errors = 0.0, _count_errors(first)
        for _ in range(max(1, args.repeat)):
            again, _ = await _sweep(runner, cases, 1, "golden-serial")
            errors += _count_errors(again)
            for i, (want, (status, got)) in enumerate(zip(base, again)):
                if status == 200 and i not in missing:
                    found = diffs(want, normalise(got))
                    floor = max([floor] + [d[1] for d in found if math.isfinite(d[1])])
        line(
            cls="golden",
            pass_="serial",
            cases=len(cases),
            repeats=args.repeat,
            noise_floor=floor,
            errors=errors,
            baseline_missing=len(missing),
        )

    elif name == "concurrent":
        base_results = await _serial(runner, cases, "golden-serial")
        base = [normalise(d) for _, d in base_results]
        missing = _missing(base_results)
        again, _ = await _sweep(runner, cases, 1, "golden-serial")
        floor = max(
            [0.0]
            + [
                d[1]
                for i, (w, (s, g)) in enumerate(zip(base, again))
                if s == 200 and i not in missing
                for d in diffs(w, normalise(g))
                if math.isfinite(d[1])
            ]
        )
        allowed = max(REL_TOL, 10 * floor)
        digest = {repr(w): i for i, w in enumerate(base) if i not in missing}
        total_mismatch = foreign = errors = 0
        background = (
            asyncio.create_task(_background(runner, args.background)) if args.background else None
        )
        for _ in range(max(1, args.repeat)):
            results, _ = await _sweep(
                runner, cases, args.inflight, "golden-concurrent", args.shuffle, rng
            )
            errors += _count_errors(results)
            m, _worst = _compare(runner, cases, base, results, allowed, "concurrent", skip=missing)
            total_mismatch += m
            for i, (status, got) in enumerate(results):
                if i in missing:
                    continue
                other = digest.get(repr(normalise(got)))
                if status == 200 and other is not None and other != i and base[other] != base[i]:
                    foreign += 1
                    # which case this answer is a copy of (the function names, so the contamination can be traced)
                    runner.recorder.line(
                        cls="golden-diff",
                        pass_="concurrent",
                        fn=fn_name(cases[i][0]),
                        why="foreign",
                        other=fn_name(cases[other][0]),
                    )
        if background:
            runner.stop_background = True
            await asyncio.gather(background, return_exceptions=True)
        line(
            cls="golden",
            pass_="concurrent",
            cases=len(cases),
            repeats=args.repeat,
            noise_floor=floor,
            allowed=allowed,
            mismatches=total_mismatch,
            foreign_signatures=foreign,
            errors=errors,
            baseline_missing=len(missing),
        )

    elif name == "homogeneity":
        pairs = [(r, b) for r, b in cases if "portfolio_value" in b and r not in HEAVY_ROUTES]
        checked = bad = errors = 0
        for route, body in pairs:
            single = {**body, "portfolio_value": HOMOGENEITY_NOTIONAL}
            double = {**body, "portfolio_value": HOMOGENEITY_NOTIONAL * 2}
            (s1, d1), (s2, d2) = [
                (await _sweep(runner, [(route, x)], 1, "golden-homog"))[0][0]
                for x in (single, double)
            ]
            if s1 != 200 or s2 != 200:
                errors += 1
                continue
            checked += 1
            if not _homogeneous(normalise(d1), normalise(d2)):
                bad += 1
                line(cls="golden-diff", pass_="homogeneity", fn=fn_name(route), why="not degree 1")
        line(cls="golden", pass_="homogeneity", pairs=checked, not_scaling=bad, errors=errors)

    elif name == "boundary":
        sem = asyncio.Semaphore(args.inflight)
        bad = errors = sent = 0
        for route, body, expect in boundary_cases():
            outcomes = await asyncio.gather(
                *(
                    _send(runner, sem, route, body, i, "golden-boundary")
                    for i in range(max(1, args.repeat))
                )
            )
            for status, data in outcomes:
                sent += 1
                if status != 200:
                    errors += 1
                elif check_boundary(route, data, expect):
                    bad += 1
                    line(
                        cls="golden-diff",
                        pass_="boundary",
                        fn=fn_name(route),
                        why=",".join(check_boundary(route, data, expect)),
                    )
        line(
            cls="golden",
            pass_="boundary",
            sent=sent,
            wrong=bad,
            errors=errors,
            not_covered=list(NOT_COVERED),
        )

    elif name == "var":
        await asyncio.gather(*(runner.queued() for _ in range(args.count)))
        results = [(pv, res) for pv, res in runner.job_results]
        keys = ("var_pct", "cvar_pct", "mu", "sigma")
        reference = results[0][1] if results else {}
        different = scale_bad = 0
        for pv, res in results:
            if any(res.get(k) != reference.get(k) for k in keys):
                different += 1
            if "var_abs" in res and not var_abs_matches(res["var_abs"], res["var_pct"], pv):
                scale_bad += 1
        line(
            cls="golden",
            pass_="var",
            jobs=args.count,
            completed=len(results),
            different=different,
            var_abs_scale_bad=scale_bad,
        )

    else:
        runner.abort(f"unknown --pass {name}")


async def _background(runner: Runner, rate: float) -> None:
    """Mix-A traffic at `rate` beside a pass (the L2 background of the plan)."""
    from stress_load import MIXES, pick_class  # noqa: PLC0415

    runner.stop_background = False
    tasks: set[asyncio.Task[None]] = set()
    loop = asyncio.get_running_loop()
    while not runner.stop.is_set() and not runner.stop_background:
        cls = pick_class(MIXES["mixed-A"], runner.rng)
        if cls == "queued":
            cls = "cheap"
        runner.serial += 1
        task = loop.create_task(runner.one(cls, time.monotonic()))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        await asyncio.sleep(1.0 / max(rate, 1e-9))
    if tasks:
        await asyncio.wait(tasks, timeout=60)


def _homogeneous(single: Any, double: Any) -> bool:
    """Every number is unchanged or doubled: a degree-1 homogeneous function of portfolio_value (amounts to the engine's rounding)."""
    if isinstance(single, dict) and isinstance(double, dict):
        return set(single) == set(double) and all(
            _homogeneous(single[k], double[k]) for k in single
        )
    if isinstance(single, list) and isinstance(double, list):
        return len(single) == len(double) and all(
            _homogeneous(a, b) for a, b in zip(single, double)
        )
    if (
        isinstance(single, (int, float))
        and isinstance(double, (int, float))
        and not isinstance(single, bool)
    ):
        rounding = ROUNDING_ALLOWANCE if max(abs(single), abs(double)) > AMOUNT_ABOVE else ABS_TOL
        same = math.isclose(single, double, rel_tol=REL_TOL, abs_tol=rounding)
        doubled = math.isclose(2 * single, double, rel_tol=REL_TOL, abs_tol=rounding)
        return same or doubled
    return single == double
