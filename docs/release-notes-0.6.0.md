Platform release. Package versions are separate and already published: pyvar-mcp 0.3.2 and pyvar-client 0.3.0 on PyPI.

### Added

- **Tutorials on pyvar.com** — sixteen, two per risk domain, and nine for Claude Code. Every printed number comes from a real run.
- **A weekly test of every alert topic** — the daily report mail says whether the alarms can reach someone.
- **Regulatory accuracy tests through the API** — the P&L attribution limits, and the six IRRBB shocks against the worked examples printed in BCBS d578.
- **A pre-invitation stress test**, with its scripts, protocol and results in `docs/stress/`.
- **API keys issued per account** in the daily report mail.

### Changed

- **Anonymous visitors may ask the typed assistant**, 3 questions an hour, inside their own 30% share of the daily spend cap.
- **The no-sign-up trial allows twice as much**: 10 calls a day and 30 in all.
- **Counts have upper limits.** A request above one gets a 422 that names the count and the limit. The one a large request is most likely to meet: a portfolio Monte Carlo is capped at 1,000,000 simulations times days.
- **Prod keeps one worker always on**, so the first job after a quiet spell no longer waits for a machine to start.
- **The pipeline deploys the alerts and dashboard stacks**, which were deployed by hand.
- **Privacy and terms**: audit records are kept six years, not "indefinitely"; the pages say whom we write to first and why.

### Fixed

- **A cache that hangs no longer stalls the API.** With the same hung cache a cheap call went from 45 s to 0.5 s.
- **Occasional 502s on idle connections, and tasks replaced while still starting.**
- **CloudWatch alarms can publish to the alerts topic again.**
- **A worker runs the commit its stage deployed**, not whatever the default branch holds when it starts.
- **An invalid question to the assistant no longer uses up one of the visitor's questions.**
- **The CDK versions are pinned**, and the synth check in CI can fail.

### Known issues

- A P&L attribution correlation or ratio that is exactly a limit (0.80, for example) can be placed in the worse zone by the last binary digit.
- The default IRRBB shock sizes are the 2016 US dollar row of BCBS d368. Send `parallel_bps`, `short_bps` and `long_bps` for the sizes in force since 1 January 2026 (BCBS d578).

Full changelog: https://github.com/fibtecltd/pyvar/blob/master/CHANGELOG.md
