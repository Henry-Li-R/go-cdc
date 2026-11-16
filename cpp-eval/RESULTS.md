# C++ local evaluation, 2026-11-15

Native C++ now supplies the performance measurements; Go supplies boundary and
fingerprint oracles. Both serial RepMaxCDC ports passed the tested Go parity
matrix. This establishes a reproducible local starting point, not an integration
decision or a full-workload performance result.

## Correctness evidence

- 2,933 deterministic cases, including 300 randomized cases and 48 real-prefix
  parameter cases, agree with both original Go implementations. Defaults and
  seeded tables, ties/repetition, high-bit bytes, EOF/size edges, `h=n`, and
  horizons around the synchronization threshold are covered.
- Each C++ case runs with three physical buffer/read layouts and file resets.
  Reconstruction, independent `[n,2*n)` bounds, empty input, parameter overflow,
  and incomplete-lookahead rejection pass. Instrumented paths include 13,545
  queued returns, 25,908 completions, 29,481 forced selections and 2,643 gap
  recomputations per build. Counts include three layouts.
- Signed-char, unsigned-char and ASan/UBSan builds pass. The baseline harness
  also matches unchanged DedupBench `chunk_stream` on 304 cases per build,
  covering AE-Max, RAM, FastCDC and Rabin across 76 files. The final builds each
  pass 34 benchmark checks covering empty/nonempty input for all 17 rows.
- An independent audit passes on all 17 evaluation rows and all five timing
  repeats. It reconstructs metrics from raw boundaries/input bytes and checks
  all 48 distinct selected RepMax `(input,n,h)` combinations against both Go
  paths, including exact chunk SHA-256. Reference/optimized C++ quality records
  are equal, including every saved boundary and fingerprint checksum.
- `go test ./...` and `go vet ./...` passed with Go 1.27.3. No Go algorithm or
  dependency version changed; no concurrency was introduced.

These are finite serial tests. Synchronization, parallel boundary equality,
full-VMDK Go parity and all-input equivalence are not established.

## Measured input and protocol

The input is the first 1,048,576 bytes of each of the six existing packaged
`streamOptimized` VMDKs in the read-only DedupBench manifest: 6,291,456 bytes
total. Prefix checksums and order are retained. Full-source hashes are manifest
references, not newly verified full-file content. These prefixes include headers
and repeated/compressed regions and are not representative full-image samples.
No raw-sector expansion or preprocessing is performed.

The machine was an Apple M3 Pro, Mac15,6, with 18 GiB RAM, macOS arm64. The
compiler was Apple Clang 21.0.0, C++17, `-O3`, signed char, native SIMD disabled,
and auto-vectorization disabled consistently across the shared executable.
DedupBench was clean at `0f9f3bf46e604eb7c6956f46e73021e0d833f2f1`; the Go
source base was `f3b0cb9`. Exact source hashes identify the uncommitted harness.
The measured harness is now preserved by commit `081dc55`; the historical
commit fields and source hashes in the raw measurements remain unchanged.

Timing covers the resident next-cut loop, common virtual dispatch, bounds checks
and a boundary digest. Construction/reset, I/O, buffer copies, fingerprinting,
dedup indexing and output are excluded. Each file/process receives an untimed
warmup and at least 20 ms cumulative timed iterations; rates average those
iterations. Five shuffled repeats use seed 20261115. OS scheduling, foreground
applications, CPU frequency and cache state were uncontrolled. The large repeat
spread is retained; this pilot does not support a stable competitive ranking.

The native baselines use their existing scalar loops; their SIMD paths and
compiler auto-vectorization were disabled. RepMax's stateful port retains its
manual unrolling and candidate reuse. Both RepMax ports use the same `-O3`
settings. Native bodies are compiled separately without LTO and their adapter
adds a virtual call. Consequently, the speed table compares these particular
implementations rather than isolating algorithmic performance. Future regular
comparisons use reference RepMax as the primary row, with its optimized port
reported separately.

All 13 rows in the measured-mean series pass the declared 1% tolerance around
8,192 bytes. Calibration uses the same measured prefixes and is descriptive,
not held-out validation. A separate four-row sweep holds `n=6144` fixed and
includes `h=n`; its means differ and are not used for matched-mean claims.

## Pilot observations

