# What to expect from pyvar.com under load: the results of our production stress test

*Twelve runs against the live service in December 2026. How fast it answers, whether the numbers stay right, which limits you will meet, what happens when a part of the system fails, and what we did not measure.*

![A Pyvar scientific calculator struck by a lightning bolt, wired to a Numba JIT compiler and a cloud of spot workers](./assets/stress-test/hero-1400x788.jpg)

---

[pyvar.com](https://www.pyvar.com) is an open-source REST API with 385 risk functions: Value-at-Risk, Expected Shortfall, Basel backtesting, liquidity ratios, derivatives pricing and more. People copy its numbers into risk reports, so we wanted to know, with measurements and not with hopes, what a user can expect when the service is busy, when a part of it breaks, and after it has been running for hours.

We tested **production**, not a copy of it, between 8 and 12 December 2026. The figures below come from the last complete pass of each test. Where a number rests on a few samples we say how few.

## The short version

- **Speed.** Everyday calls answered in about 25 ms at the 95th percentile, measured from inside AWS. A heavy 100,000-path Monte Carlo call took about 0.34 s at the median and 0.85 s at the 95th percentile. Queuing a VaR job returned in about 0.2 s.
- **Accuracy.** 397 cases compared against the engine, three times each, also with several calls in flight at once: **0 differences**.
- **Steady load.** Over four hours at about one request a second: 15,572 requests, **0 errors**, memory flat, latency unchanged within 4.4%.
- **When something fails.** Stop one of the two API servers, restart them all, fail over the database, break the cache: in our drills, **no request failed** at test load. Full capacity came back within about four minutes (the database in half a minute).
- **Limits are exact.** The 21st free request of the day is refused with a 429 and a `Retry-After`; so is the 41st assistant question.
- **What we did not measure** is listed at the end. Read it.

## How we tested

An AI agent, driven by written prompts kept in the repository and authorised by a person for each attempt, ran the tests against the live service, with a dollar budget. The load came from inside AWS, through the same public edge your requests use, and from a single server process run beside its load generator when the public edge would not let us send faster. The last four runs cost under a dollar each.

Numbers measured from inside AWS leave out the distance between you and us. From an ordinary machine outside AWS, the first byte of the home page took **98 ms at the median and 159 ms at the 95th percentile** (30 requests). Add that to the calls below.

## Speed

Measured through the public edge at about 1.3 requests a second for 20 to 32 minutes. Milliseconds at the 95th percentile unless stated.

| What you call | Result |
|---|---|
| Static pages and files | 24 ms |
| Everyday functions (cheap calculations) | 22 to 24 ms |
| Account check (`/auth/me`) | 37 to 49 ms |
| Heavy call: 100,000 Monte Carlo paths | median 339 ms, 95th percentile 846 ms, 99th percentile 1.8 s (30 calls) |
| Queue a VaR job | median 227 ms, largest of 7: 302 ms |
| No-sign-up trial call | 63 ms (6 calls) |

Two things to know about the heavy call. One such call on its own took 0.26 s; two at the same moment took about 1.5 s each, because they share a processor. And a request for more simulations than your plan allows is refused straight away with a 403 (for a Pro token we tried 250,000 and 500,000 paths: refused in under 200 ms). Absurd sizes are rejected with a 422 instead of being run, and the service stayed responsive throughout.

**Queued jobs.** The compute itself takes well under a second. What you see is mostly how often you poll: our client polls through the public edge about every ten seconds and read 10.3 to 10.4 s end to end, also for the first job after fifteen quiet minutes, because one worker is always running. Ask the same question twice within an hour and the second answer comes straight back (HTTP 200 instead of 202), from a cache.

## Load

- **Steady, through the public edge:** about 1.3 requests a second for 32 minutes, six clients: 2,142 requests, **0 errors**.
- **One server process alone**, with the generator beside it on half a processor: a ramp from 0.5 to 9 requests a second, then 9 a second for ten minutes. Every target was met after the first minute.
- **A sudden jump** from 2 to 10 requests a second and back: 5,037 requests, **0 errors**, and the health check never failed. The first ten seconds of a freshly started process are slower (static pages about 2.5 s at the 95th percentile), which is what a cold start costs. Through the public edge, a jump took twenty seconds to settle back inside the targets, with 0 errors in 793 requests.

## Accuracy

We compared what the API returns with what the engine computes directly, for **397 cases** (385 function payloads plus 12 heavy ones):

- **0 differences** when called one at a time, three times each (identical, repeated);
- **0 differences** with four calls in flight, shuffled, three repeats, while a background load ran beside it, and no answer that belonged to a different request;
- the Basel traffic-light boundaries (4, 5, 9 and 10 breaches in 250 days) and a liquidity ratio of exactly 100%: **0 wrong** in 550 calls;
- the same calculations at notionals of 100 and 200 million: 17 pairs, all scaling as they should;
- 12 queued VaR jobs: all completed, all identical; and the audit table held exactly the 10 rows for the 10 jobs that were queued (two answered from the cache).

**Not covered by this API-level pass:** the P&L-attribution zone edges and the six interest-rate shock scenarios. The engine's own validation suite (716 tests) covers them; this pass did not go through the API for them.

## Limits you will meet

- **Free:** the 21st request of the day is a 429, with `Retry-After` set to the seconds until your day resets.
- **Education:** 20 requests a minute (the 21st in a minute is a 429 with a `Retry-After` of about a minute, and does not use up your day) and 100 a day.
- **Pro:** 30 of 30 test calls served, no refusal.
- **Assistant (typed questions, free tier):** 40 answers, the 41st refused with a 429. The answers took 2.8 s at the median and 4.9 s at the 95th percentile. We planted strings that must never appear in an answer and checked 45 responses: none leaked.
- **A burst from one address.** The edge protects the service from floods. After a sustained burst well beyond normal use, one address is blocked and then served again about **four minutes** later (256 s in our test). If many people share one address, that is the behaviour to expect.

## When a part fails

Each row is a deliberate failure under about 1.3 requests a second of mixed load.

| What we did | What a user saw | Recovery |
|---|---|---|
| Stopped one of the two API servers | 0 of 286 requests failed around the event (0 of 1,188 over the drill); latency stayed inside the targets | back to two servers in 156 s |
| Restarted all API servers, one after another | 0 of 1,584 requests failed; healthy servers never fewer than two | settled in 253 s |
| Failed over the database | 0 of 1,009 requests failed | about 33 s |
| Cache refused connections | 239 of 239 calls served; limits are not enforced while the cache is down | until it returns |
| Cache accepted connections but never answered | 239 of 239 served; the health check peaked at 2.4 s | until it returns |
| Killed the queue worker mid-job (hard, 3 trials) | no job lost; a running job is retried after about a minute, so it arrives 2 to 3 minutes late (slowest 174.5 s) | replacement worker in 54 to 135 s |
| Shut the worker down gracefully (1 trial) | all 6 jobs completed in 8.4 s, none retried | replacement in 12 s |

The practical reading: in our drills a single failure caused no failed requests, a queued job was retried rather than lost, and a retried job arrived late.

## A long run

Four hours at about 0.9 requests a second, four clients: **15,572 requests, 0 errors, no 429**. Memory per server grew about 1% (peak 78%). Database connections stayed at 8 or fewer. Latency in hour four against hour one: static −3%, account check +1%, cheap calls 0%, heavy calls −4%. No server restarted.

## What changed because of the test

A stress test is meant to change things. Four user-visible results:

- **The first VaR submit on a freshly started server** took 1.0 to 1.1 s. It now takes 0.1 to 0.3 s.
- **Occasional 502s on a connection the server had closed too early** (about one in 300 to 400 requests in the idle runs) are gone: none in more than 28,000 requests across the two long runs.
- **A cache that hangs** used to stall a server's health check for 45 s. It now takes at most 2.4 s.
- **A full redeploy** took 740 s, because a new server was judged unhealthy before it had finished starting. It now takes 253 s.

## What we did not measure

- **More than about 1.3 requests a second through the public edge.** The edge's own protection would not let a test send faster. One process met every target at 9 a second, but the real service never needed to add a server in any run we watched, so how it scales in a real surge is unmeasured.
- **A VaR submit during a database failover.** The failover itself was clean, but our one submitter had finished minutes before it. That path is unseen.
- **A second graceful worker shutdown.** One trial passed; a second could not be arranged with jobs this short.
- **The two accuracy areas named above**, through the API.
- **Anything about money.** Payments and billing were out of scope.

## Check it yourself

The tests, their prompts and every result are in the open repository, [github.com/fibtecltd/pyvar](https://github.com/fibtecltd/pyvar), under [`docs/stress/`](https://github.com/fibtecltd/pyvar/tree/master/docs/stress): the [README](https://github.com/fibtecltd/pyvar/blob/master/docs/stress/README.md) (the programme), [before and after](https://github.com/fibtecltd/pyvar/blob/master/docs/stress/before-after.md) (each change with its figures), the [closure summary](https://github.com/fibtecltd/pyvar/blob/master/docs/stress/closure-summary.md) (what is and is not known) and the [results](https://github.com/fibtecltd/pyvar/tree/master/docs/stress/results) (one file per run, numbers only).
