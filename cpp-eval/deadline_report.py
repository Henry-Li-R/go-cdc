#!/usr/bin/env python3
"""Report completed deadline cases without claiming the interrupted full matrix."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from build import sha
from report import PRIMARY, NAMES, heldout
from evaluate import unpack


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--output", type=Path, help="New output directory; defaults to DIRECTORY/deadline-report")
    p.add_argument("--figures-only", action="store_true", help="Render the five figure pages without recomputing report diagnostics")
    args = p.parse_args()
    base = args.directory.resolve()
    cases = [("Full packaged VMDKs, target 512 B", base / "vmdk-512"),
             ("Full Linux tars, frozen nominal 8 KiB settings", base / "source-deadline-8192")]
    reports = []
    for name, path in cases:
        r = json.loads((path / "results.json").read_text())
        a = json.loads((path / "audit-go-summary.json").read_text())
        if not a["pass"] or a["results_sha256"] != sha(path / "results.json"):
            raise RuntimeError("Missing independent full-file/Go audit")
        reports.append((name, path, r, a))
    out = args.output.resolve() if args.output else base / "deadline-report"
    out.mkdir()
    figures = out / "figures"
    figures.mkdir()
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": .2})
    pdf = PdfPages(figures / "figures.pdf")

    def save(fig, name):
        fig.tight_layout(rect=(0,0,1,.94))
        for extension in ("png", "svg"):
            fig.savefig(figures/(name+"."+extension), dpi=150)
        pdf.savefig(fig)
        plt.close(fig)

    for kind in ("quality", "variance", "throughput", "cdf-bytes", "cdf-normalized"):
        fig, axes = plt.subplots(1,2,figsize=(14,5))
        for ax, (title, path, result, audit) in zip(axes, reports):
            rows = {r["label"]: r for r in result["records"]}
            for j,label in enumerate(PRIMARY):
                row, name = rows[label], NAMES[label]
                q = row["quality"]
                if kind == "quality":
                    ax.scatter(q["mean_bytes"], q["saving_fraction"], label=name,
                               marker="o" if row.get("mean_match_pass") else "x", s=45)
                elif kind == "variance":
                    ax.scatter(q["mean_bytes"], q["variance_bytes_squared"], label=name, s=45)
                elif kind == "throughput":
                    if label == "fixed":
                        continue
                    rates = row["throughput_MB_s"]
                    median = statistics.median(rates)
                    ax.bar(j, median, yerr=[[median-min(rates)], [max(rates)-median]],
                           capsize=3, zorder=3)
                    ax.set_xticks(range(len(PRIMARY)-1), [NAMES[l] for l in PRIMARY[:-1]],
                                  rotation=35, ha="right")
                else:
                    x,y,total = [0],[0],0
                    for size,count in q["histogram"]:
                        total += count
                        x.append(size/q["mean_bytes"] if kind.endswith("normalized") else size)
                        y.append(total/q["chunks"])
                    ax.step(x,y,where="post",label=name)
            ax.set_title(title, fontsize=10)
            if kind in ("quality", "variance"):
                ax.set_xlabel("Observed mean before deduplication (bytes)")
                ax.set_ylabel("Deduplication ratio (fraction)" if kind == "quality" else "Population chunk-size variance (bytes²)")
            elif kind == "throughput":
                ax.set_xlabel("Algorithm")
                ax.set_ylabel("Resident MB/s, median and five-repeat min–max")
                ax.set_ylim(bottom=0)
                ax.grid(axis="x", visible=False)
            else:
                ax.set_xlabel("Size / measured mean" if kind.endswith("normalized") else "Chunk size (bytes)")
                ax.set_ylabel("Empirical CDF, all emitted chunks")
                ax.set_ylim(0,1.01)
            if kind != "throughput":
                ax.legend(fontsize=7)
        fig.suptitle("Deadline pilot: workloads/targets and timing inputs differ; no cross-panel speed ranking")
        save(fig,kind)
    pdf.close()
    if args.figures_only:
        print(figures / "figures.pdf")
        return
    fields = ["workload", "target_bytes", "label", "series", "n", "h", "chunks", "mean_bytes",
              "variance_bytes_squared", "stddev_bytes", "coefficient_of_variation", "unique_bytes", "saving_fraction",
              "mean_match_pass", "median_MB_s", "min_MB_s", "max_MB_s"]
    with (out/"all-rows.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream,fields)
        writer.writeheader()
        for title,path,result,audit in reports:
            for r in result["records"]:
                row = {k:r["quality"][k] for k in fields if k in r["quality"]}
                row.update(workload=title,target_bytes=result["target_mean_bytes"],label=r["label"],series=r["series"],
                           n=r["config"]["n"],h=r["config"]["h"],mean_match_pass=r.get("mean_match_pass"),
                           median_MB_s=statistics.median(r["throughput_MB_s"]),min_MB_s=min(r["throughput_MB_s"]),max_MB_s=max(r["throughput_MB_s"]))
                writer.writerow(row)
    source = reports[1][2]
    heldout_rows = [{"label":r["label"], "quality":heldout(reports[1][1],r,source["inputs"])} for r in source["records"]]
    (out/"source-last-pair.json").write_text(json.dumps(heldout_rows,indent=2)+"\n")
    horizon_rows, previous, previous_sets = [], None, None
    vm_path, vm = reports[0][1], reports[0][2]
    for policy in ("zero", "n", "sync", "4n", "8n", "16n"):
        row = next(r for r in vm["records"] if r["label"] == "repmax-fixed-min-h-"+policy)
        boundaries = []
        for i in range(len(vm["inputs"])):
            offset, internal = 0, set()
            for length in unpack((vm_path/row["label"]/f"{i}.lengths.bin").read_bytes())[:-1]:
                offset += length
                internal.add(offset)
            boundaries.append(internal)
        entry = {"policy":policy,"n":row["config"]["n"],"h":row["config"]["h"],
                 "mean_bytes":row["quality"]["mean_bytes"],"deduplication_ratio":row["quality"]["saving_fraction"],
                 "median_MB_s":statistics.median(row["throughput_MB_s"]),"internal_boundaries":sum(map(len,boundaries))}
        if previous is not None:
            common = sum(len(a & b) for a,b in zip(previous_sets,boundaries))
            union = sum(len(a | b) for a,b in zip(previous_sets,boundaries))
            entry.update(previous_policy=previous["policy"],common_internal_boundaries=common,
                         boundary_jaccard=common/union if union else 1,
                         marginal_ratio_percentage_points=100*(entry["deduplication_ratio"]-previous["deduplication_ratio"]))
        horizon_rows.append(entry)
        previous, previous_sets = entry, boundaries
    (out/"horizon-analysis.json").write_text(json.dumps(horizon_rows,indent=2)+"\n")
    lines = ["# CloudLab deadline pilot — 2026-11-23", "",
             "The goal is to reproduce and assess Ed Schouten's *Content-Defined Chunking with tight chunk size bounds* (August 2026), bundled as papers/cdc.pdf. The machine reservation ends at noon. The planned two-workload, seven-target matrix could not finish; this report covers only the completed, audited cases below.", "",
             "[Figures PDF](figures/figures.pdf) · [Every measured row](all-rows.csv) · [Source last-pair metrics](source-last-pair.json)", "",
             "## Completed scope", "",
             "Both full real datasets are measured: six packaged, internally compressed VMDKs (2,481,613,312 bytes) and four official uncompressed Linux tars (5,687,787,520 bytes). No raw conversion or tar normalization. Chunker resets per file; exact SHA-256/length indexing spans each corpus in manifest order. Counts and size distributions include duplicates and EOF tails.", "",
             "VMDK: completed target 512 B, six matched-mean reference RepMax horizons, four scalar native baselines, fixed control, six separate fixed-minimum rows, and an untuned h=8n paper-mean row. Source: nine configurations frozen from the earlier 8 KiB VMDK-prefix pilot, transferred without tuning to Linux. Source settings are not calibrated on .100/.101 in this deadline protocol. The last-pair statistics use .102/.103 with an empty starting index under the same frozen pilot settings.", "",
             "The primary RepMax implementation is reference C++. All native algorithms use -O3, disabled auto-vectorization, simd_mode=none and no LTO; byte-at-a-time reference/native bodies still differ in dispatch/inlining and scan policy. Optimized RepMax is used only for correctness parity, not timed in these cases. Baselines retain native Gear/masks/cut conventions and FastCDC norm=1/max=4×, different from the paper.", "",
             "Machine: CloudLab AMD EPYC 7302P (16 cores/32 threads), 125 GiB RAM, Ubuntu 22.04, GCC 11.4.0. VMDK measurements/audit use CPU 2; source measurements/audit use CPU 4. Go 1.27.3 supplies correctness oracles only. CPU frequency, SMT and OS cache are not controlled. Full inventory and build commands are preserved in environment.json and raw result build metadata.", "",
             "Quality x = total input bytes / all emitted chunks before deduplication. Y = dimensionless deduplication ratio 1 − unique bytes/input bytes, matching the pinned benchmark [eval_dedup.R lines 42–43](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df9/plotting/eval_dedup.R#L42-L43). Figure 3/Section 6.1 of the paper specifies the observed-mean x-axis. × marks a mean outside ±1% of that case's target; retain these rows and exclude them from matched-mean claims. No seven-target quality curve is claimed.", "",
             "Timing covers resident next-cut loops, dispatch, bounds checks and a boundary digest; excludes I/O, buffer movement, reset/construction, SHA-256, indexing and output. VMDK timings use full files; source timings use 12 recorded 4 MiB crops (start/center/end of every tar), each treated as its own file. Five shuffled repeats follow warmup and at least 20 ms accumulated loops. Source timing boundaries/means differ from full-file quality and are separately retained and independently reconstructed. Deadline work, audits and artifact transfer overlap on the host: timings are descriptive, not a controlled competitive ranking or directly comparable across these panels.", "",
             "## Measurements", ""]
    for title,path,result,audit in reports:
        lines += ["### "+title,"",f"Independent full-file/Go audit passes {audit['rows']} rows, {audit['repeats']} timing repeats and {audit['selected_go_cases']} distinct full-input RepMax parameter cases.","",
                  "| Case | Series | Mean B | Target gate | Count | Variance B² | Std B | CV | Dedup ratio | Median MB/s | Min–max MB/s |",
                  "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for row in result["records"]:
            q,rates = row["quality"],row["throughput_MB_s"]
            gate = "pass" if row.get("mean_match_pass") else "FAIL" if row["series"] in ("matched-mean","frozen-parameters") else "n/a"
            lines.append(f"| {row['label']} | {row['series']} | {q['mean_bytes']:.2f} | {gate} | {q['chunks']} | {q['variance_bytes_squared']:.2f} | {q['stddev_bytes']:.2f} | {q['coefficient_of_variation']:.4f} | {q['saving_fraction']:.6f} | {statistics.median(rates):.2f} | {min(rates):.2f}–{max(rates):.2f} |")
        lines += ["",f"Whole-file control deduplication ratio: {result['whole_file_saving_fraction']:.6f}. Fixed/h=0 logical rates skip most byte inspection and are not scan bandwidth.",""]
    lines += ["## Figures",""]
    for kind in ("quality","variance","throughput","cdf-bytes","cdf-normalized"):
        lines += [f"![{kind}](figures/{kind}.png)",""]
    lines += ["## Fixed-minimum VMDK horizon diagnostic", "", "[Exact boundary overlap and marginal ratios](horizon-analysis.json). All six policies use n=384; observed means differ. EOF boundaries are excluded from overlap. These data describe a quality/cost tradeoff at one minimum, not an optimal universal horizon or a hashed-byte access distribution.", "",
              "| Horizon | Observed mean B | Dedup ratio | Internal-boundary Jaccard vs previous | Marginal ratio pp |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for row in horizon_rows:
        lines.append("| {} | {:.2f} | {:.6f} | {} | {} |".format(row["policy"],row["mean_bytes"],row["deduplication_ratio"],
            "{:.6f}".format(row["boundary_jaccard"]) if "boundary_jaccard" in row else "n/a",
            "{:+.6f}".format(row["marginal_ratio_percentage_points"]) if "marginal_ratio_percentage_points" in row else "n/a"))
    lines += [""]
    lines += ["## Relation to the paper", "",
              "| Claim | Classification and evidence |", "| --- | --- |",
              "| RepMax [n,2n) bounds / EOF behavior | Reproduced on tested full inputs, independently validated with exact Go simple/optimized length/fingerprint parity. |",
              "| Parking-constant mean prediction | VMDK untuned h=8n row tests finite-horizon behavior at one target. Source frozen settings add transfer evidence. This is not an infinite-horizon RecMax proof or a seven-target reproduction. |",
              "| Quality superiority in Section 6.1 | Not directly comparable: paper uses full CODE (244 tarballs), DEB (62 images), LNX/WEB, RecMax and different normalized-Gear baselines; this pilot has smaller related workloads and limited common means. |",
              "| Theoretical CDF deviation <0.8% | Not reproduced: empirical CDFs are retained, but no theoretical parking-distribution subtraction is performed. |",
              "| Section 6.4 horizon access probabilities | Not reproduced: no access counters; VMDK fixed-minimum rows support a separate boundary/quality tradeoff study. No optimal horizon is established. |",
              "| Section 6.6 speed / per-hashed-byte comparison | Not directly comparable: reference C++/EPYC, deadline interference, native FastCDC settings and sampled source timing differ from unrolled Go 1.26.5/M3 Pro/CODE. No hashed-byte counts. |", "",
              "The remaining common targets, separate source calibration, broader horizon studies, and controlled repeat runs require another reservation. The original frozen local prefix pilot is preserved. No DedupBench integration decision is implied.", "",
              "Raw results, manifests, source bundles/patches, exact histograms, lengths, fingerprints, commands, build/toolchain metadata and audits are retained beside this report's parent directory. The stopped broad driver does not have a full-matrix complete.json; do not treat its partial plan as completed. Preflight passed 2,933 RepMax cases and 304 native stream cases per signed/unsigned/sanitizer build, plus Go tests/vet. Source deadline protocol and exact crop identities are in source-deadline-8192/protocol.json and results.json.", ""]
    (out/"REPORT.md").write_text("\n".join(lines))
    (out/"provenance.json").write_text(json.dumps({"report_source_sha256":sha(Path(__file__)),
        "results":{str(path.name):sha(path/"results.json") for _,path,_,_ in reports}},indent=2)+"\n")
    print(out/"REPORT.md")


if __name__ == "__main__":
    main()