| C++ implementation | Measured mean B | Saving % | Median MB/s | Repeat min–max MB/s |
| --- | ---: | ---: | ---: | ---: |
| RepMax optimized, h=n | 8,160.12 | 40.860 | 2,302.90 | 1,782.72–2,696.30 |
| RepMax reference, h=n | 8,160.12 | 40.860 | 1,572.68 | 1,456.51–1,658.83 |
| RepMax optimized, h=2(n−1) | 8,192.00 | 42.924 | 1,481.69 | 1,109.80–1,867.83 |
| RepMax reference, h=2(n−1) | 8,192.00 | 42.924 | 700.01 | 623.94–803.17 |
| RepMax optimized, h=8n | 8,170.72 | 43.229 | 1,635.45 | 1,126.63–2,065.93 |
| RepMax reference, h=8n | 8,170.72 | 43.229 | 770.20 | 258.16–791.47 |
| Native AE-Max | 8,181.35 | 25.674 | 1,578.85 | 1,517.84–1,673.75 |
| Native RAM | 8,192.00 | 23.946 | 1,215.91 | 1,101.42–1,231.76 |
| Native FastCDC | 8,213.39 | 40.708 | 1,289.19 | 570.85–1,352.11 |
| Native Rabin | 8,192.00 | 41.519 | 130.02 | 33.53–138.44 |

The reference and optimized RepMax ports produce identical cuts at identical
settings but have different measured costs, making the implementation effect
visible without changing the boundary policy. The reference is not a competitive
optimized baseline. The optimized gap path uses a scratch vector in place of
Go's in-place splice/rotate, so this is still a particular implementation.

On these prefixes, `h=8n` retains fewer unique chunk bytes than `h=n`, while
its optimized median throughput is lower. Relative to the native methods, the
results describe both algorithm policy and implementation choices: notably,
native FastCDC retains its own Gear table/masks/cut convention. No Go/C++ speed
ratio is inferred and no paper performance claim is tested by this pilot.

The `h=0` ports and conventional fixed-size control all have mean 8,192 bytes
and saving 23.958% here. Their very high logical throughput is retained in the
raw table, but they inspect few or no bytes; those rates are not memory-scan
bandwidth. Whole-file reuse across these distinct prefixes is 0%. Savings mean
`1 - unique chunk bytes / input bytes`, excluding storage/index overhead.

Selected RepMax minima are 8,192 (`h=0`), 5,641 (`h=n`), 6,135
(`h=2(n−1)`), and 6,127 (`h=8n`). Native AE average/window are 8,225/7,969;
RAM average/window/maximum are 8,068/7,812/32,272. FastCDC minimum/average/maximum
are 1,026/5,794/23,176 with normalization 1. Rabin uses 3,401/16,384/65,536
and a 64-byte window. Native logical windows remain 32,768 bytes, including
their effective cap on available bytes. Full configurations are in the raw JSON.

## Artifacts and reproduction

The source, commands and protocol are in [README.md](README.md). The reviewable
snapshot under `results/local-2026-11-15/` retains the complete result JSON,
calibration history, build/verification summaries and independent audit.
The raw local directory is `cpp-eval/artifacts/vmdk-prefix-final/`, with
per-file lengths, fingerprints, copied input prefixes, table bytes and selected
Go oracles. Generated inputs/binaries remain ignored; preserve those artifact
directories when transporting evidence.

Earlier attempts remain under `cpp-eval/artifacts/`: the first oracle attempt
was blocked by Go cache permissions; `vmdk-prefix-v1` was interrupted during
calibration to exclude invalid tiny FastCDC mask settings. `vmdk-prefix-v2`
completed with FastCDC/Rabin outside tolerance and shorter timer samples; `v3`
completed after minimum refinement and longer samples. The final source also
handles empty benchmark files without repeatedly constructing native objects
for a meaningless timing sample. These older attempts are not substituted into
the final table. The audit's float comparison was corrected to tolerate rounding
differences between incremental addition and Python's compensated `sum`;
differences were about one last-place bit and did not change measurements.

Before a full comparison/integration decision: verify full-corpus boundaries,
calibrate on separate real workloads and audit held-out means, run on the agreed
remote machine with recorded load/cache conditions, and select any additional
baselines needed beyond the current native four and controls. DedupBench's
registration, stream reset/lookahead adapter, bounded-memory runner and parallel
partitioning remain separate later work.
