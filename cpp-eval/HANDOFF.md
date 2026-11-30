# CloudLab experiment handoff for another LLM

> **Status 2026-11-30:** the 2026-11-28/29 CloudLab run is complete, and the node has expired. For what remains to do or rerun, start with [OPEN_WORK.md](OPEN_WORK.md); for findings, see [ANALYSIS_2026-11-28.md](ANALYSIS_2026-11-28.md). The text below dates from before that run. It is still valid for the rules and the runbook.

Updated 2026-11-28. This document is the entry point; the experiment has been
prepared locally and **has not been started on a new CloudLab reservation**.

## Start here

Read these in order, then inspect the current working tree before making changes:

1. Root [AGENTS.md](../AGENTS.md): repository, algorithm, evaluation and workflow rules.
2. [NEXT_SESSION.md](NEXT_SESSION.md): full matrix, six-hour budget, resource gates,
   manifest schema, exact preparation/pilot/run/report/collection commands and paper limits.
3. [The plan](preparation/session-plan.json) and [source inventory](preparation/source-inventory.json).
4. [The Ryan source assessment](RYAN_SOURCE.md): the user's latest preference for
   shared collaborator implementation sources, exact revisions, local checks and remaining integration.
5. [INTERPRETATION-NOTES.md](INTERPRETATION-NOTES.md) and the frozen
   [CloudLab report](results/cloudlab-2026-11-23/REPORT.md): what the earlier run established and its limitations.
6. [papers/cdc.pdf](../papers/cdc.pdf): Ed Schouten's *Content-Defined Chunking
   with tight chunk size bounds*, August 2026. Use this as the primary algorithm source.
7. [EXPERIMENTS.md](EXPERIMENTS.md): earlier meeting requirements, figure feedback
   and open horizon/boundary-overlap research questions. Its older pilot statements
   describe their dated evidence; use the later deadline report for completed remote scope.

Relevant commits in this checkout are `2ba6fc6` (experiment tooling) and
`00af232` (runbook/manifests/validation). This handoff and Ryan assessment follow
those commits; use `git log` for their current commit. Source hashes and actual
build metadata identify experiments more precisely than commit names alone.

## Coverage of the recent discussions

This is a task-oriented summary and evidence index, not a verbatim meeting/chat
transcript. It carries forward the substantive instructions and known limitations
from the discussions available in this checkout and conversation:

| Discussion | Context carried forward |
| --- | --- |
| What we did, how, interpretation and key files | Historical scope below; frozen report, source/raw artifacts and code paths linked throughout |
| [n,2n) and 1.3376 validation | Independent implementation checks versus paper proof; untuned finite-horizon test versus calibrated means; theoretical-CDF work still missing |
| Different algorithms' actual means and fairness | Per-workload/target calibration, integer/mask limits, held-out ±1% gates, visible failures and old Linux parameter-transfer confound |
| Tight deadline and meaning of "full workload" | Full files versus full paper collection; full quality versus sampled timings; unfinished seven-target matrix; conservative next-run admission |
| CODE/DEB/LNX/WEB and VMDK origin | Four categories, Kaggle v1 source and packaged VMDK representation, exact manifests, smaller existing subsets and missing LNX/WEB |
| Reports that datasets are no longer downloadable | Availability is unresolved; acquisition-script review does not establish success or permanent unavailability; stage/verify bytes before booking |
| Ryan and Kamal figures | Reference snapshots and provenance limits; neither collaborator is a gold standard; no need to avoid repeating their experiments |
| Figure feedback | Algorithm-x throughput bars/page-3 request, repeat spread, one primary normalized CDF instead of duplicate scale-only pages |
| Vary more than the CDF | Several means, horizons, MaxCDC ratios and FastCDC policies across quality, throughput and dispersion; fixed-n versus matched-mean separation |
| Capture algorithms rather than implementation-version rankings | Shared validated source, full boundary policies, scalar/optimized separation, work counters and explicit timing/optimization limits |
| Next session within approximately six hours | Audited minimum first, selected configuration checks, optional extension, actual-host pilots, immutable deadline and 90-min report/export reserve |
| Ryan's repository for consistency/reproducibility | Pinned patch bundle plus corrected base; successful bounded checks; shared-source integration is still outstanding |
| Prep, commits and transfer to another LLM | Completed local tooling/evidence, explicit blockers, run commands, commits and ignored-data/raw-artifact transfer requirements |

