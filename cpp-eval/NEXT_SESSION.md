# Next CloudLab session: comparison first

> **Status 2026-11-30:** this plan was executed on 2026-11-28/29. The remaining scope is in [OPEN_WORK.md](OPEN_WORK.md). The commands below still apply to a rerun.

This is preparation, not a completed experiment or a new reservation. Use
[the executable plan](preparation/session-plan.json) with `session.py`. Keep the
older [REMOTE.md](REMOTE.md) and its archived results as the earlier protocol.
For transfer to another LLM, start with [HANDOFF.md](HANDOFF.md). The November 28
[Ryan shared-source assessment](RYAN_SOURCE.md) records the user's preference,
verified source composition, baseline fixes and remaining adapter work. The
current runner has not yet switched to Ryan's classes.
Ryan's and Kamal's plots are useful references for questions and presentation;
their implementations, input bytes and timing scopes have not been independently
established, so they are not acceptance criteria or ground truth.

[Local validation record](preparation/local-validation.json): 2,933 RepMax
fixtures in three build modes, 304 native comparisons per mode, 14 preparation
tests, Go tests/vet, and a 19-job audited synthetic report smoke test passed.
These checks do not supply actual-host resource pilots or missing datasets.

## The questions and minimum deliverable

Compare reference RepMaxCDC, reference MaxCDC, scalar native AE-Max, RAM,
FastCDC, Rabin, and fixed chunking on CODE, DEB, LNX and WEB. The primary
questions are quality versus **observed mean before deduplication**, chunk-size
dispersion, and implementation throughput under a common timing scope. Identify
each actual boundary policy; do not turn constructor arguments into an assertion
that the algorithms were compared at the same granularity.

| Priority | Coverage | Configuration jobs |
| --- | --- | ---: |
| Minimum package | All four workloads × seven methods × 512 B, 8 KiB, 32 KiB | 84 |
| Complete common-mean sweep | Add 1, 2, 4, 16 KiB on every workload/method | 112 more; 196 core total |
| Matched-mean horizons | CODE/DEB × 2/8 KiB × h=0,n,2(n−1),4n,8n,16n | 24 |
| Fixed-minimum horizons | Same workload/target selections; fixed n=3×target/4 | 24 |
| MaxCDC ratio | CODE/DEB × 2/8 KiB × max/min=1,1.5,2,2.5,3,4,8,16 | 32 |
| FastCDC policies | CODE/DEB × 2/8 KiB × native and paper-like normalization/bounds | 8 |
| Implementation study | Both RepMax versions, h=8n, 8 KiB, every workload | 4 |
| Untuned prediction | Every workload and target; extra n=round(target×0.7475979) row | 28 |

Total: 316 jobs, with some deliberate reference configurations repeated between
groups. A job includes bounded calibration, full-file quality, five timing
repeats, independent/Go audit and applicable untimed hash-work counters.
**84 completed jobs is a coverage objective, not a promise that 84 means will
match.** Report the number of held-out means passing tolerance separately.
Minimum jobs run first. Next come ten predeclared CODE/DEB 8-KiB checks of
h=n, MaxCDC r=1, paper-like FastCDC, and fixed-n h=n versus h=8n. This gives
configuration questions a chance before filling the other four common means;
the remaining diagnostics follow the core sweep. Stop early
with intact evidence rather than replacing full-file measurements with crops.

## What is ready, and what is still missing

The current manifests were made by verifying existing file sizes and SHA-256s:

| Category | Current preparation | Remaining work |
| --- | --- | --- |
| CODE | Four official uncompressed Linux tars; .100/.101 calibration (2,843,801,600 B), .102/.103 evaluation (2,843,985,920 B) | Add GCC, Emacs, GDB or obtain the actual paper collection; Linux alone is narrow CODE, not LNX |
| DEB | Six existing packaged VMDKs; first two calibration (669,280,768 B), last four evaluation (1,812,332,544 B) | Prefer the full 62-image collection or declare a fixed subset; preserve compressed VMDK representation |
| LNX | No local manifest/payload established | Acquire/identify checksum-pinned distribution ISO inputs and resolve outer-tar versus individual-ISO representation |
| WEB | No local manifest/payload established | Obtain a frozen website-snapshot bundle, preferably from its producer; document any reconstruction |

`session.py check` intentionally refuses admission with missing categories,
stale correctness evidence, insufficient disk/RAM, or missing on-machine pilot
evidence. CODE's single-project coverage is explicitly warned about. These four
names alone never establish reproduction of the paper's actual data.

The checked-in [source inventory](preparation/source-inventory.json) identifies
the pinned benchmark acquisition definitions. It is **not** a successful
download/availability check. Notable gaps:

