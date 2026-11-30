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
LABEL = {"repmax-h8": "RepMaxCDC (h=8n)", "maxcdc-r2p5": "MaxCDC (r=2.5)", "fastcdc": "FastCDC",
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

    def cdf_legend(fig):
        from matplotlib.lines import Line2D
        h = [Line2D([], [], color=COLOR[m], lw=2 if m == "repmax-h8" else 1.2) for m in CORE]
        h += [Line2D([], [], color="gray", ls="-"), Line2D([], [], color="gray", ls="--")]
        fig.legend(h, [LABEL[m] for m in CORE]+["within ±1% of target mean", "outside ±1%"], loc="lower center", ncol=4, fontsize=8, frameon=False)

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
        ax.set_xlabel("Observed mean chunk size")
        ax.set_title(dataset+" prefix")

    # Fig 3 analogue: deduplication ratio vs observed mean (paper Fig. 3 / Ryan quality figures).
    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    for ax, d in zip(axes.flat, DATASETS):
        lines(ax, d, lambda r: 100*r["quality"]["saving_fraction"])
        ax.set_ylabel("Storage savings (%)")
    fig_legend(fig, axes[0, 0])
    save(fig, "fig3-quality", "Deduplication effectiveness",
         "\nSavings = 1 − unique bytes / input bytes; y-scales differ per workload." + MARK)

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
        axes[0].plot([p[0] for p in rel], [p[1] for p in rel], "o-", label=d+" prefix")
        axes[1].plot([p[0] for p in pts], [p[2]*100 for p in pts], "o-", label=d+" prefix")
    for ax, y in zip(axes, ("RepMaxCDC / MaxCDC savings − 1 (%)", "RepMaxCDC − MaxCDC savings (percentage points)")):
        ax.axhline(0, color="k", lw=.8)
        size_axis(ax)
        ax.set(xlabel="RepMaxCDC observed mean chunk size", ylabel=y)
        ax.legend()
    save(fig, "repmax-vs-maxcdc", "RepMaxCDC vs MaxCDC (r=2.5)",
         "\nAbove 0 favours RepMaxCDC. Only targets where both are within ±1%. Left omits MaxCDC savings ≤ 0.2% (unstable ratio).")

    # Chunk-size variance and CV.
    for name, fn, label, log in (("variance", lambda r: r["quality"]["variance_bytes_squared"], "Population variance (B²)", True),
                                 ("cv", lambda r: r["quality"]["coefficient_of_variation"], "Coefficient of variation (CV)", False)):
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
        save(fig, "chunk-size-"+name, "Chunk-size variability",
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
    for kind, label, title in (("chunks", "Throughput (MB/s)", "Chunking throughput"),
                               ("covered", "Hash-covered throughput (MB/s)", "Hash-covered throughput"),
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
             "\n" + MARK + {"chunks": " Whiskers = min–max over 5 repeats; Rabin repeats are bimodal (~155 or ~210 MB/s).",
                           "covered": " Hash-covered = throughput × distinct input bytes hashed / input bytes. AE and RAM have no counters.",
                           "updates": " Hash-update rate = throughput × hash updates (incl. rescans) / input bytes."}[kind])

    # ---- Complementary views: algorithms on x, workloads as adjacent bars (workload colours). ----
    from matplotlib.patches import Patch, Rectangle
    impl = [r for r in rows if r["group"] == "repmax-implementation"]
    targets = sorted({r["target"] for r in core})
    ALGS = (("repmax-h8", "RepMaxCDC\n(direct port)"), ("opt", "RepMaxCDC\n(optimized)"), ("maxcdc-r2p5", "MaxCDC\n(r=2.5)"),
            ("fastcdc", "FastCDC"), ("ram", "RAM"), ("ae", "AE"), ("rabin", "Rabin"))
    ACOLOR = dict(COLOR, opt="#2a9d8f")
    WCOLOR = {"CODE": "#1b9e77", "DEB": "#d95f02", "LNX": "#7570b3", "WEB": "#e7298a"}
    tname = lambda t: TICKLAB[TICKS.index(t)] if t in TICKS else f"{t} B"

    def pick(d, t, a):
        if a == "opt":
            s = [r for r in impl if r["dataset"] == d and r["target"] == t and r["label"].startswith("repmax-optimized")]
        else:
            s = [r for r in core if r["dataset"] == d and r["target"] == t and r["method_id"] == a]
        return s[0] if s else None

    def factor(r, kind):
        if kind == "chunks":
            return 1.0
        if r["covered"] is None:
            return None
        return r["covered"]/(r["quality"]["mean_bytes"]*r["quality"]["chunks"])

    SHORT = {"repmax-h8": "RepMax\n(direct)", "opt": "RepMax\n(optimized)", "maxcdc-r2p5": "MaxCDC"}

    def grouped(ax, t, value, spread=None, algs=ALGS, labels=False, fmt="{:.0f}", short=False):
        present = [(a, n) for a, n in algs if any(pick(d, t, a) and value(pick(d, t, a)) is not None for d in DATASETS)]
        w = .8/len(DATASETS)
        for i, (a, _) in enumerate(present):
            for j, d in enumerate(DATASETS):
                r = pick(d, t, a)
                if r is None or value(r) is None:
                    continue
                v, x, ok = value(r), i-.4+w*(j+.5), r["mean_match_pass"]
                ax.bar(x, v, w, color=WCOLOR[d], alpha=1 if ok else .35, hatch=None if ok else "///",
                       edgecolor="white" if ok else WCOLOR[d], lw=.3)
                if spread:
                    lo, hi = spread(r)
                    ax.errorbar(x, v, yerr=[[v-lo], [hi-v]], fmt="none", ecolor="k", elinewidth=.7, capsize=1.2)
                if labels:
                    top_ = spread(r)[1] if spread else v
                    ax.text(x, top_+15, fmt.format(v), ha="center", va="bottom", fontsize=6.5, rotation=90)
        ax.set_xticks(range(len(present)), [SHORT.get(a, n) if short else n for a, n in present], fontsize=7)
        ax.grid(axis="x", visible=False)

    def wlegend(target, **kw):
        h = [Patch(facecolor=WCOLOR[d]) for d in DATASETS] + [Patch(facecolor="gray", alpha=.35, hatch="///", edgecolor="gray")]
        target.legend(h, [d+" prefix" for d in DATASETS]+["outside ±1% of target mean"], frameon=False, **kw)

    def rate(kind):
        def value(r):
            f = factor(r, kind)
            return None if f is None else f*statistics.median(r["throughput_MB_s"])
        def spread(r):
            f = factor(r, kind)
            return f*min(r["throughput_MB_s"]), f*max(r["throughput_MB_s"])
        return value, spread

    for kind, ylabel, title, note in (
            ("chunks", "Throughput (MB/s)", "Chunking throughput by target chunk size",
             " Rabin repeats are bimodal (~155 or ~210 MB/s)."),
            ("covered", "Hash-covered throughput (MB/s)", "Hash-covered throughput by target chunk size",
             " Hash-covered = throughput × distinct input bytes hashed / input bytes. AE and RAM have no counters.")):
        value, spread = rate(kind)
        allv = [spread(r)[1] for r in core+impl if value(r) is not None]
        fig, axes = plt.subplots(2, 4, figsize=(17, 8), sharey=True)
        for ax, t in zip(axes.flat, targets):
            grouped(ax, t, value, spread, short=True)
            ax.set_title(tname(t)+" target")
            ax.set_ylim(0, max(allv)*1.05)
        for ax in axes[:, 0]:
            ax.set_ylabel(ylabel)
        axes.flat[-1].axis("off")
        wlegend(axes.flat[-1], loc="center", fontsize=9)
        save(fig, ("throughput" if kind == "chunks" else "covered")+"-by-size", title,
             "\nGrouped by configured target, not observed mean. Bars = median of 5 repeats; whiskers = min–max."
             " Optimized RepMaxCDC was run at 8 KiB only." + note)

    # Poster panel: 8 KiB only, with values.
    value, spread = rate("chunks")
    fig, ax = plt.subplots(figsize=(11, 4.8))
    grouped(ax, 8192, value, spread, labels=True)
    ax.set(ylabel="Throughput (MB/s)", ylim=(0, 2250))
    ax.set_xticks(ax.get_xticks(), [t.get_text() for t in ax.get_xticklabels()], fontsize=8)
    wlegend(ax, loc="upper right", fontsize=8, ncol=1)
    save(fig, "throughput-8k", "Chunking throughput at the 8 KiB target",
         "\nBars = median of 5 repeats; whiskers = min–max. Both RepMaxCDC implementations emit identical boundaries.")

    # Mean accuracy: observed mean / configured target.
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharey=True)
    acc = lambda r: r["quality"]["mean_bytes"]/r["target"]
    lo_, hi_ = min(acc(r) for r in core), max(acc(r) for r in core)
    for ax, d in zip(axes.flat, DATASETS):
        ax.axhspan(.99, 1.01, color="gray", alpha=.25, lw=0)
        ax.axhline(1, color="k", lw=.6)
        for m in CORE:
            s = series(d, m)
            ax.plot([r["target"] for r in s], [acc(r) for r in s], "o-", color=COLOR[m], label=LABEL[m],
                    lw=2 if m == "repmax-h8" else 1, ms=4, zorder=3 if m == "repmax-h8" else 2)
        size_axis(ax)
        ax.set(title=d+" prefix", xlabel="Configured target chunk size", ylabel="Observed mean / target")
    ax.set_ylim(min(.9, lo_-.02), max(1.1, hi_+.02))
    h, l = axes[0, 0].get_legend_handles_labels()
    h.append(Patch(facecolor="gray", alpha=.25)); l.append("±1% tolerance")
    fig.legend(h, l, loc="lower center", ncol=7, fontsize=8, frameon=False)
    save(fig, "mean-accuracy", "Observed mean chunk size relative to target",
         "\nAll emitted chunks before deduplication, including duplicates and EOF tails.")

    # CV grouped at selected targets.
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8), sharey=True)
    cvv = lambda r: r["quality"]["coefficient_of_variation"]
    cv_algs = tuple(a for a in ALGS if a[0] != "opt")
    for ax, t in zip(axes, (4096, 8192, 16384)):
        grouped(ax, t, cvv, algs=cv_algs, short=True)
        ax.axhline(math.sqrt(.0444), color="k", ls=":", lw=1)
        ax.set(title=tname(t)+" target", ylim=(0, 1))
    axes[0].set_ylabel("Coefficient of variation (CV)")
    wlegend(fig, loc="lower center", ncol=5, fontsize=8)
    save(fig, "cv-by-size", "Chunk-size variability at selected targets",
         "\nDotted line: RecMaxCDC theoretical CV 0.211. Optimized RepMaxCDC omitted (identical boundaries at 8 KiB, so identical CV).")

    # Heatmap: RepMaxCDC − MaxCDC savings, percentage points.
    grid, flag = [], []
    for d in DATASETS:
        gr, fr = [], []
        for t in targets:
            a, b = pick(d, t, "repmax-h8"), pick(d, t, "maxcdc-r2p5")
            gr.append(100*(a["quality"]["saving_fraction"]-b["quality"]["saving_fraction"]) if a and b else float("nan"))
            fr.append(bool(a and b and a["mean_match_pass"] and b["mean_match_pass"]))
        grid.append(gr); flag.append(fr)
    vmax = max(abs(v) for gr, fr in zip(grid, flag) for v, f in zip(gr, fr) if f)
    fig, ax = plt.subplots(figsize=(11, 3.8))
    shown = [[v if f else float("nan") for v, f in zip(gr, fr)] for gr, fr in zip(grid, flag)]
    im = ax.imshow(shown, cmap="RdBu", vmin=-vmax, vmax=vmax, aspect="auto")
    for i in range(len(DATASETS)):
        for j in range(len(targets)):
            if not flag[i][j]:
                ax.add_patch(Rectangle((j-.5, i-.5), 1, 1, facecolor="#eeeeee", hatch="///", edgecolor="#bbbbbb", lw=0))
            v = grid[i][j]
            ax.text(j, i, (f"{v:+.2f}" if flag[i][j] else f"({v:+.2f})"), ha="center", va="center", fontsize=8,
                    color="white" if flag[i][j] and abs(v) > .6*vmax else "black")
    ax.set_xticks(range(len(targets)), [tname(t) for t in targets])
    ax.set_yticks(range(len(DATASETS)), [d+" prefix" for d in DATASETS])
    ax.grid(False)
    ax.set_xlabel("Configured target chunk size")
    fig.colorbar(im, ax=ax, label="RepMaxCDC − MaxCDC savings (pp)\nblue favours RepMaxCDC")
    save(fig, "repmax-vs-maxcdc-heatmap", "RepMaxCDC (h=8n) savings advantage over MaxCDC (r=2.5)",
         "\nPercentage points of input bytes saved. Hatched cells, values in parentheses: one side outside ±1% of target mean; excluded from colour scale.")

    # Speed–storage tradeoff at 8 KiB, one panel per workload.
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.6))
    for ax, d in zip(axes, DATASETS):
        for a, n in ALGS:
            r = pick(d, 8192, a)
            if r is None:
                continue
            x, y = statistics.median(r["throughput_MB_s"]), 100*r["quality"]["saving_fraction"]
            ok = r["mean_match_pass"]
            ax.scatter([x], [y], color=ACOLOR[a], marker="o" if ok else "x", s=45, zorder=3, label=n.replace("\n", " "))
        ys = [100*pick(d, 8192, a)["quality"]["saving_fraction"] for a, _ in ALGS if pick(d, 8192, a)]
        pad = (max(ys)-min(ys))*.15 or .01
        ax.set(title=d+" prefix, 8 KiB", xlabel="Chunking throughput (MB/s, median)", ylabel="Storage savings (%)",
               ylim=(min(ys)-pad, max(ys)+pad), xlim=(0, 2000))
    from matplotlib.lines import Line2D
    h = [Line2D([], [], marker="o", ls="", color=ACOLOR[a]) for a, _ in ALGS] + [Line2D([], [], marker="x", ls="", color="gray")]
    l = [n.replace("\n", " ") for _, n in ALGS] + ["outside ±1% of target mean"]
    fig.legend(h, l, loc="lower center", ncol=8, fontsize=8, frameon=False)
    save(fig, "tradeoff-8k", "Speed–storage tradeoff at the 8 KiB target",
         "\nUpper right is better. ● within ±1% of target mean; × outside (not mean-matched). The two RepMaxCDC implementations have identical savings (same boundaries).")

    # CV against savings and against throughput at 8 KiB, one column per workload.
    from matplotlib.lines import Line2D
    fig, axes = plt.subplots(2, 4, figsize=(17, 8.4))
    for col, d in enumerate(DATASETS):
        for row, (yf, ylab) in enumerate(((lambda r: 100*r["quality"]["saving_fraction"], "Storage savings (%)"),
                                          (lambda r: statistics.median(r["throughput_MB_s"]), "Chunking throughput (MB/s, median)"))):
            ax = axes[row, col]
            for a, n in ALGS:
                if a == "opt" and row == 0:
                    continue  # identical boundaries, so identical CV and savings to the direct port
                r = pick(d, 8192, a)
                if r is None:
                    continue
                ax.scatter([r["quality"]["coefficient_of_variation"]], [yf(r)], color=ACOLOR[a], s=45, zorder=3,
                           marker="o" if r["mean_match_pass"] else "x")
            ax.set(xlim=(0, 1), xlabel="Coefficient of variation (CV)", ylabel=ylab, title=d+" prefix, 8 KiB")
            if row == 1:
                ax.set_ylim(0, 2000)
            else:
                sec = ax.secondary_xaxis("top", functions=(lambda x: 100*x**2, lambda y: (abs(y)/100)**.5))
                sec.set_xticks([0, 5, 25, 50, 100])
                sec.set_xlabel("Single-byte modification overhead = CV² (%)", fontsize=7)
    h = [Line2D([], [], marker="o", ls="", color=ACOLOR[a]) for a, _ in ALGS] + [Line2D([], [], marker="x", ls="", color="gray")]
    fig.legend(h, [n.replace("\n", " ") for _, n in ALGS]+["outside ±1% of target mean"], loc="lower center", ncol=8, fontsize=8, frameon=False)
    save(fig, "cv-tradeoffs-8k", "Chunk-size variability against savings and throughput at the 8 KiB target",
         "\nTop: savings (upper left is better). Bottom: throughput (upper left is better). Overhead = μ_modified/μ − 1 = CV² (paper Eq. 4), assuming unchanged boundaries."
         "\nOptimized RepMaxCDC appears only in the bottom row; its boundaries, CV and savings equal the direct port's.")

    # Observed chunk-size range at 8 KiB: min–max line, p1–p99 bar, median dot.
    def pct(q, p):
        acc = 0
        for s_, f in q["histogram"]:
            acc += f
            if acc >= p*q["chunks"]:
                return s_
    fig, axes = plt.subplots(1, 4, figsize=(17, 5), sharey=True)
    calgs = tuple(a for a in ALGS if a[0] != "opt")
    for ax, d in zip(axes, DATASETS):
        for i, (a, n) in enumerate(calgs):
            r = pick(d, 8192, a)
            if r is None:
                continue
            q = r["quality"]
            lo, hi = q["histogram"][0][0], q["histogram"][-1][0]
            p1, p50, p99 = pct(q, .01), pct(q, .5), pct(q, .99)
            ok = r["mean_match_pass"]
            ax.vlines(i, lo, hi, color=ACOLOR[a], lw=1.2)
            ax.vlines(i, p1, p99, color=ACOLOR[a], lw=7, alpha=1 if ok else .4)
            ax.scatter([i], [p50], color="white", edgecolor="k", s=18, zorder=3)
            ax.scatter([i], [q["mean_bytes"]], marker="_", color="k", s=120, zorder=3)
            ax.text(i, hi*1.08, f"{hi/lo:.1f}×", ha="center", fontsize=7)
        ax.set_yscale("log", base=2)
        ax.set_yticks([512, 1024, 2048, 4096, 8192, 16384, 32768, 65536],
                      ["512 B", "1 KiB", "2 KiB", "4 KiB", "8 KiB", "16 KiB", "32 KiB", "64 KiB"])
        ax.minorticks_off()
        ax.set_xticks(range(len(calgs)), [SHORT.get(a, n) for a, n in calgs], fontsize=7)
        ax.grid(axis="x", visible=False)
        ax.set(title=d+" prefix, 8 KiB", ylim=(400, 120000))
    axes[0].set_ylabel("Chunk size")
    h = [Line2D([], [], color="gray", lw=1.2), Line2D([], [], color="gray", lw=7), Line2D([], [], marker="o", ls="", mfc="white", mec="k"),
         Line2D([], [], marker="_", ls="", color="k", ms=12), Patch(facecolor="gray", alpha=.4)]
    fig.legend(h, ["min–max", "1st–99th percentile", "median", "mean", "faded: outside ±1% of target mean"], loc="lower center", ncol=5, fontsize=8, frameon=False)
    save(fig, "size-range-8k", "Observed chunk-size range at the 8 KiB target",
         "\nAll emitted chunks before deduplication, including duplicates and EOF tails. Number above each bar = max/min.")

    # RepMax implementation comparison and ratio to FastCDC.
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
    for i, (vals, lab, col, ek) in enumerate(((ref, "RepMaxCDC (direct C++ port)", COLOR["repmax-h8"], "ref"), (opt, "RepMaxCDC (optimized C++)", "#2a9d8f", "opt"),
                                              (fast, "FastCDC", COLOR["fastcdc"], "fast"))):
        axes[0].bar([j+(i-1)*.27 for j in x], vals, .27, label=lab, color=col,
                    yerr=[[e[0] for e in errs[ek]], [e[1] for e in errs[ek]]], capsize=3)
    axes[0].set_xticks(list(x), names)
    axes[0].set(ylabel="Chunking throughput (MB/s)", title="Median, whiskers min–max over repeats")
    axes[0].set_ylim(0, axes[0].get_ylim()[1] * 1.35)
    axes[0].legend(fontsize=7, loc="upper center", ncol=1)
    axes[1].axhline(1.0, color=COLOR["fastcdc"], lw=1.2, label="FastCDC = 1.0")
    for vals, lab, col in ((ref, "direct port / FastCDC", COLOR["repmax-h8"]), (opt, "optimized / FastCDC", "#2a9d8f")):
        bars = axes[1].bar([j+(.0 if col == COLOR["repmax-h8"] else .35) for j in x], [v/f for v, f in zip(vals, fast)], .35, label=lab, color=col)
        axes[1].bar_label(bars, fmt="%.2f×", fontsize=7)
    for j in x:
        axes[0].text(j, opt[j]+40, f"{opt[j]/ref[j]:.2f}× direct", ha="center", va="bottom", fontsize=7)
    axes[1].axhspan(.70, .80, color="gray", alpha=.25, label="paper §6.6: 20–30% slower (M3 Pro, Go)")
    axes[1].set_xticks([j+.175 for j in x], names)
    axes[1].set(ylabel="Throughput relative to FastCDC", title="Relative to FastCDC", ylim=(0, 1.45))
    axes[1].legend(fontsize=7, loc="upper center", ncol=2)
    for ax in axes:
        ax.set_xticks(ax.get_xticks(), [n+" prefix" for n in names])
    save(fig, "repmax-implementation", "RepMaxCDC implementations at the 8 KiB target",
         "\nBoth implementations emit identical chunk boundaries on all four prefixes (chunk-length sequences byte-identical).")

    # MaxCDC ratio sweep (paper Fig. 5 analogue) and horizon sweep (paper Fig. 6/§6.4 analogue).
    for group, key, xlabel, order, title in (
            ("max-ratio", "r", "MaxCDC ratio r = MaxSize/MinSize", ("r1", "r1p5", "r2", "r2p5", "r3", "r4", "r8", "r16"),
             "Effect of MaxCDC ratio r"),
            ("horizon", "h", "Horizon h (multiple of minimum chunk size n)", ("h-zero", "h-n", "h-sync", "h-4n", "h-8n", "h-16n"),
             "Effect of RepMaxCDC horizon size")):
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
                ys = [100*s_[i]["quality"]["saving_fraction"] for i in ids]
                pos = [float(i[1:].replace("p", ".")) for i in ids] if group == "max-ratio" else list(range(len(ids)))
                ax.plot(pos, ys, "o-", color="#2a9d8f", label="MaxCDC" if group == "max-ratio" else "fixed mean (n recalibrated)")
                if group == "horizon":
                    fm = {r["method_id"]: r for r in rows if r["group"] == "fixed-minimum-horizon" and r["dataset"] == d and r["target"] == t}
                    fids = [i for i in ids if i in fm]
                    ax.plot([pos[ids.index(i)] for i in fids], [100*fm[i]["quality"]["saving_fraction"] for i in fids], "s--",
                            color="#e76f51", label="fixed minimum n = ¾·target")
                    ax.legend(fontsize=7, loc="lower right")
                for j, i in enumerate(ids):
                    if not s_[i].get("mean_match_pass", True):
                        ax.scatter([pos[j]], [ys[j]], marker="x", color="k", s=60, zorder=4)
                ref = [r for r in core if r["dataset"] == d and r["target"] == t and r["method_id"] == "repmax-h8"]
                if ref and group == "max-ratio":
                    ax.axhline(100*ref[0]["quality"]["saving_fraction"], color="#d62728", ls="--", label="RepMaxCDC h=8n")
                    ax.legend(fontsize=7)
                if group == "max-ratio":
                    ax.set_xscale("log", base=2)
                    ax.set_xticks(pos, [str(v).rstrip("0").rstrip(".") for v in pos])
                    ax.minorticks_off()
                else:
                    ax.set_xticks(pos, [{"h-zero": "0", "h-sync": "2(n−1)"}.get(i, i[2:]) for i in ids])
                tl = {2048: "2 KiB", 8192: "8 KiB"}.get(t, f"{t} B")
                ax.set(title=f"{d} prefix, {tl}" + (" (close-up, r ≥ 1.5)" if k == 1 else ""), xlabel=xlabel, ylabel="Storage savings (%)")
        extra = (" Best r is exploratory (chosen on evaluation data)." if group == "max-ratio" else
                 "\nFixed mean: n recalibrated per h to hold the observed mean at target. Fixed minimum: n held, so the mean grows with h. h=2(n−1) is the sync bound.")
        save(fig, "sweep-"+group, title, "\n× outside ±1% of target. Only CODE and DEB at 2 and 8 KiB were swept." + extra)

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
        cdf_legend(fig)
        save(fig, "cdf-"+("normalized" if normalized else "bytes"), "Normalized chunk-size distributions" if normalized else "Chunk-size distributions (bytes)",
             "\nSolid = mean within ±1% of target, dashed = outside. " + ("x truncated at 4× mean." if normalized else ""))
    # Presentation subset: normalized CDFs at 8 KiB, one panel per workload.
    fig, axes = plt.subplots(1, 4, figsize=(14, 4.2))
    for ax, d in zip(axes, DATASETS):
        for m in CORE:
            for r in series(d, m):
                if r["target"] == 8192:
                    x, y = cdf(r["quality"], True)
                    ax.step(x, y, where="post", color=COLOR[m], ls="-" if r["mean_match_pass"] else "--", lw=2 if m == "repmax-h8" else 1)
        ax.set(title=d+" prefix, 8 KiB", xlim=(0, 3), ylim=(0, 1.01), xlabel="Chunk size / observed mean", ylabel="Cumulative fraction of chunks")
    cdf_legend(fig)
    fig.suptitle("Chunk-size distributions at 8 KiB\n"+scope, fontsize=9)
    fig.tight_layout(rect=(0, .12, 1, .92))
    for suffix in ("png", "svg"):
        fig.savefig(args.out/("cdf-8k."+suffix), dpi=150)
    pdf.savefig(fig)
    plt.close(fig)
    pdf.close()
    print(args.out)


if __name__ == "__main__":
    main()
