# Meeting notes — 2026-11-16

These are experiment requirements and research questions captured during the
meeting. They do not claim that the proposed experiments have been completed.

## Remote follow-up — 2026-11-23

The user confirmed both existing workloads: the six packaged VMDKs and the four
official Linux source-release tars. **A key goal is to reproduce results from
the RepMax paper bundled in this repository**, Ed Schouten's *Content-Defined
Chunking with tight chunk size bounds* (August 2026). Use reference RepMax in
the main native comparison. The frozen remote protocol is in
[REMOTE.md](REMOTE.md); execution status and evidence belong to its run artifacts.
The user subsequently specified a noon host-access deadline. See the explicit
deadline amendment there: the broad sweep is incomplete; prioritize audited
full-workload evidence for both inputs and local artifact retrieval.
Check workload, RecMax versus finite-horizon RepMax, baseline settings,
implementation effort, metrics and timing before labeling any result reproduced
or contrasting. Native reference C++ on EPYC is a separate performance study
from the paper's unrolled Go/M3 Pro throughput experiment.

## Comparison requirements

- Use C++ for new performance measurements, with Go as the correctness oracle.
- Use reference RepMaxCDC in the primary comparison with regular native scalar
  algorithms. Show optimized RepMaxCDC separately as an implementation study.
  Both RepMax versions and the baselines use the same compiler optimization
  setting, currently `-O3`; “optimized RepMax” names the different code, not an
  extra compiler flag. Document SIMD/vectorization, unrolling, LTO and dispatch
  differences rather than claiming equal optimization effort from equal flags.
- Sweep common measured average chunk sizes starting at **512 bytes**, followed
  by 1, 2, 4, 8, 16 and 32 KiB.
  The earlier C++ report used only one 8 KiB target. Audit the observed means
  at every target and retain configurations that fail the matching tolerance.
- Measure population chunk-size variance in bytes squared, standard deviation
  in bytes, coefficient of variation and chunk counts, using all emitted chunks
  before deduplication, including duplicates and EOF tails. Keep exact size
  histograms/moments. Chunk-size variance differs from timing-repeat variance.
- Time mainly chunking: resident next-cut loop after input loading and chunker
  reset. Exclude I/O, buffer movement, SHA-256, dedup indexing and output. State
  that current loop timings include dispatch, cut checks and a boundary digest.
- Always include figures in quantitative experiment reports. Tables and raw
  records support the figures; use observed mean sizes on comparison axes and
  show repeated-run variation for throughput.
- Include empirical chunk-size CDFs at every target alongside the mean and
  variance. Derive them from the retained exact histograms, counting every
  emitted chunk before deduplication, including duplicates and EOF tails.
  Show byte-valued sizes and, for comparisons across targets, sizes normalized
  by the measured mean; keep the primary regular/scalar and optimized RepMax
  implementation comparisons clearly identified.
- For the quality comparison figure, use **average chunk size before
  deduplication** on the x-axis: total input bytes divided by the number of
  all emitted chunks, including duplicate chunks and EOF tails. Do not average
  only the unique retained chunks. Use **deduplication ratio** on the y-axis,
  following the original MaxCDC paper's exact definition and units. Identify
  that paper explicitly before claiming reproduction; do not silently equate
  its ratio with the current pilot's saving fraction `1 - unique/input`.
- Compare future experiments against the original paper. Align workload,
  representation, parameters, implementation assumptions, timing scope and
  metric definitions before calling a result a reproduction or contradiction.
  Label each claim reproduced, contrasting, or not directly comparable, with
  evidence. The bundled `papers/cdc.pdf` is the primary algorithm source.

## Feedback for the next CloudLab run — 2026-11-23

Record these requirements for the next reservation; this note does not start a
new run or claim additional completed measurements.

- Cover all four dataset categories used by the paper: CODE (source-release
  tarballs), DEB (Debian VM images), LNX (Linux distribution ISO images), and
  WEB (website snapshots). Four Linux source tars belong to CODE, not LNX.
  Aim to use the paper's actual collections and representations, recording
  pinned versions, full input checksums and any coverage or preprocessing
  differences. Verify download availability before reserving the machine;
  document unavailable collections or substitutions rather than claiming a
  four-dataset reproduction from related smaller inputs. This is a requirement
  for the next run, not authorization to begin new downloads now.
- Vary and calibrate configurations across the evaluation generally, not just
  the CDF plots. Cover the common observed-mean targets of 512 B, 1, 2, 4, 8,
  16 and 32 KiB for each workload. Sweep relevant algorithm parameters,
  including RepMax minimum/horizon and supported baseline size settings;
  identify settings such as normalization separately if varied, preserving
  the meaning of each baseline.
- Calibrate per workload and target, using the planned separate source
  calibration and held-out inputs. Record constructor parameters, observed
  means and tolerance failures for every configuration. Keep matched-mean
  comparisons separate from fixed-minimum horizon diagnostics.
- Carry the configuration sweeps through quality, throughput, size dispersion
  and CDF comparisons. Do not generalize from one mean or one configuration.
- Use algorithms on the x-axis for the throughput bar chart, retaining timing
  spread. This presentation change is already applied to page 3 of the current
  figures PDF.
- Avoid two near-duplicate CDF pages in the main PDF that differ primarily in
  x-axis scale. Use one primary CDF view, preferably mean-normalized for
  cross-target comparisons, with actual observed means available. Retain the
  byte-valued alternative as a separate supporting export rather than another
  main-PDF page. Both representations still derive from exact all-chunk
  histograms, including duplicates and EOF tails.

## Horizon research question

Why does increasing the RepMax horizon yield little additional saving while
potentially costing throughput?

Open question: **What is the optimal horizon?** Define the objective first:
maximum savings, maximum chunking throughput subject to a savings target, or a
useful tradeoff between them. Look for a tradeoff frontier/knee per workload and
measured average chunk size rather than assuming one universal `h/n`. Include
`h=n`, the synchronization threshold, and larger horizons; examine marginal
savings, boundary stability and chunking cost. This is a question for future
experiments, not an optimum established by the current pilot.

The algorithmic explanation to test is that extra lookahead helps unresolved
record-maximum candidate chains. Once local maxima finalize earlier chunks,
farther input cannot change those completed cuts. Most additional lookahead
may therefore leave boundaries unchanged; boundary changes only improve dedup
if they expose reusable content. The optimized port reuses scans/candidates,
so neither scan work nor runtime should be assumed proportional to `h`.

A diagnostic of the already measured 8 KiB pilot, at the **same** minimum
`n=6144`, finds that `h=2*(n-1)` and `h=8*n` share 724 internal boundaries out of
760 and 757 respectively, excluding EOF boundaries. Savings increase by
0.284004 percentage points. This is evidence from six 1 MiB VMDK prefixes,
not a claim about full images or all workloads. Add boundary-overlap and
marginal-saving analysis to later horizon sweeps; actual hashed-byte counters
would be needed to attribute slowdown to additional hashing.

Keep two questions separate: fixed-minimum horizon experiments examine boundary
changes at the same `n`; matched-mean comparisons control granularity but may
change `n`, so differences there cannot be attributed to horizon alone.

## Existing-result interpretation

The pilot measures only the first 1 MiB of each of six packaged, internally
compressed VMDKs. Fixed-size, AE-Max and RAM savings are close on those prefixes;
this is not evidence of equal quality on a versioned backup workload. Preserve
the original report and raw measurements when extending the experiments.