- The CODE script lists 249 distinct releases (114 GCC, 28 Emacs, 63 GDB,
  44 Linux), whereas the paper reports 244 tarballs. Obtain the experiment's
  actual input manifest; do not guess which five were missing.
- LNX has 56 download commands but 54 distinct URLs and subsequently builds
  an outer tar. Failures and repeated downloads can change both count and bytes.
- WEB crawls January 2024 Wayback snapshots of nytimes.com and resources.
  A new crawl and tar rebuild need not recreate historical content or metadata.
- DEB's Kaggle source is `sreeharshau/vm-deb-fast25`, version 1. The existing
  six are a subset of its 62-image inventory. This does not establish that the
  full dataset remains downloadable today.

Confirm payload access and stage data **before** the reservation. This preparation
did not download new dataset payloads. Any substitution must name the publisher,
versions, representation, selection and known differences. Use a predeclared
bounded subset if the full data cannot fit; label it as such. Do not choose the
subset by deduplication outcomes. All methods must see the same ordered files.

## Calibration and algorithm fidelity

A target mean is a request to make the **actual observed means** as close as
possible. Exact equality is often unattainable: integer boundaries, hash-mask
steps, bounds, ties and EOF handling make the parameter-to-mean mapping discrete
and sometimes discontinuous. Changing an algorithm's cut policy just to force
equality would answer a different question.

The main protocol freezes each policy family, searches only its declared scale
parameter on separate calibration files, and checks evaluation means within
±1%. All trials and failures remain visible. Search is bounded and heuristic;
a miss is not proof that no feasible parameter exists. The held-out mean can
drift even when calibration succeeds. Failed rows are displayed at their actual
means, excluded from matched-mean rankings, and never averaged into passing
groups. On a later run, refine the parameter search or add a separately named
bound/normalization sweep; never silently change policy ratios. For discontinuous
methods, observed-mean quality curves/bracketing points are more informative
than pretending every method attained a common exact mean. Do not interpolate
as though it were a measured result.

Calibration files are separate from evaluation files, and their chunk keys do
not prepopulate the evaluation dedup index. This intentionally changes the
deduplication scope relative to the earlier six-image/four-tar full-corpus pilot.
It also differs from the paper's descriptive adjustment on its evaluation
collection. Do not compare numeric ratios across those scopes as if unchanged.
Preserve version ordering when making a split, and explain that each evaluation
collection begins with an empty index.

Primary policies:

- RepMax reference: same Go Gear table, 64-byte hash window, earliest ties,
  n≥64, h=8n; peek=2n+h; reserved EOF tail. Optimized RepMax is a separate
  implementation study with exact boundary parity required.
- MaxCDC reference: same Gear/window/ties; initial max/min=2.5; peek=n+maximum.
  C++ is checked against both Go implementations. Very small ratios have EOF
  behavior dictated by those implementations, not an invented hard tail cap.
- Native AE-Max: scalar native settings with an explicitly bounded search
  window of 4×nominal. Native RAM: maximum=4×nominal. These are named bounded
  policies; AE's cap is part of the experimental setup.
- Native FastCDC: shipped Gear/masks/cut convention, min=nominal/4,
  max=4×nominal, normalization=1. The separate `paper-fastcdc` profile changes
  max to 8× and normalization to 2; it **does not** align Gear values, top-bit
  masks or every cut convention with the bundled paper.
- Native Rabin: 64-byte window, min=nominal/4, max=4×nominal, native mask.
- Fixed: length calibrated directly; logical throughput skips byte inspection
  and is not a scan-bandwidth measurement.

Native lookahead now follows the declared nominal maximum, rather than
4×the comparison target. Physical read capacity cannot increase that logical
window. See [the old-pilot interpretation amendment](INTERPRETATION-NOTES.md).
No sibling DedupBench source is modified. Instrumentation uses hashed generated
copies under ignored `build/` and rejects changed upstream injection sites.

Record scalar/SIMD mode, disabled auto-vectorization, unrolling, compiler flags,
LTO, tables, dispatch and inlining differences. Equal `-O3` flags alone do not
equalize implementation effort. Common scalar paths, boundary checks and hash
work help interpret algorithm behavior; wall-clock speeds remain measurements
of these implementations on this machine. Paper-aligned BSW/RecMax baselines
and a controlled alternative hash/seed study remain additional work before a
complete algorithm-only or exact-paper comparison can be claimed.

## Six-hour budget and admission

Use the actual reservation end as an absolute deadline. Restarts/resumes cannot
reset the six-hour clock. The defaults are deliberately restrictive:

- First 30 minutes: confirm the already staged environment, hashes, CPU/core,
  source freeze and validation evidence. No dataset acquisition or adapter work.