The horizon question is still open: seek a workload/mean-specific quality/cost
tradeoff rather than asserting one universal optimal h. In the fixed-n sweeps,
analyze internal-boundary overlap/stability and marginal deduplication benefit
from retained raw lengths, alongside measured work and timing. EOF cuts should
not dominate overlap. Matched-mean sweeps can change n, so they cannot attribute
all changes to h alone. See EXPERIMENTS.md for the earlier prefix-only diagnostic;
do not promote it to full-workload evidence.

### Quick reconstruction of the earlier remote run

The November 23 noon deadline prevented completion of the planned two-workload,
seven-target experiment. The [frozen report](results/cloudlab-2026-11-23/REPORT.md)
records the achieved scope:

| Workload | Completed quality coverage | Timing coverage and limitations |
| --- | --- | --- |
| Six packaged VMDKs, 2,481,613,312 B | 18 audited rows at target 512 B: six matched-mean RepMax horizons, four native methods, fixed, six fixed-n rows and one untuned prediction row | Full measured files, five repeats; retain mean failures and native-window limitations |
| Four Linux source tars, 5,687,787,520 B | Nine audited configurations frozen from the earlier nominal-8-KiB VMDK-prefix pilot; full-tar quality | No Linux recalibration; five repeats on twelve 4-MiB timing crops, not full-tar timings |

These were full files from two small declared collections, not all four paper
datasets or the full paper CODE/DEB collections. Earlier local prefix pilots
are separate evidence. The remote measurements, auditing and transfer overlapped;
CPU frequency/SMT/cache were uncontrolled. Treat the recorded throughput as
descriptive, not a controlled ranking across panels. Preserve the archived
figures/raw records and apply the new figure requirements to the next report.

## User intent and decisions already made

The main objective is a solid comparison of **algorithms across datasets and
configurations**, plus carefully scoped validation of paper results. The next
CloudLab window is at most approximately six hours. Finish an audited minimum
package conservatively; the full matrix is optional if time allows.

- Cover the paper's four categories: CODE (source-release tars), DEB (Debian VM
  images), LNX (distribution ISOs), WEB (website snapshots). Linux source tars
  are CODE. Full files in a declared subset do not equal the full paper collection.
- Use native C++ for new performance measurements; Go is a correctness oracle.
- Compare at matched **observed** means, not equal constructor arguments.
  Targets are 512 B and 1, 2, 4, 8, 16, 32 KiB. Seek actual equality where feasible;
  discrete parameters/masks can make exact equality unattainable. Retain failures
  and use ±1% held-out gates without silently changing policy families.
- Vary settings throughout quality, timing and distribution studies, not only CDFs.
  Keep matched-mean and fixed-minimum horizons separate; include h=n in both.
- Reference/scalar RepMax is primary. Optimized RepMax is a separate implementation
  study. Same compiler flags do not establish equal implementation effort.
