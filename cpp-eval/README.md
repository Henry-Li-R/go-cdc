# Native C++ evaluation

> **Status 2026-11-30:** the open work and reruns are listed in [OPEN_WORK.md](OPEN_WORK.md). The latest findings are in [ANALYSIS_2026-11-28.md](ANALYSIS_2026-11-28.md).

For another LLM taking over, start with [HANDOFF.md](HANDOFF.md), including the
latest [shared collaborator source assessment](RYAN_SOURCE.md).

For the next reservation, use [NEXT_SESSION.md](NEXT_SESSION.md),
[the four-workload plan](preparation/session-plan.json) and `session.py`.
The plan includes bounded, resumable configuration jobs, MaxCDC, fixed policy
calibration, optional SQLite quality indexing, and independent audits. LNX/WEB
inputs and actual-host runtime pilots are still missing; preparation is not a
completed four-workload comparison. See the additional
[historical native-window limitation](INTERPRETATION-NOTES.md) before interpreting
the archived pilot.

The [2026-11-23 remote protocol](REMOTE.md) uses both full existing workloads,
reference RepMax, seven targets, separate source calibration/held-out audits,
six horizons and an untuned paper-mean row. A key goal is reproduction of the
bundled RepMax paper, with explicit comparability limits. `remote.py` runs the
matrix on a prepared host; `report.py` creates figures only from passing full
independent/Go audits. The frozen local pilot below retains its original scope.
The figure generator additionally requires Matplotlib; evaluation and auditing
continue to use Python's standard library.

