# Open work after the 2026-11-28/29 CloudLab run

Updated 2026-11-30. **Start here** to pick up the work. This file lists what is
still missing, why, and what is needed to close it. The findings and their
evidence are in [ANALYSIS_2026-11-28.md](ANALYSIS_2026-11-28.md); its "Gaps"
section is the source for the items below. Run scope and corpora are in
[CLOUDLAB_2026-11-28.md](CLOUDLAB_2026-11-28.md). [HANDOFF.md](HANDOFF.md) and
[NEXT_SESSION.md](NEXT_SESSION.md) were written *before* this run. Use them for
the rules, the runbook and the commands, not for current status.

## Current state

- **Run.** 259/259 jobs on CODE, DEB and LNX, plus a separate WEB-only session (57/57). The CloudLab node, amd207, expired on 2026-11-29 and no new reservation was available.
- **Evidence.** It lives in `artifacts/cloudlab-2026-11-28/`, which is gitignored and exists only on the user's machine. It holds raw results, frozen plans (`plan/session-plan.json`, `web/web-plan.json`), manifests, logs and figures. A fresh clone does not have it: ask the user for a copy before doing offline work.
- **Figures.** Rebuild them with:
  `cd cpp-eval && A=artifacts/cloudlab-2026-11-28 && python combined_figures.py $A/results/run $A/web/results --out $A/combined-figures` (needs Matplotlib).

## Items that need a new node

| # | Item | Why it matters | How to rerun |
|---|---|---|---|
| N1 | Ratio, horizon, fixed-minimum-horizon and FastCDC-policy sweeps on LNX and WEB | These sweeps exist only for CODE and DEB at 2 and 8 KiB. The conclusions on r and h rest on two workloads, and the paper's best r differs on LNX (4) and WEB (6). | Copy the frozen plan to a new file. In its `diagnostics` entries, add `"LNX", "WEB"` to `datasets`. Then run `session.py pilot/check/run` as described in NEXT_SESSION.md §"Local preparation and host commands", using **new** output directories. LNX and WEB manifests: `artifacts/cloudlab-2026-11-28/manifests4/prepared/lnx.json` and `web/manifests5/prepared/`. The input bytes must hash to the same values. |
| N2 | Profile the direct-port (reference) RepMax | At 8 KiB it runs at 718–728 MB/s, slower than Ryan's Go (about 925–1040 MB/s) and below the paper's "20–30% slower than FastCDC". Rescans (1.34–1.36 updates per input byte) explain only part of the 2.04–2.06× gap to the optimized version. | Use `perf record`/`perf stat` on `runner-native` for a single `repmax-reference` job at 8 KiB on one prefix, pinned to the same `--cpu`. Compare against the optimized version and against FastCDC. Report the timing scope separately from the main timings. |
| N3 | Bimodal Rabin timings | In all 28 core rows, Rabin's repeats fall into two groups, about 151–165 or 195–213 MB/s, so its median is unstable. | Run more repeats with timestamps, recording frequency and core. Check whether the two groups follow the repeat order or the time each repeat ran. |
| N4 | Hash-covered rates at targets other than 8 KiB | The optimized RepMax counters exist only for the `*-8192-repmax-implementation-both` jobs. | Add implementation jobs at the other targets, using the instrumented build (`build.py --instrumented`). |
| N5 | Optimized-vs-reference boundary equivalence at other targets and horizons | Byte-identical boundaries are verified only at 8 KiB with h = 8n. | Same implementation jobs as N4, then compare the `0.lengths.bin` files (method in ANALYSIS, "Checks made offline"). |
| N6 | Full corpora instead of 320 MiB prefixes | Within a prefix, savings are far smaller than in the paper or Ryan's results (CODE at 2 KiB: 0.136 vs about 0.77), and rankings may differ. | Needs full versioned collections and a dedup index that spans files. The stream-eval index (`docs/stream-eval/`) is limited by RAM, so size the node accordingly. Use Debian package snapshots and historical WEB bytes if they can be obtained. |
| N7 | Run RecMaxCDC | The paper compares RecMax with MaxCDC. Our "RecMax not reproduced" result compares RepMax instead. | Needs a native RecMaxCDC implementation (paper Algorithm 4 or 5), checked against a Go oracle before any timing. |
| N8 | An edited-version workload | The single-byte-modification overhead (CV²) is theoretical only: our runs measure duplication within a prefix, not edits. | Run pairs of a base and an edited version, such as consecutive releases or controlled byte insertions and edits, and measure the new bytes stored for the second version. |

## Items that need data or a person

| # | Item | Needed |
|---|---|---|
| P1 | Reconcile our numbers with Ryan's | Ryan's raw measure-dedup totals (`non_dedup_bytes`, `actual_bytes`) for each run, his exact dataset file list, and confirmation that the hash file spans the whole dataset. Our metric definition matches his; the gap is dedup scope (ANALYSIS, "Against Ryan"). Do not contact Ryan directly; the user handles collaborator contact. |
| P2 | Why AE/RAM approach fixed size on DEB/LNX | Statistics on boundary causes (content-defined cut vs. hitting the max size), from new runs or from DedupBench instrumentation. Offline, the stored length histograms show the tails but not the causes. |
| P3 | Reproduce the paper's CDF deviation (Fig. 4, < 0.8%) | A simulated reference distribution (paper Algorithm 5). The empirical CDFs are already stored. |

## Optional offline work (no node needed)

- Plot the horizon sweep as savings relative to h = 8n, and give the ratio sweep closer views. Data: the existing `horizon` and `max-ratio` rows.
- Decide on DedupBench integration scope once the user has reviewed the evidence (AGENTS.md). Do not start it before then.

## Rules that still apply

AGENTS.md governs. In particular:

- `../dedup-bench` is read-only.
- No datasets, binaries, credentials or host names go into git.
- Supply the SSH destination only at invocation time.
- Use new output directories for reruns, and never overwrite frozen results.
- Compare at matched measured means: show rows outside ±1% but leave them out of conclusions.
- Keep the direct-port (reference) RepMax as the primary comparison and present the optimized version separately.