- Pilot the 28 workload/method combinations at 512 B on the actual machine.
  Each is a real full job with a 120-second timeout. To admit the main run,
  the slowest successful pilot ×2 must fit 120 seconds, and RSS ×2 must fit
  96 GiB. These stress cases are necessary estimates, not guarantees for every
  target or pathological input. Retain their evidence separately.
- The 84-job minimum has a 168-minute worst-case timeout budget. Setup 30 min
  + pilot at its full 56-min timeout allowance + minimum 168 min = 254 min,
  leaving 16 min before the 270-min admission cutoff. Actual admission uses the
  remaining absolute time, not this forecast. Stop if the minimum no longer fits.
- Run the ten early configuration checks, then fill other means and remaining
  diagnostics only with remaining admission time. One
  failed/timed-out job stops the driver and retains earlier passing jobs.
- Final **90 minutes**: inspect status and matched-mean coverage, generate figures,
  transfer raw evidence and verify the local copy. This reserve is not used for
  new configuration jobs. Report/export are explicit operator steps below.

Before booking, time the exact workload on a comparable machine if available.
The first actual-host pilot verifies that forecast; it does not grant extra time.
If its gate fails, reduce and freeze the same data subset for every method or
reduce the predeclared minimum package, regenerate the plan and pilot, and
recalculate admission. Never shrink data or loosen mean gates silently mid-run.

The runner admits only if the largest resident file fits a conservative 3× RAM
allowance. C++ and Go oracles still load one full file, and Python quality retains
one file's cut list; Python input mapping and SQLite eliminate the prior
whole-corpus byte dictionary and unbounded in-memory dedup index. SQLite's
8-GiB cap is per configuration; it is untimed and can be slow. RSS is a child
high-water estimate, not a full simultaneous process-tree sum. Pilots, 2× margins,
per-job timeouts and free-space checks remain necessary. Start with ≥100 GiB
free scratch and enough collector space for its recorded export size. Full
paper collections may fail these limits; that is an explicit unresolved scope
constraint, not a reason to claim a prefix run was full-workload evidence.

## Local preparation and host commands

Run from the repository root. The host needs Python ≥3.10, the Go toolchain
required by `go.mod`, a C++17 compiler, OpenSSL development files, and a pinned
read-only DedupBench checkout. Reporting needs Matplotlib. Stage dependencies
before reserving; do not install them as a hidden part of timed experiments.

1. Complete the manifest slots in a **new, frozen** copy of
   `preparation/session-plan.json`. Paths are relative to the plan's directory;
   input paths are relative to their manifest. Existing CODE/DEB manifests are
   templates for the schema and verified local selections; remote paths must
   resolve to the same bytes. `prepare_manifest.py --help` creates disjoint
   manifests from already acquired files without copying/downloading payloads.
   Include `dataset`, `source`, `scope`, `representation`, optional `families`,
   and nonempty `inputs`/`calibration_inputs`, each with name/path/size/SHA-256.
   Freeze archive/member provenance and preprocessing commands as applicable.

2. Build and validate using new evidence directories. The following directory
   names match the supplied plan; on a rerun use new names and update the plan.

   ```sh
   go test ./...
   go vet ./...
   python3 cpp-eval/build.py --dedupbench ../dedup-bench
   python3 cpp-eval/build.py --dedupbench ../dedup-bench --instrumented
   python3 cpp-eval/verify.py --dedupbench ../dedup-bench \
     --real-manifest cpp-eval/manifests/six-vmdk.json \
     --out cpp-eval/artifacts/next-session-preflight/repmax
   python3 cpp-eval/test_native.py --dedupbench ../dedup-bench \
     --out cpp-eval/artifacts/next-session-preflight/native
   python3 cpp-eval/test_preparation.py \
     --runner cpp-eval/build/runner-native \
     --work-runner cpp-eval/build/runner-native-work \
     --out cpp-eval/artifacts/next-session-preflight/preparation-complete.json
   ```

   All three compiler modes are required. The preparation proof covers the
   current Python/session/report source identity as well as both binaries;
   regenerate it after changing code. Preserve source hashes with results even
   when working from a commit. The local proof is not host timing evidence.