The [completed CloudLab deadline pilot](results/cloudlab-2026-11-23/REPORT.md)
contains audited full-corpus quality at VMDK target 512 B and frozen nominal
8 KiB Linux settings. The planned seven-target matrix did not finish; Linux
settings were not recalibrated and its timings use recorded samples. Its page 3
throughput chart uses algorithm bars with five-repeat min–max error bars.
Additional configuration sweeps and the revised CDF presentation are recorded
in [the next-run feedback](EXPERIMENTS.md#feedback-for-the-next-cloudlab-run--2026-11-23).

New algorithm performance evaluations run in C++17, the language of the
DedupBench integration target. Go supplies correctness oracles only. Existing
Go pilots under `docs/` remain historical results with their original timing
scopes; do not combine their rates with these measurements.

This is a standalone evaluation harness in this repository. It links the sibling
DedupBench checkout read-only when requested; it does not register RepMaxCDC
there or change its stream driver. See [RESULTS.md](RESULTS.md) for the frozen
8 KiB prefix pilot, validation evidence and implementation limitations.

## Implementations

`repmax.hpp` has two serial implementations:

- `Reference`: independently expressed repeated search, corresponding to the
  Go simple implementation. It recomputes the search for every chunk.
- `Optimized`: a stateful port of the optimized Go implementation, with its
  eight-byte hashing unroll, candidate stack, completed-chunk queue, forced
  cuts and gap recomputation. The uncommon gap path rebuilds a scratch vector
  instead of Go's in-place splice/rotate. Performance is specific to this port.

Both use the exact Go Gear values, wrapping unsigned 64-bit hash arithmetic,
unsigned byte indices, earliest equal maximum, a 64-byte initialization window,
signed offset differences, `2*n+h` lookahead, and the reserved EOF tail. Require
`n >= 64` and `h >= 0`; arithmetic overflow and incomplete lookahead are rejected.
`next()` returns a length and the caller consumes those bytes exactly once.
`reset()` starts a new file; state contains offsets rather than buffer pointers.
Neither C++ implementation ports synchronization or parallel partitioning.

The native build links actual DedupBench AE-Max, RAM, FastCDC and Rabin source
files, using `simd_mode=none`. This is the baseline set in DedupBench's existing
VM runner. Fixed-size chunks and whole-file dedup are separate controls. The
other registered DedupBench methods (Gear, MAXP, CRC, SeqCDC, TTTD) and
RepLexCDC remain candidates for a later expanded study; MAXP is not MaxCDC.
The new `maxcdc.hpp` scalar reference is available as `maxcdc-reference`, tested
against both existing Go MaxCDC implementations. It is included in the new
session plan and not retroactively added to frozen pilot results.

Native FastCDC keeps its shipped Gear table, masks and cut conventions. It is
not expected to reproduce Go FastCDC. These are comparisons of named C++
implementations, not a controlled shared-hash reproduction of every paper.
Algorithm behavior is anchored to the repository's Go source; this port does
not resolve or silently change any paper/implementation discrepancies.

## Build and verify

Run from the repository root. Dependencies: a C++17 compiler, Python 3.10 or
newer (standard library only), and the Go toolchain required by `go.mod` for
oracle generation. Native builds also require the existing DedupBench checkout
and OpenSSL headers/library, as its unchanged common code references hashing.
`CXX` selects the compiler. No downloaded packages or modified dependencies are
needed on the recorded local machine.
The evaluator's optional `--runner PATH` reuses an unsanitized executable and
its adjacent `.build.json`, rejecting mismatched binary or source hashes.

```sh
python3 cpp-eval/build.py
python3 cpp-eval/verify.py \
  --real-manifest cpp-eval/manifests/six-vmdk.json \
  --out cpp-eval/artifacts/conformance
python3 cpp-eval/test_native.py \
  --dedupbench ../dedup-bench \
  --out cpp-eval/artifacts/native-conformance
```

Choose a new output directory for each verification/evaluation run. Generated
inputs, fixtures, binaries and raw artifacts are ignored, not committed. Build
metadata records the exact command, compiler, source hashes, binary hash, Go
commit, and DedupBench commit/status. Preserve complete artifact directories
outside git when transporting a result. A commit alone does not identify an
uncommitted implementation; use the recorded source hashes as well.

`verify.py` saves every JSONL request and response from both Go implementations,
input checksums, exact table values, ordered chunk lengths, chunk SHA-256, and a
little-endian binary fixture stream (`CDC1`; records of `n,h,input length,chunk
count`, 256 table words, chunk lengths, input bytes). It checks seeded/default
tables, empty/short inputs, `n`/`2*n` edges, zeros, constants, periodic/high-bit
data, random cases, horizons including `h=n` and values around `2*(n-1)`, and
optional 1 MiB real-file prefixes. The default deterministic matrix has 2,885
cases before the real-prefix additions.

Both C++ implementations consume each fixture with three physical buffer sizes
(`peek`, `peek+1`, `2*peek+17`), positive short reads (1, 7, or buffer-sized),
and resets across nonempty/empty/nonempty files. Exact boundary equality,
reconstruction, independent size bounds, parameter rejection, and actual
execution of all four optimized control paths are required. Signed-char,
unsigned-char, and ASan/UBSan builds must pass. This is finite testing, not proof
of all-input equivalence or validation of parallel synchronization.

`test_native.py` compares our refill harness with DedupBench's unchanged
`chunk_stream` on 76 files for each of four methods in each of those three
build modes. Its original native stream path is used only for validation.

## Run a small local evaluation

```sh
python3 cpp-eval/evaluate.py \
  --manifest cpp-eval/manifests/six-vmdk.json \
  --dedupbench ../dedup-bench \
  --out cpp-eval/artifacts/vmdk-prefix \
  --machine-note 'record CPU model, RAM, power/load conditions'
python3 cpp-eval/audit.py \
  cpp-eval/artifacts/vmdk-prefix/results.json --go-oracle
```

The default copies exactly the first 1 MiB of each real input into the artifact
directory, hashes those measured bytes, and explicitly labels the result as a
prefix smoke evaluation. It records the full-source manifest hashes but does
not claim to have verified full-source content in prefix mode. It neither
converts nor decompresses packaged VMDKs. Six prefixes are not the six complete
VMs and are not representative evidence of whole-workload dedup quality.

Use `--prefix-bytes 0` for full files and `--reuse-inputs` to avoid copying them.
C++ and Go oracles load one full file; Python quality maps one file and retains
its cut list. Budget RAM for those structures and metadata. The default memory
index is capped at 1,000,000 unique `(SHA256,length)` entries and aborts on
overflow. New runs can select `--index-backend sqlite --max-index-entries 0`
with an explicit `--max-index-bytes` cap. This puts the untimed dedup index on
disk, but does not make native chunking a bounded-memory streaming runner.
Do not use it for files larger than machine memory. The existing Go streaming
runner is preserved but does not supply native C++ performance measurements.

The matrix contains both RepMax implementations at measured-mean settings for
`h=0`, `h=n`, `h=2*(n-1)` and `h=8n`; the four native baselines; conventional
fixed-size chunks; and an additional optimized RepMax sweep with the same `n`
for all four horizons. Whole-file reuse uses the same measured input bytes and
is reported separately. No synthetic workload is used to support quality claims.

The default common observed-mean target is 8,192 bytes, audited within 1% on the
measured corpus. All tuning trials/counts are retained. New runs default to
`--calibration-policy fixed-family`, tuning the nominal scale without changing
bound ratios or normalization. The historical minimum-size refinement for
FastCDC/Rabin is now explicit opt-in with `--calibration-policy minimum-refinement`;
it is excluded from the primary new session plan. Search is
heuristic and may miss a feasible setting. Rows failing the audit are excluded
from matched-mean conclusions. This calibration is descriptive on the same
corpus unless `--calibration-manifest` supplies separate files; the new session
always uses separate files and audits held-out means.
Fixed-minimum sweep rows are reported separately and are not mean matched.

The untimed quality pass saves every chunk length and SHA-256, population size
histograms/variance, standard deviation, coefficient of variation, total and
unique bytes, incremental unique bytes per file,
and exact global dedup savings. Fingerprints use input bytes in manifest order,
reset boundaries per file, and dedup across all measured files. Savings are
`1 - unique chunk bytes / total input bytes`, excluding index/storage overhead.
Reference and optimized quality records must be exactly equal. Per-file
short-read checks also run; RepMax physical buffer changes must preserve cuts.
The independent audit reconstructs metrics from saved lengths/input bytes,
checks the timing matrix and source hashes, and optionally compares every
selected RepMax setting's exact boundaries and fingerprints with both Go paths.

The resident timer covers the C++ next-cut loop, virtual dispatch, output-length
validation and a boundary digest. I/O, physical buffer movement, construction,
reset, fingerprints, dedup indexing and output are outside the timer. Each file
gets an untimed warmup and at least 20 ms cumulative timed iterations per timing
sample, averaged per iteration. Five repeats shuffle case order with a recorded
seed. Every timed count/digest must agree with the untimed complete boundary
list. This differs from DedupBench's per-cut `find_cutpoint` timer; the original
stream driver is not used for throughput here.

Units are decimal MB/s, input bytes divided by loop seconds. Fixed-size and
`h=0` controls inspect few or no bytes: their logical-throughput rates are not
memory bandwidth. Inputs are resident and warmed; OS cache, CPU scheduling,
frequency and thermal state are uncontrolled. Report repeat spread and avoid
using this small local pilot as a stable cross-machine ranking.

## Requirements recorded in the 2026-11-16 meeting

See [the meeting notes](EXPERIMENTS.md). Future comparisons
must sweep common measured-mean targets at 512 B, 1, 2, 4, 8, 16 and 32 KiB,
with reference RepMax in the primary regular/scalar algorithm comparison and optimized RepMax
shown separately. Apply the same `-O3` settings and record implementation-level
differences; a shared language/compiler does not isolate algorithmic speed.

Every target must report chunk count, observed mean, population size variance
(B²), standard deviation (B), and coefficient of variation. Count all emitted
chunks before deduplication, including duplicates and EOF tails. The evaluator
now exposes standard deviation and CV as well as the existing raw variance;
this is separate from timing-repeat variation. New reports must include figures
against observed means, supported by tables and raw distributions.
Include empirical chunk-size CDFs from the exact histograms at every target,
using all emitted chunks (duplicates and EOF tails included). Plot sizes in
bytes and use size divided by measured mean for cross-target comparisons.
For the quality figure, x is average chunk size **before deduplication**:
total input bytes divided by all emitted chunks, including duplicates and EOF
tails. Y is deduplication ratio using the original MaxCDC paper's definition
and units, to be verified against that explicitly identified paper. The pilot's
`saving_fraction = 1 - unique/input` must not be silently relabeled as that
ratio. Mean size among only the unique retained chunks is not the x-axis metric.

Keep the current resident chunking timing scope, with I/O, fingerprints, dedup
indexing and output outside the interval. Investigate diminishing horizon
returns using fixed-minimum boundary overlap and marginal savings/cost, while
keeping those experiments separate from matched-mean algorithm comparisons.
The optimal horizon remains an open question whose objective must be stated.

Compare later measurements with the original paper after aligning workload,
parameters, implementation assumptions and metric/timer definitions. Explicitly
classify each claim as reproduced, contrasting, or not directly comparable.
The original 8 KiB pilot remains frozen; recording this matrix does not claim
the multi-target sweep or a paper reproduction has been completed.

## Reproduce on a remote machine

Keep this source tree and the read-only DedupBench checkout at the recorded
commits/source hashes. Provide a manifest with ordered `inputs` entries
containing `name`, `path`, `size_bytes`, and `sha256`; paths may be rewritten for
the remote host. Preserve the original manifest hash and the rewritten copy.
Use only the user's agreed dataset/SSH access; credentials do not belong here.

Run the verification commands on the destination before timings, then run the
evaluation command with the remote manifest, a new output directory, and actual
machine details. For this small resident protocol, verify the largest file and
index fit RAM before selecting full-file mode. Archive the source files named
by build metadata, manifests, raw output directory, compiler/toolchain versions,
commands and cache/load conditions together. Do not reuse the older Go-only
remote kits for C++ results. Larger bounded-memory evaluation, full-corpus Go
parity, held-out workloads, broader baselines and parallel behavior are later
stages; DedupBench registration remains gated on review of that evidence.
