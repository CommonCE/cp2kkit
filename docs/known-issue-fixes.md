# Known issue fixes in 0.5.3

The issues below were reproduced on **0.5.2** (`cee66de`) with synthetic logs and
disposable files and fixed in **0.5.3**. The exchange schema stays at `0.1.0`.
Current releases and planned features are tracked in the [roadmap](roadmap.md).

## Reproduction baseline

Save the following synthetic case as `sample.out` in a temporary directory.
Run `cp2kkit report sample.out --strict` from that directory. On 0.5.2 the
baseline returns exit `0` with status `passed`. Apply each modification
independently.

```text
PROGRAM STARTED AT synthetic
CP2K| version string: synthetic
GLOBAL| Project name sample
GLOBAL| Run type GEO_OPT
OPTIMIZATION STEP: 1
SCF run converged in 5 steps
ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.] -1.0
GEOMETRY OPTIMIZATION COMPLETED
PROGRAM ENDED AT synthetic
```

## P1 — Explicit negative optimization criterion can pass

Insert `OPT| Maximum gradient is converged NO` immediately before the geometry
completion line. Version 0.5.2 records the individual flag as `false` and
returns `passed` with exit `0`. The aggregate remains `null` because other
required flags are absent, and the quality gate only checks for a false
aggregate. See the [parser](../src/cp2kkit/parser.py) and
[quality rules](../src/cp2kkit/quality.py).

**Fix.** The report checks individual printed flags on the last step with
criteria. Aggregate flags remain null until all required flags are observed,
and the report includes the original `NO` line as contradiction evidence.

**Acceptance.** The partial `NO` case yields segment status `failed` and
strict exit `7`. Cover a partial CELL_OPT pressure `NO` as well. Confirm
that an earlier unconverged step followed by a converged step, and a legacy
output without printed criteria, keep their existing judgments.

## P1 — A prose mention can count as program termination

Replace the final line with `No PROGRAM ENDED AT marker was written`.
Version 0.5.2 sets `completed` to `true` and returns strict exit `0`
because it matches the marker anywhere on the line.

**Fix.** The parser matches whole start/end banner lines, with or without the
CP2K star prefix. It accepts the observed numeric timestamp form (optionally
with fractional seconds) and the explicit `synthetic` fixture token.

**Acceptance.** The prose case yields `completed: false` and strict exit
`7`. Test supported termination banners, truncated logs, and restarted or
concatenated segments. Keep the distinction between a printed marker and an
observed process exit status.

## P2 — Project names can be misclassified as fatal diagnostics

Change the project name in the baseline to `error`. Version 0.5.2 reports
`Error/abort diagnostics present` and returns strict exit `7`. The
[parser](../src/cp2kkit/parser.py) records any line with a diagnostic word,
and the [quality rules](../src/cp2kkit/quality.py) search the recorded text
again for fatal words.

**Fix.** Diagnostic headers, not words in settings or message bodies, provide
severity. The parser preserves the original diagnostic header and line number,
including for CP2K's starred `[ABORT]` block header.

**Acceptance.** A project named `error` keeps the baseline verdict. An actual
supported fatal diagnostic, including one in the existing post-termination
regression case, still causes strict exit `7`. Warnings remain visible.

## P2 — Unrelated logs can block directory selection

Place the baseline file beside a `scheduler.log` containing only a line
beginning with `PROGRAM STARTED AT` and a wrapper message. In 0.5.2,
`discover` lists the wrapper as a project and `report DIR --strict`
returns ambiguity exit `3`. Add a separate `.log` containing invalid
UTF-8 and `report DIR --project sample --strict` returns parse exit `4`
before it can select the valid file. See [discovery](../src/cp2kkit/discovery.py).

**Fix.** Directory discovery requires a `CP2K|` or `ENERGY| Total FORCE_EVAL`
record. Explicit project selection skips unreadable candidates with a warning
(Python logging and CLI stderr), without inserting those warnings into the
selected report. `discover` and unqualified selection still fail on read or
decode errors rather than silently treating a partially scanned directory as
complete. Readable conflicts and duplicate matches remain errors.

**Acceptance.** The wrapper is excluded and an unrelated undecodable log
cannot block the explicitly selected valid project. A directly selected damaged
output still produces the appropriate error. Multiple plausible outputs remain
ambiguous, including conflicting project names later in a file. Selection
remains deterministic.

## P2 — Single-file rollback can unlink a replacement

Within [`new_file`](../src/cp2kkit/io.py), replace its target with a different
regular file, then raise an I/O exception from the original write context.
Version 0.5.2 unlinks the replacement because cleanup operates on the pathname
alone. This case concerns the exclusive single-file writer.

**Fix.** The exclusive single-file writer checks path ownership against the
original open inode at rollback, including if the caller already closed its
stream. It preserves replacements present at the check, without claiming an
atomic check-and-unlink operation. Report JSON and generated-input sidecars
remain exclusive.

**Acceptance.** Preserve a replacement supplied by another writer and surface
the original write error. An ordinary failed write still cleans up its own
partial output. Existing targets still cause collision exit `5`.

## Delivery and performance follow-up

- Focused regressions exercise the Python, CLI and TUI behavior with temporary
  files. See the [observation contract](geo-opt-contract.md) and
  [exchange schema](schema.md) for source/evidence and compatibility semantics.
- Track whole-file memory use for discovery and reporting under the existing
  [PERF-1 backlog item](roadmap.md#review-follow-up-backlog). Measure time and
  peak memory on representative logs before choosing a streaming change.
  Preserve full-file hashes and project-name checks when evaluating it.
- Use the [fixture provenance guide](../tests/fixtures/README.md) when adding
  representative evidence. The synthetic cases above establish reproducible
  software behavior. Native-format coverage and scientific validation require
  separate evidence.
