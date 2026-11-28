#!/usr/bin/env python3
"""Render only completed, audited session jobs; retain missing/unmatched cases."""
import argparse
import csv
import json
from pathlib import Path
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from build import sha
from session import TARGETS, active_datasets, verified_completion


def cdf_points(quality, normalized):
    x, y, count = [0], [0], 0
    for size, frequency in quality["histogram"]:
        count += frequency
        x.append(size/quality["mean_bytes"] if normalized else size)
        y.append(count/quality["chunks"])
    if count != quality["chunks"]:
        raise ValueError("Histogram does not count all emitted chunks")
    return x, y


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    base, out = args.directory.resolve(), args.out.resolve()
    state = json.loads((base/"status.json").read_text())
    plan = json.loads((base/"plan.json").read_text())
    out.mkdir()
    figures = out/"figures"
    figures.mkdir()
    rows, result_hashes = [], {}
    for job in state["jobs"]:
        if job["id"] not in state["completed"]:
            continue
        directory = base/"jobs"/job["id"]
        complete = verified_completion(directory)
        if complete is None:
            raise ValueError("Status references an incomplete job")
        path = directory/complete["result"]
        result = json.loads(path.read_text())
        audit = json.loads(path.with_name("audit-go-summary.json").read_text())
        if not audit["pass"] or audit["results_sha256"] != sha(path):
            raise ValueError("Result does not match its passing audit")
        result_hashes[job["id"]] = sha(path)
        work_path = path.with_name("work.json")
        work_rows = json.loads(work_path.read_text())["rows"] if work_path.exists() else []
        for record in result["records"]:
            measurements = [w for w in work_rows if w["label"] == record["label"]]
            rows.append(dict(record, dataset=job["dataset"], target=job["target"], group=job["group"],
                             method_id=job["method"]["id"], job_id=job["id"],
                             hash_input_updates=sum(w["hash_input_updates"] for w in measurements) if measurements else None,
                             hash_covered_bytes=sum(w["hash_covered_bytes"] for w in measurements) if measurements else None))
    DATASETS = active_datasets(plan)
    methods = [m["id"] for m in plan["methods"]]
    palette = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    colors = {name: palette[i % len(palette)] for i, name in enumerate(methods)}
    core = [r for r in rows if r["group"] == "core" and r["series"] == "matched-mean"]
    matched = sum(r["mean_match_pass"] for r in core)
    minimum_done = state.get("minimum_completed", 0)
    banner = f"Audited minimum jobs: {minimum_done}/{state['minimum_expected']}; measured-mean matches: {matched}/{len(core)} core rows"
    if plan.get("unavailable_datasets"):
        banner += "\nNot run: " + "; ".join(sorted(plan["unavailable_datasets"]))
    plt.rcParams.update({"font.size": 8, "axes.grid": True, "grid.alpha": .2})
    pdf = PdfPages(figures/"figures.pdf")

    def save(fig, name, main_pdf=True):
        fig.tight_layout(rect=(0, 0, 1, .91))
        for suffix in ("png", "svg"):
            fig.savefig(figures/(name+"."+suffix), dpi=150)
        if main_pdf:
            pdf.savefig(fig)
        plt.close(fig)

    for metric in ("quality", "variance"):
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, dataset in zip(axes.flat, DATASETS):
            for method in methods:
                series = sorted((r for r in core if r["dataset"] == dataset and r["method_id"] == method), key=lambda r: r["target"])
                y = lambda r: r["quality"]["saving_fraction" if metric == "quality" else "variance_bytes_squared"]
                passed = [r for r in series if r["mean_match_pass"]]
                failed = [r for r in series if not r["mean_match_pass"]]
                ax.plot([r["quality"]["mean_bytes"] for r in passed], [y(r) for r in passed], "o-", color=colors[method], label=method)
                ax.scatter([r["quality"]["mean_bytes"] for r in failed], [y(r) for r in failed], marker="x", color=colors[method])
            ax.set(xscale="log", xlabel="Observed mean before deduplication (B)", title=dataset,
                   ylabel="Deduplication ratio (1 − unique/input)" if metric == "quality" else "Population size variance (B²)")
            if metric == "variance":
                ax.set_yscale("symlog", linthresh=1)
            ax.legend(fontsize=6)
        fig.suptitle(metric.capitalize()+" across workloads; × means outside ±1% target tolerance\n"+banner)
        save(fig, metric)

    for dataset in DATASETS:
        fig, axes = plt.subplots(2, 4, figsize=(16, 8))
        for ax, target in zip(axes.flat, TARGETS):
            selected = sorted((r for r in core if r["dataset"] == dataset and r["target"] == target and r["config"]["algorithm"] != "fixed"),
                              key=lambda r: methods.index(r["method_id"]))
            if not selected:
                ax.set_axis_off()
                ax.text(.5, .5, f"{target:,} B\nNot measured", ha="center", va="center", transform=ax.transAxes)
                continue
            for i, row in enumerate(selected):
                rates = row["throughput_MB_s"]
                median = statistics.median(rates)
                ax.bar(i, median, yerr=[[median-min(rates)], [max(rates)-median]], capsize=2,
                       color=colors[row["method_id"]], hatch=None if row["mean_match_pass"] else "//", zorder=3)
            ax.set_xticks(range(len(selected)), [r["method_id"] for r in selected], rotation=45, ha="right", fontsize=6)
            ax.set(title=f"Target {target:,} B", ylabel="Resident MB/s", xlabel="Algorithm", ylim=(0, None))
            ax.grid(axis="x", visible=False)
        axes.flat[-1].set_axis_off()
        axes.flat[-1].text(.1, .5, "Median and repeat min–max\nHatching: mean mismatch\nFixed logical rates omitted", transform=axes.flat[-1].transAxes)
        fig.suptitle(f"{dataset}: implementation throughput; identical timing scope\n"+banner)
        save(fig, dataset.lower()+"-throughput")

        # Only normalized CDFs enter the main PDF. Byte axes are supporting
        # exports of the same distributions, not another near-duplicate page.
        for normalized in (True, False):
            fig, axes = plt.subplots(2, 4, figsize=(16, 8))
            for ax, target in zip(axes.flat, TARGETS):
                selected = [r for r in core if r["dataset"] == dataset and r["target"] == target]
                if not selected:
                    ax.set_axis_off()
                    ax.text(.5, .5, f"{target:,} B\nNot measured", ha="center", va="center", transform=ax.transAxes)
                    continue
                for row in selected:
                    x, y = cdf_points(row["quality"], normalized)
                    ax.step(x, y, where="post", color=colors[row["method_id"]], label=row["method_id"],
                            linestyle="-" if row["mean_match_pass"] else "--")
                means = [r["quality"]["mean_bytes"] for r in selected]
                ax.set(title=f"Target {target:,} B\nActual means {min(means):,.1f}–{max(means):,.1f} B",
                       xlabel="Chunk size / observed mean" if normalized else "Chunk size (B)",
                       ylabel="Empirical CDF", ylim=(0, 1.01))
            axes.flat[-1].set_axis_off()
            handles = [plt.Line2D([], [], color=colors[m], label=m) for m in methods]
            handles.append(plt.Line2D([], [], color="gray", linestyle="--", label="Mean mismatch"))
            axes.flat[-1].legend(handles=handles, loc="center", fontsize=8)
            fig.suptitle(f"{dataset}: all emitted chunks, including duplicates and EOF tails\n"+banner)
            save(fig, dataset.lower()+"-cdf-"+("normalized" if normalized else "bytes"), normalized)
    for group in sorted({r["group"] for r in rows if r["group"] != "core"}):
        selected = [r for r in rows if r["group"] == group]
        fig, axes = plt.subplots(3, 4, figsize=(17, 12))
        for column, dataset in enumerate(DATASETS):
            series = sorted((r for r in selected if r["dataset"] == dataset), key=lambda r: (r["target"], r["method_id"], r["label"]))
            for ax, metric in zip(axes[:, column], ("quality", "throughput", "variance")):
                if not series:
                    ax.set_axis_off()
                    continue
                values = [r["quality"]["saving_fraction"] if metric == "quality" else
                          r["quality"]["variance_bytes_squared"] if metric == "variance" else statistics.median(r["throughput_MB_s"]) for r in series]
                for i, (row, value) in enumerate(zip(series, values)):
                    spread = [[value-min(row["throughput_MB_s"])], [max(row["throughput_MB_s"])-value]] if metric == "throughput" else None
                    ax.bar(i, value, yerr=spread, capsize=2, hatch="//" if row.get("mean_match_pass") is False else None)
                ax.set_xticks(range(len(series)), [f"{r['method_id']} {r['target']}B" for r in series], rotation=75, ha="right", fontsize=6)
                ax.set(title=dataset, ylabel="Deduplication ratio (1 − unique/input)" if metric == "quality" else
                       "Population variance (B²)" if metric == "variance" else "Resident MB/s")
        fig.suptitle(group+": explicit configuration comparisons; inspect actual means/gates in CSV\n"+banner)
        save(fig, "diagnostic-"+group)
        pairs = sorted({(r["dataset"], r["target"]) for r in selected})
        fig, axes = plt.subplots((len(pairs)+3)//4, 4, figsize=(17, 4*((len(pairs)+3)//4)), squeeze=False)
        for ax, (dataset, target) in zip(axes.flat, pairs):
            for row in selected:
                if (row["dataset"], row["target"]) != (dataset, target):
                    continue
                x, y = cdf_points(row["quality"], True)
                ax.step(x, y, where="post", label=f"{row['method_id']} {row['label']} (mean {row['quality']['mean_bytes']:.0f} B)",
                        linestyle="--" if row.get("mean_match_pass") is False else "-")
            ax.set(title=f"{dataset} target {target} B", xlabel="Chunk size / observed mean", ylabel="All-chunk CDF", ylim=(0, 1))
            ax.legend(fontsize=5)
        for ax in list(axes.flat)[len(pairs):]:
            ax.set_axis_off()
        fig.suptitle(group+": configuration distribution comparison\n"+banner)
        save(fig, "diagnostic-"+group+"-cdf")
    predictions = [r for r in rows if r["series"] == "paper-prediction"]
    if predictions:
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, dataset in zip(axes.flat, DATASETS):
            series = sorted((r for r in predictions if r["dataset"] == dataset), key=lambda r: r["config"]["n"])
            ax.plot([r["config"]["n"] for r in series], [r["quality"]["mean_bytes"]/r["config"]["n"] for r in series], "o-")
            ax.axhline(1/0.7475979202534114, color="gray", linestyle="--", label="RecMax asymptotic 1.3376…")
            ax.set(title=dataset, xscale="log", xlabel="Untuned minimum n (B)", ylabel="Observed mean / n")
            ax.legend()
        fig.suptitle("Untuned finite-horizon RepMax h=8n; related test, not a RecMax reproduction\n"+banner)
        save(fig, "untuned-mean-prediction")
    pdf.close()
    fields = ["dataset", "group", "target", "method_id", "label", "job_id", "mean_match_pass", "mean_bytes", "chunks",
              "saving_fraction", "variance_bytes_squared", "stddev_bytes", "coefficient_of_variation", "median_MB_s", "min_MB_s", "max_MB_s",
              "hash_input_updates", "hash_covered_bytes", "config"]
    with (out/"all-rows.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            values = {k: row[k] for k in fields if k in row}
            values.update({k: row["quality"][k] for k in fields if k in row["quality"]})
            rates = row["throughput_MB_s"]
            values.update(median_MB_s=statistics.median(rates), min_MB_s=min(rates), max_MB_s=max(rates), config=json.dumps(row["config"], sort_keys=True))
            writer.writerow(values)
    scope = []
    if (base/"datasets.json").exists():
        for name, data in json.loads((base/"datasets.json").read_text()).items():
            scope.append(f"- {name}: {data['scope']}. Representation: {data['representation']}. "
                         f"Evaluation {sum(e['size_bytes'] for e in data['inputs']):,} bytes; calibration {sum(e['size_bytes'] for e in data['calibration_inputs']):,} bytes.")
    (out/"REPORT.md").write_text("# Calibrated four-workload session\n\n"+banner+"\n\n"
        "[Figures](figures/figures.pdf) · [All configurations and actual means](all-rows.csv)\n\n"
        +"\n".join(scope)+"\n\n"+
        "Only completed jobs with matching independent/Go audits are included. Missing targets remain unmeasured; unmatched means remain visible. "
        "Quality x is input bytes / all emitted chunks before deduplication, as in bundled papers/cdc.pdf Section 6.1/Figure 3. "
        "The dimensionless y definition is 1 − unique chunk bytes/input bytes, following [the pinned benchmark formula](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df995f356546462f516c8783c38ffc2ab19/plotting/eval_dedup.R#L42-L43); it excludes index/storage overhead. "
        "Configuration sweeps use fixed policy families, with separate calibration/evaluation inputs. Native methods retain their declared tables/masks. "
        "Wall-clock speeds describe tested implementations; compiler flags alone do not establish algorithm-only speed claims. "
        "Untimed hash counters count byte submissions including rescans and distinct input positions submitted; they are not abstract policy coverage or total CPU operations. "
        "Main CDF pages use observed-mean-normalized sizes. Byte-valued PNG/SVG counterparts are supporting exports. "
        "The exact input collections and representations are defined by the frozen dataset manifests; dataset category names do not establish paper reproduction.\n")
    (out/"provenance.json").write_text(json.dumps({"report_source_sha256": sha(Path(__file__)), "plan_sha256": sha(base/"plan.json"),
                                                "result_sha256": result_hashes}, indent=2)+"\n")
    print(out/"REPORT.md")


if __name__ == "__main__":
    main()
