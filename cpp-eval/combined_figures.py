#!/usr/bin/env python3
"""Combined four-workload figures from one or more audited session run directories.

Reads completed, audited jobs exactly as session_report.py does, merges the runs
(for example the CODE/DEB/LNX run and the WEB-only run) and draws paper-style
comparison figures. Observed means (all emitted chunks before deduplication) are
always the x axis; rows outside the +/-1% target tolerance are drawn as crosses.
"""
import argparse
import json
from pathlib import Path
import math
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from build import sha
from session import verified_completion

DATASETS = ("CODE", "DEB", "LNX", "WEB")
CORE = ("repmax-h8", "maxcdc-r2p5", "fastcdc", "ram", "ae", "rabin")
LABEL = {"repmax-h8": "RepMaxCDC (reference, h=8n)", "maxcdc-r2p5": "MaxCDC (r=2.5)", "fastcdc": "FastCDC (native)",
         "ram": "RAM", "ae": "AE", "rabin": "Rabin", "fixed": "Fixed-size"}
COLOR = dict(zip(CORE, plt.rcParams["axes.prop_cycle"].by_key()["color"]))
STYLE = {"repmax-h8": "-", "maxcdc-r2p5": "-"}


def load(directory):
    base = directory.resolve()
    state = json.loads((base/"status.json").read_text())
    rows = []
    for job in state["jobs"]:
        if job["id"] not in state["completed"]:
            continue
        d = base/"jobs"/job["id"]
        complete = verified_completion(d)
        if complete is None:
            raise ValueError("Incomplete job "+job["id"])
        path = d/complete["result"]
        audit = json.loads(path.with_name("audit-go-summary.json").read_text())
        if not audit["pass"] or audit["results_sha256"] != sha(path):
            raise ValueError("Result does not match its passing audit")
        work_path = path.with_name("work.json")
        work = json.loads(work_path.read_text())["rows"] if work_path.exists() else []
        for record in json.loads(path.read_text())["records"]:
            w = [x for x in work if x["label"] == record["label"]]
            rows.append(dict(record, dataset=job["dataset"], target=job["target"], group=job["group"], method_id=job["method"]["id"],
                             updates=sum(x["hash_input_updates"] for x in w) if w else None,
                             covered=sum(x["hash_covered_bytes"] for x in w) if w else None))
    return rows


