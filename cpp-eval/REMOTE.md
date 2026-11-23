# Remote native evaluation protocol — 2026-11-23

## Access-deadline amendment, 11:36 EST

The user clarified that access ends at **12:00 EST**, with less than 25 minutes
remaining. The broad driver was stopped before it could advance beyond the
first full VMDK target. Its seven-target plan is **incomplete** and must not be
reported as executed. The running VMDK 512 B case is allowed to finish, followed
by its independent full-input Go audit. Raw artifacts are copied locally during
the remaining reservation rather than relying on later host access.

To obtain full quality evidence for both agreed workloads, `deadline.py` runs
nine reference/scalar configurations on the complete four Linux tars. These
settings are frozen from the existing C++ 8 KiB VMDK-prefix pilot, not newly
calibrated on Linux. Record actual means and failures; do not present nominal
settings as a matched common mean. This changes the earlier source-calibration
plan explicitly. Four reference RepMax horizons (0,n,sync,8n), the four native
baselines and conventional fixed-size remain; whole-file is a separate control.

Source timing uses three recorded 4 MiB crops from each tar (start/center/end),
all algorithms on identical crops, each with its own EOF, five shuffled repeats.
Complete quality boundaries and sample timing boundaries/means are distinct.
The independent audit checks sample provenance and reconstructs sample cuts,
then checks every full-source RepMax cut/fingerprint against both Go paths.
The new schema-3 result is separate from the schema-2 VMDK case. No optimized
RepMax performance measurements are substituted to save time.

Deadline quality, audit and transfer work overlaps on the host; any saved timing
is descriptive under those conditions, not a controlled speed ranking. The
reduced report (`deadline_report.py`) includes figures/CDFs, all distributions,
actual mean gates, and explicit paper-comparability limits. It requires both
complete independent/Go audits and does not create a full-matrix completion
marker. The unexecuted matrix and controlled timing work require another
reservation. The original broader protocol below remains for reproducibility.

The goal is to reproduce and assess the results of Ed Schouten's
*Content-Defined Chunking with tight chunk size bounds* (August 2026), using
the bundled `papers/cdc.pdf` as the primary algorithm source. The user selected
both existing workloads and reference RepMaxCDC for the primary comparison.
This protocol records intended measurements; completion requires the raw results
and passing audits, not merely starting the driver.

## Frozen scope

- Six complete packaged `streamOptimized` VMDKs, 2,481,613,312 bytes. Preserve
  original order and representation; no raw-sector conversion. These are
  different appliances, not successive backups.
- Four complete official Linux 6.6.100–103 uncompressed tars, 5,687,787,520
  bytes. Preserve publisher ordering, paths and metadata. Calibrate with .100
  and .101, freeze settings, evaluate full history, and derive .102/.103 with
  an empty dedup index separately. No normalized-tar substitution.
- Common targets: 512 B, 1, 2, 4, 8, 16, 32 KiB. Audit ±1% target tolerance
  independently for calibration, evaluation and the held-out source pair.
  Keep unmatched rows and exclude them from matched-mean connecting curves.
- Main RepMax implementation: native C++ reference, no optimized RepMax timing
  in this matrix. Native AE-Max, RAM, FastCDC and Rabin from unchanged
  DedupBench sources; conventional fixed-size and whole-file controls.
- Matched-mean and fixed-minimum horizons both include `0`, `n`, `2*(n-1)`,
  `4n`, `8n`, `16n`. Fixed minima are `3*target/4`; keep these rows separate
  from mean-matched conclusions. Compute adjacent-horizon internal-boundary
  overlap and marginal quality/throughput changes, excluding EOF boundaries.
- Add an untuned reference `h=8n` row with
  `n=round(target*0.7475979202534114)`. Assess deviation from the paper's
  RecMax asymptotic mean `n/0.7475979202534114`; finite RepMax equivalence is
  tested, not presumed. Calibrated rows cannot establish this prediction.

## Paper alignment

