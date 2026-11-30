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
    note = ("Diagnostic prefix corpora (320 MiB evaluation per workload; WEB is a fresh January 2024 crawl). "
            "x = input bytes / all emitted chunks before dedup; × = mean outside ±1% of target.")

    def save(fig, name, title):
        fig.suptitle(title+"\n"+note, fontsize=9)
        fig.tight_layout(rect=(0, 0, 1, .95))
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
            ok = [r for r in s if r["mean_match_pass"]]
            bad = [r for r in s if not r["mean_match_pass"]]
            ax.plot([r["quality"]["mean_bytes"] for r in ok], [value(r) for r in ok], "o-", color=COLOR[m], label=LABEL[m],
                    lw=2.2 if m == "repmax-h8" else 1.2, zorder=3 if m == "repmax-h8" else 2)
            ax.scatter([r["quality"]["mean_bytes"] for r in bad], [value(r) for r in bad], marker="x", color=COLOR[m], zorder=2)
        ax.set_xscale("log", base=2)
        ax.set_xlabel("Observed average chunk size before dedup (B)")
        ax.set_title(dataset)

    # Fig 3 analogue: deduplication ratio vs observed mean (paper Fig. 3 / Ryan quality figures).
    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    for ax, d in zip(axes.flat, DATASETS):
        lines(ax, d, lambda r: r["quality"]["saving_fraction"])
        ax.set_ylabel("Deduplication ratio (1 − unique/input)")
    axes[0, 0].legend(fontsize=6)
    save(fig, "fig3-quality", "Deduplication ratio vs observed mean (paper Fig. 3 analogue)")

    # Zoom: RepMax vs MaxCDC relative saving difference.
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    for d in DATASETS:
        pts = []
        for r in series(d, "repmax-h8"):
            m = [x for x in series(d, "maxcdc-r2p5") if x["target"] == r["target"]]
            if m and r["mean_match_pass"] and m[0]["mean_match_pass"] and r["quality"]["saving_fraction"] > .002:
                pts.append((r["quality"]["mean_bytes"], (r["quality"]["saving_fraction"]/m[0]["quality"]["saving_fraction"]-1)*100,
                            r["quality"]["saving_fraction"]-m[0]["quality"]["saving_fraction"]))
        axes[0].plot([p[0] for p in pts], [p[1] for p in pts], "o-", label=d)
        axes[1].plot([p[0] for p in pts], [p[2]*100 for p in pts], "o-", label=d)
    for ax, y in zip(axes, ("RepMax saving relative to MaxCDC (%)", "RepMax − MaxCDC (percentage points of input)")):
        ax.axhline(0, color="k", lw=.8)
        ax.set(xscale="log", xlabel="Observed average chunk size before dedup (B)", ylabel=y)
        ax.legend()
    save(fig, "repmax-vs-maxcdc", "RepMaxCDC vs MaxCDC at matched means (rows where both pass the mean audit)")

    # Chunk-size variance and CV.
    for name, fn, label, log in (("variance", lambda r: r["quality"]["variance_bytes_squared"], "Population variance (B²)", True),
                                 ("cv", lambda r: r["quality"]["coefficient_of_variation"], "Coefficient of variation (σ/mean)", False)):
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, d in zip(axes.flat, DATASETS):
            lines(ax, d, fn, CORE+("fixed",) if False else CORE)
            ax.set_ylabel(label)
            if log:
                ax.set_yscale("log")
        axes[0, 0].legend(fontsize=6)
        save(fig, "chunk-size-"+name, "Chunk-size spread over all emitted chunks")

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
    for kind, label, title in (("chunks", "Resident chunking throughput (MB/s)", "Throughput vs observed mean (paper Fig. 8 analogue)"),
                               ("covered", "Rolling-hash covered rate (MB/s of distinct positions hashed)", "Hash-covered rate (paper Fig. 9 analogue)"),
                               ("updates", "Rolling-hash update rate (MB/s incl. rescans)", "Hash-update rate incl. rescans")):
        fig, axes = plt.subplots(2, 2, figsize=(13, 8))
        for ax, d in zip(axes.flat, DATASETS):
            lines(ax, d, rate_kind(kind))
            for m in CORE:
                s = [r for r in series(d, m)]
                spread = [(statistics.median(r["throughput_MB_s"]), min(r["throughput_MB_s"]), max(r["throughput_MB_s"])) for r in s]
                if kind == "chunks":
                    ax.fill_between([r["quality"]["mean_bytes"] for r in s], [x[1] for x in spread], [x[2] for x in spread],
                                    color=COLOR[m], alpha=.15, lw=0)
            ax.set_ylabel(label)
            ax.set_ylim(0, None)
        axes[0, 0].legend(fontsize=6)
        save(fig, "throughput-"+kind, title)

    # RepMax implementation comparison and ratio to FastCDC.
    impl = [r for r in rows if r["group"] == "repmax-implementation"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    names, ref, opt, fast = [], [], [], []
    for d in DATASETS:
        pair = sorted(statistics.median(r["throughput_MB_s"]) for r in impl if r["dataset"] == d)
        f = [statistics.median(r["throughput_MB_s"]) for r in core if r["dataset"] == d and r["target"] == 8192 and r["method_id"] == "fastcdc"]
        if len(pair) == 2 and f:
            names.append(d); ref.append(pair[0]); opt.append(pair[1]); fast.append(f[0])
    x = range(len(names))
    for i, (vals, lab, col) in enumerate(((ref, "RepMax reference (Ryan's shared class)", COLOR["repmax-h8"]), (opt, "RepMax optimized (ours)", "#2a9d8f"),
                                          (fast, "FastCDC native", COLOR["fastcdc"]))):
        axes[0].bar([j+(i-1)*.27 for j in x], vals, .27, label=lab, color=col)
    axes[0].set_xticks(list(x), names)
    axes[0].set(ylabel="Resident chunking throughput (MB/s)", title="Target 8 KiB")
    axes[0].legend(fontsize=7)
    for vals, lab, col in ((ref, "reference / FastCDC", COLOR["repmax-h8"]), (opt, "optimized / FastCDC", "#2a9d8f")):
        axes[1].bar([j+(.0 if col == COLOR["repmax-h8"] else .35) for j in x], [v/f for v, f in zip(vals, fast)], .35, label=lab, color=col)
    axes[1].axhspan(.70, .80, color="gray", alpha=.25, label="paper §6.6: 20–30% slower (M3 Pro, Go)")
    axes[1].set_xticks([j+.175 for j in x], names)
    axes[1].set(ylabel="Throughput relative to FastCDC", title="Slowdown vs paper claim", ylim=(0, 1.05))
    axes[1].legend(fontsize=7)
    save(fig, "repmax-implementation", "RepMaxCDC implementations vs FastCDC at 8 KiB (same timing scope)")

    # MaxCDC ratio sweep (paper Fig. 5 analogue) and horizon sweep (paper Fig. 6/§6.4 analogue).
    for group, key, xlabel, order, title in (
            ("max-ratio", "r", "MaxCDC ratio r = MaxSize/MinSize", ("r1", "r1p5", "r2", "r2p5", "r3", "r4", "r8", "r16"),
             "MaxCDC ratio sweep at target means (paper Fig. 5 analogue; dashed = RepMax h=8n)"),
            ("horizon", "h", "RepMax horizon", ("h-zero", "h-n", "h-sync", "h-4n", "h-8n", "h-16n"),
             "RepMax horizon sweep at fixed observed target (paper §6.4 analogue)")):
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
                ax.plot(range(len(ids)), ys, "o-", color="#2a9d8f")
                for j, i in enumerate(ids):
                    if not s_[i].get("mean_match_pass", True):
                        ax.scatter([j], [ys[j]], marker="x", color="k", s=60, zorder=4)
                ref = [r for r in core if r["dataset"] == d and r["target"] == t and r["method_id"] == "repmax-h8"]
                if ref and group == "max-ratio":
                    ax.axhline(ref[0]["quality"]["saving_fraction"], color="#d62728", ls="--", label="RepMax h=8n")
                    ax.legend(fontsize=7)
                ax.set_xticks(range(len(ids)), [i.replace("p", ".").replace("h-", "h=") for i in ids], rotation=45)
                ax.set(title=f"{d}, target {t} B" + (" (close-up, r ≥ 1.5)" if k == 1 else ""), xlabel=xlabel, ylabel="Deduplication ratio")
        save(fig, "sweep-"+group, title)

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
                       xlabel="Chunk size / observed mean" if normalized else "Chunk size (B)", ylabel="All-chunk CDF")
        axes[0, 0].legend(fontsize=6)
        save(fig, "cdf-"+("normalized" if normalized else "bytes"), "Empirical chunk-size CDFs (all emitted chunks, dashed = mean mismatch)")
    pdf.close()
    print(args.out)


if __name__ == "__main__":
    main()