- Ryan and Kamal are references, not gold standards. User now prefers using
  [Ryan's code](https://github.com/ryanwng/dedupbench) to improve consistency and
  reproducibility. Reuse validated common sources; continue independent checks.
- Throughput figures use algorithm names on x, bars and repeat spread. Quality
  plots use actual mean before deduplication on x. Show size variance/stddev/CV
  from every emitted chunk, including duplicate chunks and EOF tails.
- Main PDF has one mean-normalized CDF view per relevant comparison; byte-scale
  versions are supporting exports, not near-duplicate main-PDF pages.
- Keep work reviewable and commit appropriate changes. Preserve old evidence.
  Work in this repository; sibling DedupBench is read-only unless a later task
  explicitly authorizes a different scope. Isolated patched source trees under
  ignored `cpp-eval/artifacts/` are suitable for preparation.

The prior reservation ended on November 23. An old SSH hostname in previous
context is not evidence of a live reservation. This handoff does not start or
reserve a machine. For execution, obtain the current authorized SSH endpoint,
actual timezone-qualified reservation end, and agreed staged dataset access
when they are not already supplied. No new dataset payload downloads were
performed or authorized by the prior preparation-only task. Do not contact
collaborators through messaging/email tools without instructions.

## Exact current state: ready locally versus still required

Local preparation passed (see [record](preparation/local-validation.json)):

- 2,933 RepMax fixtures per build in signed-char, unsigned-char and ASan/UBSan modes.
- 304 native-driver comparisons per build in those modes.
- 14 preparation tests, including MaxCDC versus both Go implementations in all
  three modes, declared native windows, fixed-n jobs, disjoint calibration,
  SQLite caps, timeout cleanup, raw evidence integrity and strict resume identity.
- `go test ./...` and `go vet ./...`.
- 19 audited **synthetic tooling** jobs and report rendering. These are not
  new real-workload or paper results.

The later Ryan assessment separately passed 336 parameter/input cases with
1,344 C++ boundary comparisons against both Go implementations, checking resident
and upstream streaming paths in regular and ASan/UBSan builds. This required
retaining our baseline fixes. See [review record](preparation/ryan-source-review.json).

The existing `session.py` runner still uses this repository's independently
written C++ MaxCDC/RepMax ports. It **does not yet execute Ryan's classes**.
Passing a patched DedupBench path to `build.py` alone will not change that:
`runner.cpp` constructs local `Reference`, `Optimized` and `MaxReference` classes.
Finish explicit shared-source adapter/build/provenance work and validate it
before claiming Ryan's implementations are being measured. Keep the optimized
port separately identified. Do this preparation before the timed reservation.

Current admission fails for these expected reasons:

- No LNX input manifest or payload established.
- No WEB input manifest or payload established.
- No pilot measured on the actual reserved machine for the final plan/data/build.

CODE also raises a scope warning: only one source project. Remaining data work
and actual-host timing estimates are substantive requirements, not completed prep.

### Existing datasets

The manifests under [manifests/next-session](manifests/next-session/) record
verified sizes and SHA-256s and use paths relative to each manifest. On another
machine, stage the same bytes and adjust paths in a new manifest/plan. Files and
many raw artifacts are ignored by git and are **not included in a fresh clone**.

| Category | Existing files / representation | Frozen split in prepared manifests |
| --- | --- | --- |
| CODE | Official uncompressed Linux 6.6.100–.103 release tars under `docs/meeting-eval/data/tars/` | .100/.101 calibration; .102/.103 evaluation |
| DEB | Six existing compressed VMDK members from the Kaggle `sreeharshau/vm-deb-fast25` v1 OVA collection; no raw-disk conversion | First two calibration; other four evaluation |
| LNX | None established locally | Missing |
| WEB | None established locally | Missing |

The old deadline run evaluated all six VMDKs and all four Linux tars. New disjoint
splits start the evaluation dedup index empty and change its scope, so numeric
ratios are not directly interchangeable with that old full-corpus evaluation.

The paper describes 244 CODE tars and 62 DEB images, plus LNX/WEB. The inspected
pinned CODE acquisition script lists 249 releases, LNX contains repeated download
commands/outer-tar packaging, and WEB is a crawl whose bytes can change. The
source inventory is an acquisition-definition review, not proof of availability
or byte-for-byte access to the paper inputs. Resolve collection/representation
differences explicitly. Select subsets before seeing quality results; all
methods must receive the same ordered evaluation files.

## Experiment matrix and deadline behavior

The supplied plan has 316 configuration jobs. Each normally includes bounded
counts-only calibration on separate files, full-file quality, five timing repeats,
independent/Go audit and applicable separate untimed hash-work counting.

1. **84 minimum jobs:** four workloads × seven methods × three targets
   (512 B, 8 KiB, 32 KiB). Methods: RepMax reference h=8n, MaxCDC reference r=2.5,
   scalar native AE-Max/RAM/FastCDC/Rabin, and fixed chunking.
2. Ten predeclared optional configuration checks at 8 KiB on CODE/DEB, including
   h=n, MaxCDC r=1, paper-like FastCDC and fixed-n h=n versus h=8n.
3. Add the other four common means for every dataset/method: 196 core jobs total.
4. Remaining horizon, MaxCDC-ratio, FastCDC-policy, RepMax-implementation and
   untuned-mean diagnostics. Read the plan for exact settings.

`minimum_complete` means the required jobs completed **with audits**. Count held-out
mean matches separately: calibration and job completion do not guarantee that
every method matched every mean. Failed means remain visible and excluded from
matched-mean conclusions. The bounded search is heuristic, not proof of infeasibility.

Use an absolute reservation deadline, at most six hours away. Preserve the final
90 minutes for reporting/collection. Defaults are 30-min setup allowance, 120-sec
complete-job timeout, 96-GiB RAM budget, ≥100-GiB free scratch and 8-GiB per-config
SQLite index cap. Pilot all 28 workload/method combinations at 512 B on the actual
machine; slowest pilot ×2 must fit the timeout, with RSS and artifact-size checks.
The minimum has a 168-min timeout budget; setup + a conservatively budgeted 56-min
pilot + minimum = 254 min before the 270-min admission cutoff.

Admission uses actual remaining time. A failed/timed-out job stops the driver;
earlier audited jobs and failed attempts remain intact. Resume requires unchanged
plan, data, sources and binaries and preserves the original deadline. Complete
markers bind settings/source identity and raw hashes; never reuse a completed
job from another configuration just because the identifier matches.

Native C++ and Go oracle paths still load one file into RAM. Python maps one
input at a time; its quality pass retains a per-file length list and uses SQLite
for exact SHA-256/length dedup keys. This is not arbitrary-size streaming or
end-to-end performance. Pilot the largest files and full audit/index cost.

## Execution sequence for the receiving LLM

Follow the commands in [NEXT_SESSION.md](NEXT_SESSION.md); the sequence is:

1. Inspect `git status`, AGENTS, source/build pins and previous evidence.
2. Resolve the shared Ryan-source adapter route locally; preserve baseline
   correctness fixes and validate exact boundaries, EOF/ties and refill behavior.
   The original old-base sanitizer failure is a reason to retain fixes, not to
   assume Ryan's results used that exact failing setup.
3. Complete/stage four real dataset categories, provenance and checksum manifests,
   with fixed calibration/evaluation selections. Broaden CODE or declare its
   narrow scope. Confirm access before booking; no acquisition in the run budget.
4. Freeze a new plan and source revision. Build ordinary scalar and separate
   instrumented runners. Run Go checks, three-mode conformance, native tests and
   preparation tests; update proof references in the final plan. Evidence paths
   must be new, because outputs are immutable. Old local evidence does not
   validate edited sources. Record the exact base, patch hashes and compiler.
5. On the actual host, inspect CPU/SMT/governor/RAM/scratch, pin an otherwise idle
   physical core, record conditions, and run `session.py pilot` with the final
   plan/data/build. Use identical CPU affinity for pilot/check/run. If admission
   fails, revise/freeze scope and redo required evidence before the main matrix.
6. Run `session.py check`, then `session.py run --deadline ACTUAL_END`. Store the
   process log and keep it alive in a persistent shell. Set the run output to
   `BASE/results` if using the supplied collector. Monitor checkpoints and
   minimum/matched coverage; do not spend the export reserve on new jobs.
7. Generate `session_report.py` output using a prepared Matplotlib environment.
   It includes partial coverage, actual means, quality/variance, algorithm-x
   timing bars with repeat min–max, CDFs, configuration diagnostics and untuned
   prediction plots. Byte-scale CDFs remain supporting PNG/SVG exports.
8. After report generation, collect `results/` and explicitly copy external
   pilot/preflight directories plus the frozen source snapshots/patches/build
   metadata. `collect.py` does not automatically collect those external folders.
   SQLite indexes are rebuildable and excluded from transfer; retain lengths and
   fingerprints. Reverify all completed-marker file hashes after collection and
   compare completed counts/report provenance. Source/input absolute paths in
   old metadata may be remote; marker-relative raw verification needs no dataset.
9. Produce a concise real-run report stating achieved versus planned scope,
   mean-match failures, audit status, datasets, timing scope and paper limits.
   Commit tooling/docs/curated summaries as appropriate; keep datasets, archives,
   binaries, large raw evidence and credentials out of git.

No new host access was exercised during this handoff. SSH destinations and
credentials belong at invocation, not in tracked files. The approved-prefix
state of a previous assistant environment is not a prerequisite for another LLM;
follow the receiving environment's permissions without asking for routine
methodological decisions already recorded here.

## Metrics and claims to preserve

- Quality x = total evaluation input bytes / **all** emitted chunks before
  deduplication. Quality y = dimensionless `1 − unique_chunk_bytes/input_bytes`,
  following [the pinned benchmark formula](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df995f356546462f516c8783c38ffc2ab19/plotting/eval_dedup.R#L42-L43).
  It excludes metadata/index overhead and is not input/unique or saving percent.
- Timing is the resident C++ next-cut loop, including dispatch, bounds checks and
  boundary digest. It excludes file I/O, construction/reset, buffering copies,
  chunk SHA-256, indexing and output. Preserve a common scope for every method.
  Official DedupBench per-cut timers and end-to-end times are separate metrics.
- Fixed and h=0 controls skip byte inspection; logical MB/s is not scan bandwidth.
  Five-repeat min–max is descriptive spread, not a confidence interval. Jobs are
  seed-shuffled; their repetitions are not fully interleaved across algorithms.
- Work counters run in a separate untimed binary, which refuses bench mode.
  They count hash input submissions/rescans and distinct input positions submitted
  to rolling hashes. They are not abstract coverage C or total CPU operations;
  AE/RAM/fixed do not have these hash counters.
- RepMax ordinary lengths are [n,2n), n≥64; empty/short files and EOF reservation
  must retain their specified behavior. Independent size checks plus two-Go/C++
  equality support the implementations; finite tests are not mathematical proof.
- The 1.3376 multiplier is a RecMax asymptotic prediction. Calibration cannot
  validate it. Untuned h=8n real-data rows are a related finite-horizon test,
  not automatically RecMax. A buffer-sized horizon is finite too.
- Direct Algorithm 5/RecMax theoretical-CDF subtraction and the paper's <0.8%
  deviation claim are not implemented by the current harness. Exact empirical
  histograms alone do not reproduce that claim.
- MaxCDC r sweeps relate to §6.3; r=1 can have Go-specified EOF tail behavior
  beyond its nominal maximum. Native FastCDC has different shipped Gear/masks;
  its `paper-fastcdc` profile aligns normalization/bounds only. MAXP is not MaxCDC.
- The paper's unrolled Go/M3 Pro throughput setup differs from native C++/CloudLab.
  Distinguish reproduced, contrasting and not-directly-comparable claims. Full
  category coverage alone is not reproduction of the original collections.

The archived Linux deadline pilot transferred parameters without recalibration,
used sampled timing crops, and capped native lookahead at 4×target. The new policy
uses declared native maxima independently of target. Do not silently mix those
results into new matched-mean or timing rankings. Full explanation and concrete
Rabin/RAM cases are in INTERPRETATION-NOTES.md.

## Important paths

- `cpp-eval/session.py`, `session_report.py`, `prepare_manifest.py`, `collect.py`:
  session orchestration, reporting, data manifests and collection.
- `cpp-eval/evaluate.py`, `policies.py`, `storage.py`, `audit.py`: policy-preserving
  calibration, quality/timing, exact indexing and independent auditing.
- `cpp-eval/build.py`, `runner.cpp`, `repmax.hpp`, `maxcdc.hpp`, `work.hpp`:
  current native build/ports/work counting; `cpp-eval/oracle/main.go`: Go parity.
- `cpp-eval/verify.py`, `test_native.py`, `test_preparation.py`: current preflight.
- `cpp-eval/artifacts/next-session-preflight/`: ignored local validation and
  synthetic report artifacts, when present in the current workspace.
- `cpp-eval/artifacts/ryan-source-review-2026-11-28/`: ignored exact patch,
  isolated original/corrected source trees, checker sources/build commands,
  failing sanitizer log and corrected parity results.
- `cpp-eval/results/cloudlab-2026-11-23/`: frozen curated old real-run evidence;
  large raw mirrors are in ignored `cpp-eval/artifacts/cloudlab-2026-11-23/`.
- `cpp-eval/results/ryan_2026-11-23/`, `kamal_2026-11-23/`: collaborator figure
  snapshots; they do not include reproducible raw runs or complete provenance.
- Root `docs/` contains older Go pilots; keep their timing language separate.

## Copyable instruction to the next LLM

> Work in this go-cdc checkout. Read AGENTS.md and cpp-eval/HANDOFF.md first,
> then follow the linked NEXT_SESSION.md and RYAN_SOURCE.md. Prepare and execute
> the next at-most-six-hour CloudLab comparison using shared, pinned collaborator
> sources with retained correctness fixes, four declared dataset categories,
> calibrated observed means and independent audits. Verify current SSH access,
> reservation end and staged data before execution. Finish the conservative
> minimum package first and reserve 90 minutes for report/export. Inspect actual
> code and readiness evidence; local preparation and collaborator figures are
> not completed CloudLab results or ground truth. Preserve source/data/raw hashes
> and report unmatched means, partial coverage and paper-comparison limits.