Section 6.1/Figure 3 uses **observed mean before deduplication** on x:
total input bytes divided by all emitted chunks, including duplicate chunks
and EOF tails. The y metric is the dimensionless deduplication ratio
`1 - unique_chunk_bytes / input_bytes`, plotted as a fraction. This formula is
verified in the paper's pinned benchmark, cdc-bench commit `fce34df9`,
[`plotting/eval_dedup.R` lines 42–43](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df9/plotting/eval_dedup.R#L42-L43).
[`scripts/dedup.sh`](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df9/scripts/dedup.sh)
records dataset byte totals and sums distinct fingerprinted chunk sizes. Our
SHA-256/length index uses the same byte metric, assuming no hash collisions;
the original utility fingerprints with SHA-1. No metadata/storage overhead is
included. A saving percentage must be divided by 100 to appear on this axis.

The bundled paper's quality study compares RecMaxCDC with Gear/normalized-Gear
BSW functions. Its CODE has 244 tarballs (~115 GB), DEB has 62 images (~39 GB),
and it also includes LNX and WEB. Four kernels and six VMDKs are related,
smaller workloads. They do not reproduce the full dataset set. Our finite
horizons and native baselines also differ. Identify measured agreements or
contrasts as workload-specific; do not claim a paper contradiction from this
extension alone.

Section 6.6 uses unrolled Go 1.26.5 on an Apple M3 Pro, full CODE, RepMax h=8n
and FastCDC normalization=2/min=0.25×/max=8×. Our reference C++/AMD EPYC/native
FastCDC normalization=1/max=4× and resident-loop timing differ. Its 20–30%
throughput deficit and <1.5% per-hashed-byte deficit are **not directly
comparable** to our main timings. No hashed-byte or local-maximum access
counters are added here, so Sections 6.4–6.5's access/list probabilities and
theoretical parking-CDF deviation are not claimed reproduced. Empirical CDFs
and horizon overlap remain useful evidence for subsequent aligned studies.

## Host, timing and budgets

The provided SSH host is used only for authorized experiment work. Credentials
and private keys remain outside the repository. The isolated run lives under
`/local/repmax-eval`; sources remain in `go-cdc`, with an unchanged sibling
DedupBench snapshot used read-only for native baseline compilation.

Initial inventory: AMD EPYC 7302P (16 cores/32 threads), ~125 GiB RAM, Ubuntu
22.04, GCC 11.4.0; root filesystem initially ~57 GiB free. `/local` is on that
filesystem. No unmounted disk is formatted or partitioned. Source/data bundles
come from the existing local snapshots. Every VMDK and decompressed tar is
checked against its original full-file SHA-256 and byte length. Go 1.27.3 is
installed inside the run directory using official release metadata/checksum.
OpenSSL headers and plotting/PDF tools are installed on the allocated host;
package logs are retained.

All native methods use `-O3`, signed char, no LTO, `simd_mode=none`, and disabled
compiler auto-vectorization. Native bodies are compiled separately; common
virtual dispatch, algorithm-specific dispatch, manual unrolling and hash tables
remain implementation differences. Equal flags do not imply equal optimization
effort. Record exact source hashes and compiler command for every build.

Source inventory: reference RepMax repeatedly scans one Gear byte per loop with
no explicit unroll/candidate cache. Native FastCDC scans one byte per iteration
in two normalized-mask phases, skipping the configured minimum. AE-Max uses
its byte-extremum scalar while loop; RAM uses scalar maximum and cut-search
loops. Rabin slides its table/window fingerprint once per input byte. None of
these selected bodies contains an explicit eight-byte unroll. AE/RAM retain a
SIMD-mode dispatch even when `none` is selected. Native cut methods live in
separate translation units without LTO; reference code is included in the runner
and may receive different inlining/devirtualization. The shared executable and
flags do not remove these differences.

Pin the serial experiment process and its children to CPU 2. Its SMT sibling
is CPU 18; SMT/frequency are not disabled. Retain CPU topology, affinity, load,
frequency-policy availability, toolchains and storage snapshots. No simultaneous
calibration or quality jobs run during timings. Inputs are resident and warmed;
OS page cache and system activity are not fully controlled, and no cold-cache
claim is made.

The C++ timer covers only the resident next-cut loop, dispatch, cut checks and
boundary digest, after loading and resetting the chunker. Exclude I/O, buffer
movement, construction/reset, fingerprinting, indexing and output. One warmup
and at least 20 ms cumulative loops per file/process; five shuffled repeats with
the recorded seed 20261115. Aggregate per-repeat rates from total bytes divided
by summed per-file seconds. Keep fixed/h=0 logical rates outside scan-throughput
claims. Process elapsed time/RSS measure stage resources, not chunking speed.

The resident harness loads a full file; largest source tar ~1.42 GB. Shared,
verified inputs avoid seven copies. The exact Python index is capped at
16,000,000 entries and is not disk-backed. The 512 B phase establishes actual
memory/disk use against this provisional cap and the host budget. A cap failure
or incomplete run has no valid quality result. Keep raw boundaries,
fingerprints, exact histograms and moments, including every emitted chunk.

## Execution and acceptance

On the prepared machine, put compatible Go on PATH, then run from the checkout:

```sh
python3 cpp-eval/remote.py --base /local/repmax-eval --prepare-only
go test ./...
go vet ./...
python3 cpp-eval/verify.py --dedupbench ../dedup-bench \
  --real-manifest /local/repmax-eval/kit/vmdk.json \
  --out /local/repmax-eval/results/repmax-conformance
python3 cpp-eval/test_native.py --dedupbench ../dedup-bench \
  --out /local/repmax-eval/results/native-conformance
python3 -u cpp-eval/remote.py --base /local/repmax-eval
```

Use a new base/results directory to repeat the experiment; preserve prior
attempts. The driver requires completed input/preflight evidence, freezes
`plan.json`, runs each target/workload serially, and aborts on any failed stage.
Inspect `experiment.log`, per-target logs and `stages.json`. A valid completion
has `complete.json`, 14 results, 14 passing independent/full-Go audits and the
report/figures. The seven-target reference matrix has 18 rows per workload and
target: six matched RepMax, four native, fixed, six fixed-minimum and one untuned
paper-prediction row. Whole-file is a separate result.

The 512 B prefix smoke must first pass both complete JSON oracle and compact
summary-oracle audits. For full inputs, compact Go mode SHA-256 hashes the exact
little-endian uint64 length stream and the chunk-fingerprint CSV, checking both
simple/optimized Go implementations. Compare these hashes/counts with C++'s saved
artifacts. This avoids huge oracle JSON while checking every full-file cut and
fingerprint. Independent audits reconstruct metrics and timing digests from raw
data at each target. Supplemental short-read and physical-buffer checks are
limited to 1 MiB prefixes; they are not mislabeled full-file layout tests.

Create quality, variance, mean-deviation, horizon and five-repeat throughput
figures using observed means, plus exact byte-valued and mean-normalized CDFs
at every target. Include held-out quality figures and all-row CSV. Preserve
source bundles/patches, manifests before/after path rewriting, checksums,
command/resource logs, binaries/build metadata, every raw result and audit.
Keep this report separate from the frozen local 8 KiB prefix pilot. No
DedupBench registration or integration decision is part of this run.
