#!/usr/bin/env python3
"""Create figures and a paper-comparison report from the fully audited remote matrix."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from build import sha
from evaluate import unpack

PRIMARY = ["repmax-reference-h-n", "repmax-reference-h-sync", "repmax-reference-h-8n",
           "native-ae", "native-ram", "native-fastcdc", "native-rabin", "fixed"]
NAMES = {"repmax-reference-h-n": "RepMax ref h=n", "repmax-reference-h-sync": "RepMax ref h=2(n−1)",
         "repmax-reference-h-8n": "RepMax ref h=8n", "native-ae": "AE-Max", "native-ram": "RAM",
         "native-fastcdc": "FastCDC", "native-rabin": "Rabin", "fixed": "Fixed"}


def heldout(directory, row, inputs):
    seen, histogram = set(), Counter()
    unique, total, chunks = 0, 0, 0
    for i in (2, 3):
        lengths = unpack((directory / row["label"] / f"{i}.lengths.bin").read_bytes())
        histogram.update(lengths)
        total += inputs[i]["size_bytes"]
        chunks += len(lengths)
        with (directory / row["label"] / f"{i}.sha256.txt").open() as source:
            for line in source:
                digest, length = line.strip().split(",")
                key = (digest, int(length))
                if key not in seen:
                    seen.add(key)
                    unique += key[1]
    mean = total/chunks
    variance = sum(count*(size-mean)**2 for size, count in histogram.items())/chunks
    return {"bytes": total, "chunks": chunks, "mean_bytes": mean, "unique_bytes": unique,
            "saving_fraction": 1-unique/total, "variance_bytes_squared": variance,
            "stddev_bytes": math.sqrt(variance), "coefficient_of_variation": math.sqrt(variance)/mean,
            "histogram": sorted(histogram.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    base = args.directory.resolve()
    plan = json.loads((base / "plan.json").read_text())
    figures = base / "figures"
    figures.mkdir(exist_ok=False)
    all_rows, grouped, horizon_analysis, whole_controls = [], defaultdict(list), [], {}
    for workload, target in plan["order"]:
        directory = base / f"{workload}-{target}"
        result = json.loads((directory / "results.json").read_text())
        audit = json.loads((directory / "audit-go-summary.json").read_text())
        if not audit["pass"] or audit["results_sha256"] != sha(directory / "results.json") or not audit["selected_go_cases"]:
            raise RuntimeError("Full-input independent/Go audit missing")
        control = {"input_bytes": sum(e["size_bytes"] for e in result["inputs"]),
                   "unique_bytes": result["whole_file_unique_bytes"],
                   "deduplication_ratio": result["whole_file_saving_fraction"]}
        if workload in whole_controls and control != whole_controls[workload]:
            raise RuntimeError("Whole-file control changed across targets")
        whole_controls[workload] = control
        for row in result["records"]:
            row.update(workload=workload, target=target)
            row["heldout_quality"] = heldout(directory, row, result["inputs"]) if workload == "source" else None
            all_rows.append(row)
            grouped[workload].append(row)
        fixed = {r["config"]["horizon_policy"]: r for r in result["records"] if r["series"] == "fixed-minimum"}
        previous, previous_boundaries = None, None
        for policy in plan["horizons"]:
            row = fixed[policy]
            boundaries = []
            for i in range(len(result["inputs"])):
                lengths = unpack((directory / row["label"] / f"{i}.lengths.bin").read_bytes())
                offset, internal = 0, set()
                for length in lengths[:-1]:
                    offset += length
                    internal.add(offset)
                boundaries.append(internal)
            entry = {"workload": workload, "target": target, "policy": policy, "n": row["config"]["n"],
                     "h": row["config"]["h"], "observed_mean": row["quality"]["mean_bytes"],
                     "deduplication_ratio": row["quality"]["saving_fraction"],
                     "median_MB_s": statistics.median(row["throughput_MB_s"]),
                     "internal_boundaries": sum(map(len, boundaries))}
            if previous:
                common = sum(len(a & b) for a, b in zip(previous_boundaries, boundaries))
                union = sum(len(a | b) for a, b in zip(previous_boundaries, boundaries))
                entry.update(previous_policy=previous["policy"], common_internal_boundaries=common,
                             boundary_jaccard=common/union if union else 1,
                             marginal_saving_percentage_points=100*(entry["deduplication_ratio"]-previous["deduplication_ratio"]),
                             throughput_ratio_to_previous=entry["median_MB_s"]/previous["median_MB_s"])
            horizon_analysis.append(entry)
            previous, previous_boundaries = entry, boundaries
    (base / "horizon-analysis.json").write_text(json.dumps(horizon_analysis, indent=2)+"\n")
    (base / "whole-file-controls.json").write_text(json.dumps(whole_controls, indent=2)+"\n")
    heldout_rows = [{"target": r["target"], "label": r["label"], "series": r["series"],
                     "mean_match_pass": abs(r["heldout_quality"]["mean_bytes"]/r["target"]-1) <= plan["mean_tolerance"],
                     "quality": r["heldout_quality"]} for r in grouped["source"]]
    (base / "source-heldout.json").write_text(json.dumps(heldout_rows, indent=2)+"\n")
    fields = ["workload", "target", "label", "series", "n", "h", "chunks", "mean_bytes", "variance_bytes_squared",
              "stddev_bytes", "coefficient_of_variation", "unique_bytes", "saving_fraction", "calibration_match", "match",
              "median_MB_s", "min_MB_s", "max_MB_s", "heldout_mean_bytes", "heldout_ratio", "heldout_match"]
    with (base / "all-rows.csv").open("x", newline="") as output:
        writer = csv.DictWriter(output, fields)
        writer.writeheader()
        for r in all_rows:
            q, h = r["quality"], r["heldout_quality"]
            values = {k: r[k] for k in ("workload", "target", "label", "series")}
            values.update({k: q[k] for k in fields if k in q})
            values.update(n=r["config"]["n"], h=r["config"]["h"], calibration_match=r.get("calibration_mean_match_pass"),
                          match=r.get("mean_match_pass"), median_MB_s=statistics.median(r["throughput_MB_s"]),
                          min_MB_s=min(r["throughput_MB_s"]), max_MB_s=max(r["throughput_MB_s"]),
                          heldout_mean_bytes=h["mean_bytes"] if h else None, heldout_ratio=h["saving_fraction"] if h else None,
                          heldout_match=abs(h["mean_bytes"]/r["target"]-1) <= plan["mean_tolerance"] if h else None)
            writer.writerow(values)
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": .2})
    pdf = PdfPages(figures / "all-figures.pdf")

    def save(fig, name):
        fig.tight_layout(rect=(0, 0, 1, .94) if fig._suptitle else (0, 0, 1, 1))
        fig.savefig(figures / (name+".svg"))
        fig.savefig(figures / (name+".png"), dpi=150)
        pdf.savefig(fig)
        plt.close(fig)

    for workload, rows in grouped.items():
        for metric in ("quality", "throughput", "variance"):
            fig, ax = plt.subplots(figsize=(9, 5))
            for label in PRIMARY:
                series = sorted((r for r in rows if r["label"] == label), key=lambda r: r["quality"]["mean_bytes"])
                if metric == "throughput" and label == "fixed":
                    continue
                passed = [r for r in series if r["mean_match_pass"]]
                failed = [r for r in series if not r["mean_match_pass"]]
                def y(r):
                    return (r["quality"]["saving_fraction"] if metric == "quality" else
                            statistics.median(r["throughput_MB_s"]) if metric == "throughput" else r["quality"]["variance_bytes_squared"])
                x = [r["quality"]["mean_bytes"] for r in passed]
                line, = ax.plot(x, [y(r) for r in passed], "o-", label=NAMES[label], markersize=4)
                if metric == "throughput":
                    ax.errorbar(x, [y(r) for r in passed], yerr=[[y(r)-min(r["throughput_MB_s"]) for r in passed],
                                [max(r["throughput_MB_s"])-y(r) for r in passed]], fmt="none", color=line.get_color(), capsize=2)
                ax.scatter([r["quality"]["mean_bytes"] for r in failed], [y(r) for r in failed], marker="x", color=line.get_color())
            ax.set_xscale("log", base=2)
            if metric == "variance":
                ax.set_yscale("symlog", linthresh=1)
            ax.set(xlabel="Observed mean before deduplication (bytes)",
                   ylabel={"quality": "Deduplication ratio (fraction, 1 − unique/input)", "throughput": "Resident chunking throughput (decimal MB/s)",
                           "variance": "Population chunk-size variance (bytes²)"}[metric],
                   title=f"{workload}: reference RepMax and scalar native baselines\n× = target mean outside ±1%; throughput bars = five-repeat min–max")
            ax.legend(ncol=2, fontsize=8)
            save(fig, workload+"-"+metric)
        if workload == "source":
            fig, ax = plt.subplots(figsize=(9, 5))
            for label in PRIMARY:
                series = [r for r in rows if r["label"] == label]
                passed = [r for r in series if abs(r["heldout_quality"]["mean_bytes"]/r["target"]-1) <= plan["mean_tolerance"]]
                failed = [r for r in series if r not in passed]
                line, = ax.plot([r["heldout_quality"]["mean_bytes"] for r in passed], [r["heldout_quality"]["saving_fraction"] for r in passed], "o-", label=NAMES[label])
                ax.scatter([r["heldout_quality"]["mean_bytes"] for r in failed], [r["heldout_quality"]["saving_fraction"] for r in failed], marker="x", color=line.get_color())
            ax.set_xscale("log", base=2)
            ax.set(xlabel="Held-out observed mean before deduplication (bytes)", ylabel="Deduplication ratio (fraction)",
                   title="Linux .102/.103, frozen parameters, empty starting index\n× = held-out target mean outside ±1%")
            ax.legend(ncol=2, fontsize=8)
            save(fig, "source-heldout-quality")
        for normalized in (False, True):
            fig, axes = plt.subplots(2, 4, figsize=(16, 8))
            for ax, target in zip(axes.flat, plan["targets"]):
                for label in PRIMARY:
                    r = next(r for r in rows if r["target"] == target and r["label"] == label)
                    histogram, mean, chunks = r["quality"]["histogram"], r["quality"]["mean_bytes"], r["quality"]["chunks"]
                    x, y, cumulative = [], [], 0
                    for size, count in histogram:
                        cumulative += count
                        x.append(size/mean if normalized else size)
                        y.append(cumulative/chunks)
                    ax.step([0]+x, [0]+y, where="post", label=NAMES[label])
                ax.set(title=f"Target {target} B", xlabel="Size / measured mean" if normalized else "Chunk size (bytes)", ylabel="Empirical CDF", ylim=(0, 1.01))
            axes.flat[-1].axis("off")
            handles, labels = axes.flat[0].get_legend_handles_labels()
            axes.flat[-1].legend(handles, labels, loc="center", fontsize=9)
            fig.suptitle(f"{workload}: exact all-chunk CDFs, including duplicates and EOF tails", y=.99)
            save(fig, workload+"-cdf-"+("normalized" if normalized else "bytes"))
        fig, axes = plt.subplots(1, 2, figsize=(12, 5))
        for target in plan["targets"]:
            rs = [r for r in rows if r["series"] == "fixed-minimum" and r["target"] == target]
            hs = [r["config"]["h"]/r["config"]["n"] for r in rs]
            axes[0].plot(hs, [r["quality"]["saving_fraction"] for r in rs], "o-", label=f"n={rs[0]['config']['n']}")
            rates = [statistics.median(r["throughput_MB_s"]) for r in rs]
            axes[1].plot(hs[1:], rates[1:], "o-")
        axes[0].set(xlabel="Horizon / fixed minimum", ylabel="Deduplication ratio (fraction)")
        axes[1].set(xlabel="Horizon / fixed minimum (h=0 omitted)", ylabel="Median resident MB/s")
        axes[0].legend(fontsize=8)
        fig.suptitle(workload+": fixed-minimum horizon sweep; observed means vary")
        save(fig, workload+"-horizons")
        fig, ax = plt.subplots(figsize=(8, 4))
        rs = [r for r in rows if r["series"] == "paper-prediction"]
        ax.plot([r["target"] for r in rs], [100*(r["quality"]["mean_bytes"]/(r["config"]["n"]/.7475979202534114)-1) for r in rs], "o-")
        ax.axhline(0, color="gray")
        ax.set_xscale("log", base=2)
        ax.set(xlabel="Target (bytes), used only to select untuned n", ylabel="Mean deviation from n / parking constant (%)",
               title=workload+": paper mean prediction, finite reference RepMax h=8n")
        save(fig, workload+"-paper-mean")
    pdf.close()
    failed = [r for r in all_rows if r["series"] == "matched-mean" and not r["mean_match_pass"]]
    lines = ["# CloudLab reference RepMaxCDC evaluation", "",
             "The goal is to reproduce and assess results in Ed Schouten's *Content-Defined Chunking with tight chunk size bounds* (August 2026), bundled as `papers/cdc.pdf`. This run supplies full-file native measurements on two smaller, related workloads, with explicit limits on paper comparability.", "",
             "[All figures](figures/all-figures.pdf) · [All rows and dispersion](all-rows.csv) · [Frozen protocol](plan.json) · [Machine](environment.json) · [Horizon boundaries](horizon-analysis.json) · [Held-out source metrics](source-heldout.json)", "",
             "## Scope and measurements", "",
             "Six complete packaged, internally compressed VMDKs (2,481,613,312 bytes) and four official uncompressed Linux 6.6.100–103 tars (5,687,787,520 bytes). No raw disk conversion or tar normalization. Boundaries reset per file; exact SHA-256/length dedup index spans each workload in manifest order. Source settings use .100/.101 only; held-out .102/.103 metrics start with an empty index. VM calibration is descriptive on the same corpus.", "",
             "Primary RepMax uses the reference C++ implementation. Native AE-Max, RAM, FastCDC and Rabin use existing DedupBench scalar paths. All use -O3, no LTO, disabled compiler vectorization and common dispatch. FastCDC keeps its native table, normalization 1 and maximum 4× nominal average; these differ from the paper. Optimized RepMax is excluded from this matrix. Exact build commands and source hashes are retained in each result.", "",
             "CPU: AMD EPYC 7302P, 125 GiB RAM, Ubuntu 22.04, GCC 11.4.0; CPU affinity and load snapshots are in environment.json. Each full file is resident before timing; warmup precedes five shuffled repeats. Only next-cut loops, dispatch, bounds checks and a boundary digest are timed. No I/O, buffering, hashing or dedup indexing is timed. Caches/frequency/SMT are not fully controlled. Whole-file, fixed and h=0 controls remain separate from scan-throughput claims.", "",
             "Quality x-axis is input bytes / all emitted chunks before deduplication, including duplicate chunks and EOF tails. Y-axis is the dimensionless deduplication ratio 1 − unique bytes / input bytes. This matches the formula in the paper's pinned cdc-bench source: [eval_dedup.R, lines 42–43](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df9/plotting/eval_dedup.R#L42-L43); the paper Section 6.1/Figure 3 specifies the observed-mean x-axis. SHA-256 replaces that tool's SHA-1; collision effects are assumed absent, and index/storage overhead is excluded.", "",
             f"Matched-mean tolerance is ±1% at each target separately. {len(failed)} evaluation rows fail; they remain in CSV/raw records and appear as × in curves, excluded from matched-mean connecting lines. Held-out gates are audited separately. Variance in B², standard deviation in B, CV and counts include every emitted chunk. Exact histograms generate every CDF; throughput error bars describe timing repeats, not chunk-size variance.", "",
             "## Measured comparison", "",
             "The following rows compare reference RepMax h=8n with the native FastCDC implementation on this host. Quality difference is RepMax minus FastCDC in percentage points; speed ratio is reference RepMax / FastCDC. A FAIL gate prevents a matched-mean conclusion. These are implementation/workload results, not the paper's Go throughput experiment.", ""]
    for workload in ("vmdk", "source"):
        lines += [f"### {workload}", "", "| Target B | RepMax mean B | FastCDC mean B | Both means pass | Quality Δ pp | Median speed ratio |",
                  "| ---: | ---: | ---: | --- | ---: | ---: |"]
        for target in plan["targets"]:
            a, b = [next(r for r in grouped[workload] if r["target"] == target and r["label"] == label)
                    for label in ("repmax-reference-h-8n", "native-fastcdc")]
            gate = "pass" if a["mean_match_pass"] and b["mean_match_pass"] else "FAIL"
            lines.append(f"| {target} | {a['quality']['mean_bytes']:.2f} | {b['quality']['mean_bytes']:.2f} | {gate} | {100*(a['quality']['saving_fraction']-b['quality']['saving_fraction']):+.4f} | {statistics.median(a['throughput_MB_s'])/statistics.median(b['throughput_MB_s']):.4f} |")
        predictions = [r for r in grouped[workload] if r["series"] == "paper-prediction"]
        deviations = [100*(r["quality"]["mean_bytes"]/(r["config"]["n"]/.7475979202534114)-1) for r in predictions]
        lines += ["", f"Untuned h=8n mean deviations from the parking-constant prediction range from {min(deviations):+.4f}% to {max(deviations):+.4f}% on {workload}. This measures finite-horizon behavior on these inputs; selected calibrated means are not used as prediction evidence.", ""]
        control = whole_controls[workload]
        lines += [f"Whole-file deduplication control: {control['deduplication_ratio']:.6f} (fraction), retaining {control['unique_bytes']:,} of {control['input_bytes']:,} input bytes. This control has no matched-size throughput point.", ""]
    lines += ["### Held-out Linux pair, empty index", "",
              "| Target B | RepMax observed mean B | FastCDC observed mean B | Both held-out means pass | Quality Δ pp |",
              "| ---: | ---: | ---: | --- | ---: |"]
    for target in plan["targets"]:
        a, b = [next(r for r in grouped["source"] if r["target"] == target and r["label"] == label)["heldout_quality"]
                for label in ("repmax-reference-h-8n", "native-fastcdc")]
        gate = "pass" if all(abs(q["mean_bytes"]/target-1) <= plan["mean_tolerance"] for q in (a,b)) else "FAIL"
        lines.append(f"| {target} | {a['mean_bytes']:.2f} | {b['mean_bytes']:.2f} | {gate} | {100*(a['saving_fraction']-b['saving_fraction']):+.4f} |")
    lines += ["", "Fixed-minimum horizon overlap and marginal quality/speed are recorded in horizon-analysis.json. These comparisons change observed mean and do not identify a universal optimal horizon or measure hashed-byte cost.", "", "## Figures", ""]
    for workload in ("vmdk", "source"):
        for metric in ("quality", "throughput", "variance", "cdf-bytes", "cdf-normalized", "horizons", "paper-mean"):
            lines += [f"![{workload} {metric}](figures/{workload}-{metric}.png)", ""]
    lines += ["![Held-out source](figures/source-heldout-quality.png)", "", "## Paper comparison", "",
              "| Paper claim / result | This run | Classification |", "| --- | --- | --- |",
              "| RepMax ordinary chunks in [n,2n), EOF handling | Independent full-file bounds, reconstruction and exact Go simple/optimized parity at every selected RepMax setting | Reproduced on tested inputs |",
              "| RecMax mean ≈ n / 0.7475979, Section 4.1; Figure 3 alignment | Untuned reference RepMax h=8n rows and mean-deviation figures; calibrated rows cannot establish this claim | Related finite-horizon test; not directly comparable to infinite RecMax |",
              "| Section 6.1 quality advantage over BSW algorithms | Related source/DEB subset, measured means, four native baselines; different baseline settings and finite horizon | Not directly comparable; curves show measured workload-specific agreements or contrasts |",
              "| Section 6.2 CDF deviation below 0.8% from parking distribution | Exact empirical CDFs retained; no theoretical parking-distribution comparison | Not reproduced by this run |",
              "| Section 6.4 horizon access probability decreases ~10× per n | Fixed-minimum boundary overlap, marginal ratio and runtime; no local-maximum access counters | Not directly comparable; supplementary horizon tradeoff evidence |",
              "| Section 6.6 RepMax 20–30% slower, within 1.5% per hashed byte above 8 KiB | Reference C++, EPYC, native FastCDC norm=1/max=4, different timing; no hashed-byte counters | Not directly comparable to unrolled Go 1.26.5/M3 Pro/CODE norm=2/max=8 |", "",
              "The paper's CODE contains 244 tarballs (~115 GB) and DEB 62 images (~39 GB), whereas this run uses four related kernel releases and six appliances. No full CODE/DEB, LNX or WEB reproduction is claimed. Finite h=8n is not silently equated with RecMaxCDC. No integration decision follows from these results.", "",
              "## Validation and artifacts", "",
              "Remote preflight: 2,933 deterministic/default/seeded/random/real-prefix RepMax cases, all three signed/unsigned/sanitizer builds; 304 native stream comparisons in each build; go test ./... and go vet ./.... Each target's independent audit reconstructs complete boundaries, fingerprints, exact histograms and metrics, timing digests, and Go parity over every full input/selected RepMax setting. Compact Go summaries SHA-256 the exact little-endian length stream and fingerprint CSV; the summary mode was cross-checked against complete oracle output in smoke tests. Supplemental short-read/physical-buffer checks use 1 MiB prefixes, explicitly separate from the full quality and oracle checks.", "",
              "Preserve the entire remote results directory, source bundles/patches, manifests and input checksums. stages.json records exact commands, exit codes, elapsed time and Linux wait4 peak process RSS (not the summed concurrent parent/child footprint); raw boundaries/fingerprints and full timing records remain beside each results.json. Resident timing is separate from those stage runtimes. Failed/partial attempts are retained with distinct directories and do not count as complete results.", ""]
    (base / "REPORT.md").write_text("\n".join(lines))
    (figures / "provenance.json").write_text(json.dumps({"report_source_sha256": sha(Path(__file__)),
        "result_sha256": {f"{w}-{t}": sha(base/f"{w}-{t}/results.json") for w,t in plan["order"]}}, indent=2)+"\n")
    print(base / "REPORT.md")


if __name__ == "__main__":
    main()