def cdf(quality, normalized):
    x, y, count = [0], [0], 0
    for size, freq in quality["histogram"]:
        count += freq
        x.append(size/quality["mean_bytes"] if normalized else size)
        y.append(count/quality["chunks"])
    return x, y


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    rows = [r for d in args.directories for r in load(d)]
    core = [r for r in rows if r["group"] == "core" and r["series"] == "matched-mean" and r["method_id"] in CORE]
    plt.rcParams.update({"font.size": 8, "axes.grid": True, "grid.alpha": .2})
    pdf = PdfPages(args.out/"combined-figures.pdf")
    scope = "Preliminary results on 320 MiB workload prefixes; not directly comparable with full-dataset results."
    MARK = " ● within ±1% of target mean; × outside ±1%."
    TICKS = [512, 1024, 2048, 4096, 8192, 16384, 32768]
    TICKLAB = ["512 B", "1 KiB", "2 KiB", "4 KiB", "8 KiB", "16 KiB", "32 KiB"]

    def size_axis(ax):
        ax.set_xscale("log", base=2)
        ax.set_xticks(TICKS, TICKLAB, rotation=30)
        ax.minorticks_off()

    def fig_legend(fig, ax):
        handles, labels = ax.get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=min(len(labels), 4), fontsize=8, frameon=False)

    def save(fig, name, title, extra=""):
        fig.suptitle(title+"\n"+scope+extra, fontsize=9)
        fig.tight_layout(rect=(0, .07, 1, .95))
        for suffix in ("png", "svg"):
            fig.savefig(args.out/(name+"."+suffix), dpi=150)
        pdf.savefig(fig)
        plt.close(fig)

    def series(dataset, method):
        return sorted((r for r in core if r["dataset"] == dataset and r["method_id"] == method), key=lambda r: r["target"])

    def lines(ax, dataset, value, methods=CORE):
        for m in methods:
            s = series(dataset, m)
            s = [r for r in s if value(r) is not None]
            if not s:
                continue
            ok = [r for r in s if r["mean_match_pass"]]
            bad = [r for r in s if not r["mean_match_pass"]]
            xs = [r["quality"]["mean_bytes"] for r in s]
            ax.plot(xs, [value(r) for r in s], "-", color=COLOR[m], lw=2.2 if m == "repmax-h8" else 1.0,
                    alpha=1 if m == "repmax-h8" else .6, zorder=3 if m == "repmax-h8" else 2)
            ax.plot([r["quality"]["mean_bytes"] for r in ok], [value(r) for r in ok], "o", color=COLOR[m], label=LABEL[m],
                    zorder=3 if m == "repmax-h8" else 2)
            ax.scatter([r["quality"]["mean_bytes"] for r in bad], [value(r) for r in bad], marker="x", color=COLOR[m], zorder=3)
        size_axis(ax)
        ax.set_xlabel("Observed average chunk size (before dedup)")
        ax.set_title(dataset)

    # Fig 3 analogue: deduplication ratio vs observed mean (paper Fig. 3 / Ryan quality figures).
    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    for ax, d in zip(axes.flat, DATASETS):
        lines(ax, d, lambda r: r["quality"]["saving_fraction"])
        ax.set_ylabel("Storage savings, 1 − unique/input")
    fig_legend(fig, axes[0, 0])
    save(fig, "fig3-quality", "Deduplication effectiveness (paper Fig. 3 analogue; independent y-scales per workload)",
         "\n" + MARK)

    # Zoom: RepMax vs MaxCDC relative saving difference.
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    for d in DATASETS:
        pts = []
        for r in series(d, "repmax-h8"):
            m = [x for x in series(d, "maxcdc-r2p5") if x["target"] == r["target"]]
            if m and r["mean_match_pass"] and m[0]["mean_match_pass"]:
                ms = m[0]["quality"]["saving_fraction"]
                pts.append((r["quality"]["mean_bytes"], (r["quality"]["saving_fraction"]/ms-1)*100 if ms > .002 else None,
                            r["quality"]["saving_fraction"]-ms))
        rel = [p for p in pts if p[1] is not None]
        axes[0].plot([p[0] for p in rel], [p[1] for p in rel], "o-", label=d)
        axes[1].plot([p[0] for p in pts], [p[2]*100 for p in pts], "o-", label=d)
    for ax, y in zip(axes, ("Relative difference (%)", "Savings difference (percentage points)")):
        ax.axhline(0, color="k", lw=.8)
        size_axis(ax)
        ax.set(xlabel="RepMax observed average chunk size", ylabel=y)
        ax.legend()
    save(fig, "repmax-vs-maxcdc", "RepMaxCDC vs MaxCDC (r=2.5) at matched targets (both within ±1%; means may differ by up to ~2%)",
         "\nLeft panel omits cells where MaxCDC savings ≤ 0.002 (unstable ratio); right panel keeps all matched cells.")

    # Chunk-size variance and CV.
    for name, fn, label, log in (("variance", lambda r: r["quality"]["variance_bytes_squared"], "Population variance (B²)", True),
                                 ("cv", lambda r: r["quality"]["coefficient_of_variation"], "Coefficient of variation (σ/mean)", False)):
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, d in zip(axes.flat, DATASETS):
            lines(ax, d, fn, CORE)
            ax.set_ylabel(label)
            if log:
                ax.set_yscale("log")
            if name == "cv":
                ax.set_ylim(0, 1)
                # Paper-derived: S_overhead = E[S^2]/E[S]^2 - 1 = CV^2 (Eq. 4 at r=2.5; Eq. 6 for RecMax).
                first = d == DATASETS[0]
                ax.axhline(math.sqrt(.0444), color=COLOR["repmax-h8"], ls=":", lw=1,
                           label="RecMaxCDC theoretical CV (0.211)" if first else None)
                r_ = 2.5
                so = (-.117-.201*r_+.240*r_**2)/(3.626+2.073*r_+r_**2)
                ax.axhline(math.sqrt(so), color=COLOR["maxcdc-r2p5"], ls=":", lw=1,
                           label=f"MaxCDC theoretical CV ({math.sqrt(so):.3f})" if first else None)
        fig_legend(fig, axes[0, 0])
        save(fig, "chunk-size-"+name, "Chunk-size variability (all emitted chunks before dedup; common y-scale)",
             "\n" + MARK + " AE/RAM approach fixed-size (CV≈0) on DEB/LNX.")

    # Fig 8/9 analogue: throughput and hash-covered rate.
    def rate_kind(kind):
        def value(r):
            rate = statistics.median(r["throughput_MB_s"])
            if kind == "chunks":
                return rate
            if r["covered"] is None or r["updates"] is None:
                return None
            total = r["quality"]["mean_bytes"]*r["quality"]["chunks"]
            return rate*(r["covered"] if kind == "covered" else r["updates"])/total
        return value
    for kind, label, title in (("chunks", "Throughput (decimal MB/s)", "Chunking throughput (paper Fig. 8 analogue; reference RepMax, optimized shown separately)"),
                               ("covered", "Hash-covered throughput (MB/s)", "Rolling-hash-covered throughput (paper Fig. 9 analogue; AE/RAM have no hash counters)"),
                               ("updates", "Hash-update throughput (MB/s)", "Rolling-hash updates incl. rescans")):
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, d in zip(axes.flat, DATASETS):
            lines(ax, d, rate_kind(kind))
            for m in CORE:
                s = [r for r in series(d, m)]
                spread = [(statistics.median(r["throughput_MB_s"]), min(r["throughput_MB_s"]), max(r["throughput_MB_s"])) for r in s]
                if kind == "chunks":
                    ax.errorbar([r["quality"]["mean_bytes"] for r in s], [x[0] for x in spread],
                                yerr=[[x[0]-x[1] for x in spread], [x[2]-x[0] for x in spread]],
                                fmt="none", ecolor=COLOR[m], elinewidth=1, capsize=2, alpha=.8, zorder=1)
            ax.set_ylabel(label)
            ax.set_ylim(0, None)
        fig_legend(fig, axes[0, 0])
        save(fig, "throughput-"+kind, title,
             "\n" + MARK + (" Whiskers = min–max over repeats." if kind == "chunks" else ""))

    # RepMax implementation comparison and ratio to FastCDC.
    impl = [r for r in rows if r["group"] == "repmax-implementation"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    names, ref, opt, fast = [], [], [], []
    errs = {"ref": [], "opt": [], "fast": []}
    for d in DATASETS:
        prs = sorted((r for r in impl if r["dataset"] == d), key=lambda r: statistics.median(r["throughput_MB_s"]))
        pair = [statistics.median(r["throughput_MB_s"]) for r in prs]
        f = [statistics.median(r["throughput_MB_s"]) for r in core if r["dataset"] == d and r["target"] == 8192 and r["method_id"] == "fastcdc"]
        if len(pair) == 2 and f:
            names.append(d); ref.append(pair[0]); opt.append(pair[1]); fast.append(f[0])
            fr = [r for r in core if r["dataset"] == d and r["target"] == 8192 and r["method_id"] == "fastcdc"][0]
            for key, rr in (("ref", prs[0]), ("opt", prs[1]), ("fast", fr)):
                errs[key].append((statistics.median(rr["throughput_MB_s"]) - min(rr["throughput_MB_s"]),
                                  max(rr["throughput_MB_s"]) - statistics.median(rr["throughput_MB_s"])))
    x = range(len(names))
    for i, (vals, lab, col, ek) in enumerate(((ref, "RepMax reference (Ryan's shared class)", COLOR["repmax-h8"], "ref"), (opt, "RepMax optimized (ours)", "#2a9d8f", "opt"),
                                              (fast, "FastCDC native", COLOR["fastcdc"], "fast"))):
        axes[0].bar([j+(i-1)*.27 for j in x], vals, .27, label=lab, color=col,
                    yerr=[[e[0] for e in errs[ek]], [e[1] for e in errs[ek]]], capsize=3)
    axes[0].set_xticks(list(x), names)
    axes[0].set(ylabel="Chunking throughput (MB/s)", title="Median, whiskers min–max over repeats")
    axes[0].set_ylim(0, axes[0].get_ylim()[1] * 1.35)
    axes[0].legend(fontsize=7, loc="upper center", ncol=1)
    for vals, lab, col in ((ref, "reference / FastCDC", COLOR["repmax-h8"]), (opt, "optimized / FastCDC", "#2a9d8f")):
        axes[1].bar([j+(.0 if col == COLOR["repmax-h8"] else .35) for j in x], [v/f for v, f in zip(vals, fast)], .35, label=lab, color=col)
    axes[1].axhspan(.70, .80, color="gray", alpha=.25, label="paper §6.6: 20–30% slower (M3 Pro, Go)")
    axes[1].set_xticks([j+.175 for j in x], names)
    axes[1].set(ylabel="Throughput relative to FastCDC", title="Relative to FastCDC (band: paper, Go on M3 Pro)", ylim=(0, 1.05))
    axes[1].set_ylim(0, 1.3)
    axes[1].legend(fontsize=7, loc="upper center")
    save(fig, "repmax-implementation", "RepMaxCDC optimization at the 8 KiB target",
         "\nBoundary equivalence of optimized vs reference not yet verified on these corpora.")

    # MaxCDC ratio sweep (paper Fig. 5 analogue) and horizon sweep (paper Fig. 6/§6.4 analogue).
    for group, key, xlabel, order, title in (
            ("max-ratio", "r", "MaxCDC ratio r = MaxSize/MinSize", ("r1", "r1p5", "r2", "r2p5", "r3", "r4", "r8", "r16"),
             "Effect of MaxCDC chunk-size ratio r (paper Fig. 5 analogue; dashed = RepMax h=8n)"),
            ("horizon", "h", "Horizon h (n = minimum chunk size)", ("h-zero", "h-n", "h-sync", "h-4n", "h-8n", "h-16n"),
             "Effect of RepMax horizon (paper §6.4 analogue)")):
        sel = [r for r in rows if r["group"] == group]
        pairs = sorted({(r["dataset"], r["target"]) for r in sel})
        if not pairs:
            continue
        rowsn = 2 if group == "max-ratio" else 1
        fig, axes = plt.subplots(rowsn, len(pairs), figsize=(4*len(pairs), 4.2*rowsn), squeeze=False)
        for k in range(rowsn):
            for ax, (d, t) in zip(axes[k], pairs):
                s_ = {r["method_id"]: r for r in sel if r["dataset"] == d and r["target"] == t}
                ids = [i for i in order if i in s_ and not (k == 1 and i == "r1")]
                ys = [s_[i]["quality"]["saving_fraction"] for i in ids]
                pos = [float(i[1:].replace("p", ".")) for i in ids] if group == "max-ratio" else list(range(len(ids)))
                ax.plot(pos, ys, "o-", color="#2a9d8f")
                for j, i in enumerate(ids):
                    if not s_[i].get("mean_match_pass", True):
                        ax.scatter([pos[j]], [ys[j]], marker="x", color="k", s=60, zorder=4)
                ref = [r for r in core if r["dataset"] == d and r["target"] == t and r["method_id"] == "repmax-h8"]
                if ref and group == "max-ratio":
                    ax.axhline(ref[0]["quality"]["saving_fraction"], color="#d62728", ls="--", label="RepMax h=8n")
                    ax.legend(fontsize=7)
                if group == "max-ratio":
                    ax.set_xscale("log", base=2)
                    ax.set_xticks(pos, [str(v).rstrip("0").rstrip(".") for v in pos])
                    ax.minorticks_off()
                else:
                    ax.set_xticks(pos, [i.replace("h-", "h=").replace("h=zero", "h=0") for i in ids], rotation=45, ha="right")
                ax.set(title=f"{d}, target {t} B" + (" (close-up, r ≥ 1.5)" if k == 1 else ""), xlabel=xlabel, ylabel="Storage savings, 1 − unique/input")
        save(fig, "sweep-"+group, title, "\n× outside ±1% of target. Only CODE and DEB at 2 and 8 KiB were swept." + (" Best r is exploratory (chosen on evaluation data)." if group == "max-ratio" else ""))

    # All-chunk CDFs from exact histograms: mean-normalised and in bytes.
    for normalized in (True, False):
        targets = (512, 1024, 2048, 4096, 8192, 16384, 32768)
        fig, axes = plt.subplots(4, 7, figsize=(28, 13))
        for i, d in enumerate(DATASETS):
            for j, t in enumerate(targets):
                ax = axes[i, j]
                for m in CORE:
                    for r in series(d, m):
                        if r["target"] == t:
                            x, y = cdf(r["quality"], normalized)
                            ax.step(x, y, where="post", color=COLOR[m], label=LABEL[m], ls="-" if r["mean_match_pass"] else "--",
                                    lw=2 if m == "repmax-h8" else 1)
                ax.set(title=f"{d}, target {t} B", ylim=(0, 1.01), xlim=(0, 4 if normalized else None),
                       xlabel="Chunk size / observed mean" if normalized else "Chunk size (B)", ylabel="Cumulative probability")
        fig_legend(fig, axes[0, 0])
        save(fig, "cdf-"+("normalized" if normalized else "bytes"), "Normalized chunk-size distributions" if normalized else "Chunk-size distributions (bytes)",
             "\nSolid = mean within ±1% of target, dashed = outside. " + ("x truncated at 4× mean." if normalized else ""))
    pdf.close()
    print(args.out)


if __name__ == "__main__":
    main()
