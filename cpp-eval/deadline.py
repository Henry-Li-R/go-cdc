#!/usr/bin/env python3
"""Deadline-limited full-source quality pass with frozen pilot settings.

This is an explicitly separate protocol: no full-corpus calibration, nine
reference/scalar cases, and recorded resident crops for five timing repeats.
It does not replace the interrupted seven-target matrix.
"""
import argparse
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

from build import HERE, ROOT, sha
from evaluate import config, quality, cuts, command, boundary_digest, check_lengths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cpu", type=int, default=4)
    args = parser.parse_args()
    os.sched_setaffinity(0, {args.cpu})
    base, out = args.base.resolve(), args.out.resolve()
    out.mkdir()
    configs = out / "configs"
    configs.mkdir()
    inputs = json.loads((base / "kit/source-history.json").read_text())["inputs"]
    (out / "inputs.json").write_text(json.dumps(inputs, indent=2)+"\n")
    pilot_path = HERE / "results/local-2026-11-15/results.json"
    pilot = json.loads(pilot_path.read_text())
    binary = (HERE / "build/runner-native").resolve()
    build_metadata = json.loads(binary.with_suffix(".build.json").read_text())
    gear = base / "results/vmdk-512/go-default-gear.bin"
    labels = ["repmax-reference-h-"+h for h in ("zero", "n", "sync", "8n")]
    labels += ["native-"+a for a in ("ae", "ram", "fastcdc", "rabin")]+["fixed"]
    selected = []
    for label in labels:
        old = next(r["config"] for r in pilot["records"] if r["label"] == label)
        native_min = None
        if old["algorithm"] in ("native-fastcdc", "native-rabin"):
            prefix = "fastcdc" if old["algorithm"] == "native-fastcdc" else "rabinc"
            native_min = old["native_config"][prefix+"_min_block_size"]
        c = config(old["algorithm"], old["n"], old["horizon_policy"], 8192, configs, gear, native_min,
                   legacy_lookahead=True)
        if c["h"] != old["h"] or c.get("native_config") != old.get("native_config"):
            raise RuntimeError("Frozen pilot configuration changed")
        selected.append({"label": label, "series": "frozen-parameters", "config": c})
    protocol = {"goal": "Assess the bundled RepMax paper using full real data before the user-supplied noon host deadline",
                "amendment": "The seven-target full calibration matrix cannot finish in the remaining <25 minutes. Preserve its partial/full VMDK evidence; use the nine already frozen 8 KiB pilot configurations for full source quality. Audit observed means; no matched-mean claim from frozen nominal settings.",
                "paper_sha256": sha(ROOT / "papers/cdc.pdf"), "pilot_results_sha256": sha(pilot_path),
                "selected": selected, "target": 8192, "timing_sampling": "Three 4 MiB crops per tar: start, centered, end; each crop independent EOF; all algorithms use identical crops",
                "limitations": "Deadline execution and artifact transfer may overlap other host work. Timing is descriptive and sampled; full-file quality and sample timing are separate. Not a full paper reproduction.",
                "created_unix": time.time(), "cpu_affinity": [args.cpu]}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2)+"\n")
    samples = []
    sample_dir = out / "timing-inputs"
    sample_dir.mkdir()
    for i, entry in enumerate(inputs):
        size = 4*1024*1024
        for offset in (0, (entry["size_bytes"]-size)//2, entry["size_bytes"]-size):
            path = sample_dir / f"{i}-{offset}.bin"
            with Path(entry["path"]).open("rb") as stream:
                stream.seek(offset)
                path.write_bytes(stream.read(size))
            samples.append({"path": str(path), "size_bytes": size, "sha256": sha(path),
                            "source_input_index": i, "source_offset": offset})
    records = []
    for row in selected:
        print("Quality", row["label"], flush=True)
        q = quality(binary, row["config"], inputs, out / row["label"], 16000000, 1048576)
        row.update(quality=q, mean_match_pass=abs(q["mean_bytes"]/8192-1) <= .01, timing=[], throughput_MB_s=[])
        row["timing_files"] = []
        for sample in samples:
            lengths = cuts(binary, row["config"], sample["path"])
            check_lengths(lengths, sample["size_bytes"], row["config"])
            row["timing_files"].append({"bytes": sample["size_bytes"], "chunks": len(lengths), "boundary_digest": boundary_digest(lengths)})
        records.append(row)
        (out / "quality-records.json").write_text(json.dumps(records, indent=2)+"\n")
    rng, order = random.Random(20261123), []
    for repeat in range(5):
        shuffled = list(range(len(records)))
        rng.shuffle(shuffled)
        order.append(shuffled)
        for index in shuffled:
            row = records[index]
            seconds = 0
            for i, sample in enumerate(samples):
                cmd = command(binary, "bench", row["config"], sample["path"])
                result = json.loads(subprocess.check_output(cmd, text=True))
                expected = row["timing_files"][i]
                if any(result[k] != expected[k] for k in ("bytes", "chunks", "boundary_digest")):
                    raise RuntimeError("Sample timed cuts changed")
                seconds += result["seconds"]
                row["timing"].append(dict(result, process_repeat=result["repeat"], repeat=repeat, input_index=i, command=cmd))
            row["throughput_MB_s"].append(sum(e["size_bytes"] for e in samples)/seconds/1e6)
        print("Timing repeat", repeat+1, flush=True)
    total = sum(e["size_bytes"] for e in inputs)
    whole = sum(e["size_bytes"] for i,e in enumerate(inputs) if e["sha256"] not in {p["sha256"] for p in inputs[:i]})
    result = {"schema": 3, "protocol": protocol, "inputs": inputs, "records": records,
              "build": build_metadata, "runner": str(binary), "expected_labels": labels,
              "timing_inputs": samples, "order": order, "order_seed": 20261123,
              "target_mean_bytes": 8192, "mean_tolerance": .01, "prefix_bytes": 0,
              "timing_scope": "Resident C++ next-cut loop on recorded source crops; excludes I/O, reset, buffering, SHA256, index and output; includes dispatch/checks/digest",
              "whole_file_unique_bytes": whole, "whole_file_saving_fraction": 1-whole/total,
              "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in (Path(__file__), HERE / "evaluate.py", HERE / "runner.cpp", HERE / "repmax.hpp", HERE / "build.py", ROOT / "gear_table.go")}}
    (out / "results.json").write_text(json.dumps(result, indent=2)+"\n")
    print(out / "results.json", flush=True)


if __name__ == "__main__":
    main()