3. On Linux, choose an idle physical core after inspecting `lscpu -e`, SMT sibling
   topology and CPU governor. Record frequency/load conditions in an operator
   note. Run every pilot/check/run with the same `--cpu` setting. For example,
   after setting `plan`, `native`, `work`, `pilot_out`, `run_out` and `cpu` to
   absolute prepared paths (set `run_out` to the collector's `BASE/results`):

   ```sh
   python3 cpp-eval/session.py pilot --plan "$plan" --out "$pilot_out" \
     --runner "$native" --work-runner "$work" --dedupbench ../dedup-bench --cpu "$cpu"
   python3 cpp-eval/session.py check --plan "$plan" --out "$run_out" \
     --runner "$native" --work-runner "$work" --pilot "$pilot_out/pilot.json" --cpu "$cpu"
   python3 cpp-eval/session.py run --plan "$plan" --out "$run_out" \
     --runner "$native" --work-runner "$work" --dedupbench ../dedup-bench \
     --pilot "$pilot_out/pilot.json" --cpu "$cpu" --deadline "$reservation_end"
   ```

   `reservation_end` must be the actual ISO-8601 end time with timezone, e.g.
   `2026-12-01T18:00:00+00:00`; the example is not a reservation. Keep the process
   in a persistent shell and save its stdout/stderr in `results/experiment.log`.
   Resume with the identical command plus `--resume`; the saved deadline wins.
   Logs and failed attempts stay intact. A complete marker is written only after
   audit/work parity passes, and resume verifies all retained raw hashes.

4. At the cutoff, generate the report using a prepared Python with Matplotlib:

   ```sh
   python3 cpp-eval/session_report.py "$run_out" --out "$run_out/report"
   ```

   The report shows actual means, all-chunk variance/stddev/CV, throughput spread,
   all-target CDFs and configuration diagnostics. Page 3 is CODE throughput with
   algorithms on x. Only mean-normalized CDFs enter the main PDF; byte-scale
   counterparts are supporting exports. Untuned mean/n is plotted separately.
   All underlying lengths, fingerprints and parameters remain available.
   Quality y is dimensionless `1−unique_chunk_bytes/input_bytes`, as explicitly
   defined in [the pinned benchmark formula](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df995f356546462f516c8783c38ffc2ab19/plotting/eval_dedup.R#L42-L43).
   This is not input/unique or a percentage. The bundled Schouten paper's
   Section 6.1/Figure 3 supplies the observed-mean x-axis and MaxCDC discussion;
   a separate earlier MaxCDC paper has not been identified here.

5. From the collector machine, use the authorized host at invocation only:

   ```sh
   python3 cpp-eval/collect.py --host "$cloudlab_host" --remote-base "$remote_base" \
     --out cpp-eval/artifacts/next-session-collected --once
   ```

   Final collection must happen **after** report generation. SQLite indexes are
   rebuildable and excluded; boundaries/fingerprints are preserved. Copy the
   pilot and correctness directories plus source snapshots/build metadata too;
   the collector's `results/` mirror does not collect external preflight/pilot
   directories automatically. Verify every completed marker's files in the
   received copy (`verified_completion`), compare completed counts and report
   provenance, and retain the source checkout at the recorded hashes. No
   datasets, downloaded archives, generated binaries or credentials enter git.

## Paper claims and remaining gaps

| Claim/question | Prepared test | Interpretation limit |
| --- | --- | --- |
| RepMax [n,2n) | Independent checks on every emitted chunk, short/empty/EOF fixtures, C++/two-Go parity | Finite tests support implementations; mathematical bound comes from the paper; parallel synchronization is not ported |
| Mean ≈1.3376n | Untuned h=8n rows across seven targets/four workloads; mean/n plot | Tests finite-horizon RepMax. Calibrated means cannot validate it. Direct Algorithm 5/RecMax asymptotic and theoretical-CDF reproduction remains unimplemented |
| Quality versus mean, Fig. 3 | Held-out observed-mean curves with actual settings and metric definition | Different corpus, train/test scope and native BSW policies must remain labeled; no exact reproduction claim |
| MaxCDC ratio tradeoff, §6.3 | r=1…16 matched-mean diagnostic, including 2 KiB | Related subsets/frozen policy/search may contrast; paper collection and RecMax comparator are still needed for exact reproduction |
| Horizon benefit/cost | Both fixed-n and matched-mean h sweeps, including h=n | Neither one workload nor one horizon establishes a universal optimum |
| Throughput advantage, §6.6 | Reference scalar comparison plus separate optimized port | Native C++/CloudLab differs from unrolled Go/M3 Pro and paper timing conditions |
| Hash coverage/work | Separate instrumented build; cuts must match timed build | Updates count rescans; covered bytes count positions submitted to rolling hash. Neither equals abstract full-coverage C or total operations; AE/RAM/fixed have no such counter |
| CDF deviation <0.8%, §6.2 | Exact empirical CDFs retained | No Algorithm 5 theoretical subtraction/KS reproduction; do not claim this from visually similar CDFs |

Other limits to state: five repeat min–max bars are descriptive rather than
confidence intervals; configurations are seed-shuffled within target/workload
but repetitions are grouped inside jobs, not fully interleaved across algorithms;
resident timings do not measure I/O or end-to-end dedup; selected held-out splits
can change apparent reuse; one hash table/seed does not establish seed robustness;
full data access/representation and actual host runtime remain unproven. Further
algorithms and SIMD/parallel/end-to-end studies should get separate planned
budgets after this minimum comparison has solid evidence.
