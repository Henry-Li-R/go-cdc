#!/usr/bin/env python3
"""Small native C++ evaluation with measured-mean matching and separate quality/timing passes."""
import argparse
from collections import Counter
import hashlib
import json
import math
import platform
from pathlib import Path
import random
import statistics
import struct
import subprocess
import sys
import time

from build import HERE, ROOT, build, sha
from policies import ALGORITHMS, HORIZONS, parameters
from storage import ExactIndex, mapped_input


def unpack(data):
    if len(data) % 8:
        raise RuntimeError("Truncated cut output")
    return [v[0] for v in struct.iter_unpack("<Q", data)]


def config(algorithm, parameter, horizon, target, directory, gear_path, native_min=None,
           profile="native", maxcdc_ratio=2.5, legacy_lookahead=False):
    n = int(parameter)
    h, peek, values = parameters(algorithm, n, horizon, target, native_min, profile,
                                  maxcdc_ratio, legacy_lookahead)
    c = {"algorithm": algorithm, "n": n, "h": h, "horizon_policy": horizon,
         "peek": peek, "config_path": str(gear_path), "policy_profile": profile}
    if algorithm == "maxcdc-reference":
        c["maxcdc_ratio"] = maxcdc_ratio
    if native_min is not None:
        c["native_min_override"] = native_min
    if legacy_lookahead:
        c["legacy_lookahead"] = True
    if algorithm.startswith("native-"):
        path = directory / (f"{algorithm}-{profile}-{n}" + (f"-min-{native_min}" if native_min is not None else "") + ".conf")
        path.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        c["config_path"] = str(path)
        c["native_config"] = values
    return c


def command(binary, mode, c, path, repeats=1, capacity=None, block=None):
    return [str(binary), mode, c["algorithm"], str(c["n"]), str(c["h"]), c["config_path"],
            str(path), str(c["peek"]), str(capacity or c["peek"]), str(block or c["peek"]), str(repeats)]


def cuts(binary, c, path, **kwargs):
    return unpack(subprocess.check_output(command(binary, "cuts", c, path, **kwargs)))


def count_chunks(binary, c, entry):
    result = json.loads(subprocess.check_output(command(binary, "count", c, entry["path"]), text=True))
    if result["bytes"] != entry["size_bytes"] or (result["bytes"] and result["chunks"] < 1):
        raise RuntimeError("Invalid calibration count")
    return result["chunks"]


def check_lengths(lengths, size, c):
    if sum(lengths) != size:
        raise RuntimeError("Invalid coverage/length")
    for value in lengths:
        check_length(value, size, c)


def check_length(value, size, c):
    if value <= 0 or value > c["peek"]:
        raise RuntimeError("Invalid emitted length")
    if c["algorithm"].startswith("repmax") and (value >= 2*c["n"] or (size >= c["n"] and value < c["n"])):
        raise RuntimeError("RepMax size-bound failure")
    if c["algorithm"] == "maxcdc-reference" and (value > max(c["h"], 2*c["n"]-1) or (size >= c["n"] and value < c["n"])):
        raise RuntimeError("MaxCDC size-bound/tail failure")


def boundary_digest(lengths):
    digest, offset = 0, 0
    for length in lengths:
        offset += length
        digest = (digest*0x100000001b3 + offset) % (1 << 64)
    return digest


def quality(binary, c, inputs, output, max_entries, refill_check_bytes=0, index_backend="memory", max_index_bytes=0):
    output.mkdir(exist_ok=True)
    seen = ExactIndex(index_backend, max_entries, output / "dedup-index.sqlite3", max_index_bytes)
    histogram = Counter()
    total, unique, chunks = 0, 0, 0
    files = []
    for i, entry in enumerate(inputs):
        with mapped_input(entry["path"]) as data:
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise RuntimeError("Input changed")
            lengths = cuts(binary, c, entry["path"])
            check_lengths(lengths, len(data), c)
            # Logical buffer and short-read changes must preserve cuts. Native AE's
            # logical window stays fixed; changing that window changes the policy.
            output.mkdir(exist_ok=True)
            check_path, expected = entry["path"], lengths
            prefix = output / "refill-prefix.bin"
            if refill_check_bytes and len(data) > refill_check_bytes:
                prefix.write_bytes(data[:refill_check_bytes])
                check_path = prefix
                expected = cuts(binary, c, check_path)
            other = cuts(binary, c, check_path, block=7)
            if other != expected:
                raise RuntimeError("Short-read boundary mismatch")
            if c["algorithm"].startswith("repmax"):
                other = cuts(binary, c, check_path, capacity=2*c["peek"]+1)
                if other != expected:
                    raise RuntimeError("Physical buffer changed RepMax boundaries")
            (output / f"{i}.lengths.bin").write_bytes(struct.pack(f"<{len(lengths)}Q", *lengths))
            fingerprint_file = output / f"{i}.sha256.txt"
            offset, added = 0, 0
            with fingerprint_file.open("w") as fingerprints:
                for length in lengths:
                    digest = hashlib.sha256(data[offset:offset+length]).hexdigest()
                    fingerprints.write(f"{digest},{length}\n")
                    if seen.add(digest, length):
                        unique += length
                        added += length
                    histogram[length] += 1
                    offset += length
            total += offset
            chunks += len(lengths)
            files.append({"input_index": i, "bytes": offset, "chunks": len(lengths), "incremental_unique_bytes": added,
                          "boundary_digest": boundary_digest(lengths), "lengths_sha256": sha(output / f"{i}.lengths.bin"),
                          "fingerprints_sha256": sha(fingerprint_file)})
    seen.close()
    mean = total/chunks if chunks else None
    variance = sum(count*(size-mean)**2 for size, count in histogram.items())/chunks if chunks else None
    stddev = math.sqrt(variance) if variance is not None else None
    return {"bytes": total, "chunks": chunks, "mean_bytes": mean, "variance_bytes_squared": variance,
            "stddev_bytes": stddev, "coefficient_of_variation": stddev/mean if mean else None,
            "unique_bytes": unique, "saving_fraction": 1-unique/total if total else None,
            "unique_chunks": len(seen), "histogram": sorted(histogram.items()), "files": files}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--dedupbench", type=Path, required=True)
    p.add_argument("--runner", type=Path, help="Reuse a built runner with adjacent .build.json and matching source hashes")
    p.add_argument("--prefix-bytes", type=int, default=1024*1024, help="0 uses full files; default is a smoke evaluation of real prefixes")
    p.add_argument("--target", type=int, default=8192)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--max-index-entries", type=int, default=1000000)
    p.add_argument("--mean-tolerance", type=float, default=0.01)
    p.add_argument("--machine-note", default="", help="Recorded CPU model, RAM, and other machine details")
    p.add_argument("--reuse-inputs", action="store_true", help="Full-file mode: verify and reference immutable inputs instead of copying them per target")
    p.add_argument("--calibration-manifest", type=Path, help="Tune using this subset of full evaluation files, then freeze settings")
    p.add_argument("--repmax-implementation", choices=("both", "reference"), default="both")
    p.add_argument("--horizons", default="zero,n,sync,8n", help="Comma-separated policies: zero,n,sync,4n,8n,16n")
    p.add_argument("--refill-check-bytes", type=int, default=0, help="0 checks complete files; positive limits supplemental refill checks to prefixes (full quality cuts remain complete)")
    p.add_argument("--paper-prediction", action="store_true", help="Add an untuned h=8n reference row with n=round(target * Renyi parking constant)")
    p.add_argument("--algorithms", default="repmax,native-ae,native-ram,native-fastcdc,native-rabin,fixed")
    p.add_argument("--skip-fixed-minimum", action="store_true", help="Separate the main comparison from diagnostic horizon jobs")
    p.add_argument("--fixed-minimum-only", action="store_true", help="Run only the RepMax horizon diagnostic at n=3*target//4, without calibration")
    p.add_argument("--native-profile", choices=("native", "paper-fastcdc"), default="native")
    p.add_argument("--maxcdc-ratio", type=float, default=2.5)
    p.add_argument("--calibration-policy", choices=("fixed-family", "minimum-refinement"), default="fixed-family")
    p.add_argument("--max-calibration-trials", type=int, default=24, help="Hard trial budget per algorithm/horizon")
    p.add_argument("--index-backend", choices=("memory", "sqlite"), default="memory")
    p.add_argument("--max-index-bytes", type=int, default=0, help="SQLite byte cap; 0 disables this cap")
    args = p.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new --out directory; results are immutable")
    horizons = args.horizons.split(",")
    algorithms = args.algorithms.split(",")
    if not algorithms or len(set(algorithms)) != len(algorithms) or any(a not in ALGORITHMS for a in algorithms):
        raise SystemExit("Unknown/duplicate algorithms")
    if not horizons or len(set(horizons)) != len(horizons) or any(h not in HORIZONS for h in horizons):
        raise SystemExit("Unknown/duplicate horizons")
    if args.fixed_minimum_only and (algorithms != ["repmax"] or args.skip_fixed_minimum or args.paper_prediction):
        raise SystemExit("Fixed-minimum-only requires RepMax alone and no conflicting series flags")
    if (args.reuse_inputs or args.calibration_manifest) and args.prefix_bytes:
        raise SystemExit("Input reuse/separate calibration requires --prefix-bytes 0")
    if args.target < 512 or args.target > 65536 or args.prefix_bytes < 0 or args.refill_check_bytes < 0 or args.repeats < 1 or args.max_index_entries < 0 or not 0 < args.mean_tolerance < 1 or not 3 <= args.max_calibration_trials <= 64 or args.max_index_bytes < 0 or not math.isfinite(args.maxcdc_ratio) or args.maxcdc_ratio < 1 or (args.index_backend == "memory" and not args.max_index_entries):
        raise SystemExit("Invalid evaluation parameters (target must be 512..65536)")
    args.out.mkdir(parents=True)
    input_dir, configs = args.out / "inputs", args.out / "configs"
    input_dir.mkdir()
    configs.mkdir()
    inputs = []
    manifest = json.loads(args.manifest.read_text())
    for i, entry in enumerate(manifest["inputs"]):
        source = Path(entry["path"])
        if source.stat().st_size != entry["size_bytes"]:
            raise RuntimeError("Source size differs from manifest")
        if args.reuse_inputs:
            digest, size = sha(source), source.stat().st_size
        else:
            with source.open("rb") as stream:
                data = stream.read(args.prefix_bytes) if args.prefix_bytes else stream.read()
            digest, size = hashlib.sha256(data).hexdigest(), len(data)
        if not args.prefix_bytes and digest != entry["sha256"]:
            raise RuntimeError("Full input checksum differs from manifest")
        path = source if args.reuse_inputs else input_dir / f"{i}.bin"
        if not args.reuse_inputs:
            path.write_bytes(data)
        inputs.append({"name": entry["name"], "path": str(path.resolve()), "size_bytes": size, "sha256": digest,
                       "source_path": str(source), "source_manifest_sha256": entry["sha256"],
                       "full_source_verified": not args.prefix_bytes})
    total_bytes = sum(v["size_bytes"] for v in inputs)
    if not inputs or not total_bytes:
        raise RuntimeError("No nonempty input")
    (args.out / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n")
    calibration_inputs = inputs
    if args.calibration_manifest:
        calibration_inputs = json.loads(args.calibration_manifest.read_text())["inputs"]
        for entry in calibration_inputs:
            if Path(entry["path"]).stat().st_size != entry["size_bytes"] or sha(entry["path"]) != entry["sha256"]:
                raise RuntimeError("Calibration input checksum/size mismatch")
    calibration_bytes = sum(e["size_bytes"] for e in calibration_inputs)
    if not calibration_bytes:
        raise RuntimeError("Empty calibration corpus")
    (args.out / "calibration-inputs.json").write_text(json.dumps(calibration_inputs, indent=2) + "\n")
    # Literal default table extracted from the authoritative Go source.
    import re
    table = [int(v, 16) for v in re.findall(r"0x[0-9a-f]+", (ROOT / "gear_table.go").read_text())]
    if len(table) != 256:
        raise RuntimeError("Expected 256 literal Gear values")
    gear_path = (args.out / "go-default-gear.bin").resolve()
    gear_path.write_bytes(struct.pack("<256Q", *table))
    binary = args.runner.resolve() if args.runner else build(dedupbench=args.dedupbench)
    build_metadata = json.loads(binary.with_suffix(".build.json").read_text())
    if build_metadata["sanitize"] or build_metadata.get("instrumented") or sha(binary) != build_metadata["binary_sha256"]:
        raise RuntimeError("Runner is sanitized or differs from its build record")
    for path, checksum in build_metadata["sources"].items():
        if sha(path) != checksum:
            raise RuntimeError("Runner source changed: " + path)
    history, selected = [], []
    primary = "repmax-reference" if args.repmax_implementation == "reference" else "repmax-optimized"
    policies = [(primary, h) for h in horizons] if "repmax" in algorithms else []
    policies += [(a, "none") for a in algorithms if a != "repmax"]
    if args.fixed_minimum_only:
        policies = []
    for algorithm, horizon in policies:
        cache = {}
        trial_start = len(history)

        def make_config(parameter, native_min=None):
            return config(algorithm, parameter, horizon, args.target, configs.resolve(), gear_path,
                          native_min, args.native_profile if algorithm == "native-fastcdc" else "native",
                          args.maxcdc_ratio)

        def measure(parameter):
            if parameter in cache:
                return cache[parameter]
            c = make_config(parameter)
            count = 0
            for entry in calibration_inputs:
                count += count_chunks(binary, c, entry)
            mean = calibration_bytes/count
            history.append({"config": c, "bytes": calibration_bytes, "chunks": count, "mean_bytes": mean})
            (args.out / "calibration.partial.json").write_text(json.dumps(history, indent=2) + "\n")
            cache[parameter] = (mean, c)
            return mean, c

        # Search is descriptive same-corpus normalization. Mask transitions may
        # be discontinuous: retain every trial and explicitly audit the result.
        lower = 64 if algorithm.startswith("repmax") or algorithm in ("native-rabin", "maxcdc-reference") else 257 if algorithm in ("native-ae", "native-ram") else 512 if algorithm == "native-fastcdc" else max(1, args.target//4)
        low, high = lower, 2*args.target
        candidates = [measure(low), measure(high), measure(args.target)]
        for _ in range(args.max_calibration_trials-3):
            if low > high or any(pair[0] == args.target for pair in candidates):
                break
            mid = (low+high)//2
            mean, c = measure(mid)
            candidates.append((mean, c))
            if mean < args.target:
                low = mid+1
            else:
                high = mid-1
        mean, c = min(candidates, key=lambda pair: abs(pair[0]/args.target-1))
        if args.calibration_policy == "minimum-refinement" and algorithm in ("native-fastcdc", "native-rabin") and abs(mean/args.target-1) > args.mean_tolerance:
            # Freeze the selected average/masks and maximum. Adjust the explicit
            # minimum to bridge discontinuities in log2-based mask selection.
            average = c["n"]
            low_min, high_min = max(1, args.target//16), average
            refinements = [(mean, c)]
            for _ in range(args.max_calibration_trials):
                if low_min > high_min or len(history)-trial_start >= args.max_calibration_trials:
                    break
                minimum = (low_min+high_min)//2
                trial = make_config(average, native_min=minimum)
                count = 0
                for entry in calibration_inputs:
                    count += count_chunks(binary, trial, entry)
                trial_mean = calibration_bytes/count
                history.append({"config": trial, "bytes": calibration_bytes, "chunks": count, "mean_bytes": trial_mean, "stage": "minimum-refinement"})
                refinements.append((trial_mean, trial))
                if trial_mean < args.target:
                    low_min = minimum+1
                else:
                    high_min = minimum-1
            mean, c = min(refinements, key=lambda pair: abs(pair[0]/args.target-1))
        label = algorithm + ("-h-"+horizon if horizon != "none" else "")
        selected.append({"label": label, "series": "matched-mean", "config": c,
                         "calibration_mean_bytes": mean, "relative_mean_error": mean/args.target-1,
                         "mean_match_pass": abs(mean/args.target-1) <= args.mean_tolerance})
        if algorithm == "repmax-optimized":
            ref = dict(c, algorithm="repmax-reference")
            selected.append(dict(selected[-1], label=label.replace("optimized", "reference"), config=ref))
        print(f"Selected {label}: mean {mean:.2f}, parameter {c['n']}", flush=True)
    # A separate fixed-minimum sweep must include h=n as well.
    minimum = 3*args.target//4
    for policy in horizons if "repmax" in algorithms and not args.skip_fixed_minimum else ():
        c = config(primary, minimum, policy, args.target, configs.resolve(), gear_path)
        selected.append({"label": "repmax-fixed-min-h-"+policy, "series": "fixed-minimum", "config": c})
    if args.paper_prediction:
        c = config("repmax-reference", round(args.target*0.7475979202534114), "8n", args.target, configs.resolve(), gear_path)
        selected.append({"label": "repmax-paper-h8", "series": "paper-prediction", "config": c,
                         "prediction": "RecMax asymptotic mean=n/0.7475979202534114; finite RepMax h=8n is tested, not assumed equivalent"})
    (args.out / "calibration.json").write_text(json.dumps(history, indent=2) + "\n")
    records = []
    for case in selected:
        print(f"Quality pass {case['label']}", flush=True)
        result = quality(binary, case["config"], inputs, args.out / case["label"], args.max_index_entries, args.refill_check_bytes,
                         args.index_backend, args.max_index_bytes)
        if case["series"] == "matched-mean":
            case["calibration_mean_match_pass"] = case["mean_match_pass"]
            case["mean_match_pass"] = abs(result["mean_bytes"]/args.target-1) <= args.mean_tolerance
        records.append(dict(case, quality=result, timing=[]))
        (args.out / "quality-records.json").write_text(json.dumps(records, indent=2) + "\n")
    # Compare exact lengths and fingerprints, not just equal chunk counts.
    by_label = {r["label"]: r for r in records}
    for policy in horizons if args.repmax_implementation == "both" and "repmax" in algorithms and not args.fixed_minimum_only else ():
        a, b = (by_label[f"repmax-{method}-h-{policy}"]["quality"] for method in ("reference", "optimized"))
        if a != b:
            raise RuntimeError("Reference/optimized corpus quality disagreement")
    rng = random.Random(20261115)
    order = []
    for repeat in range(args.repeats):
        shuffled = list(range(len(records)))
        rng.shuffle(shuffled)
        order.append(shuffled)
        for index in shuffled:
            record = records[index]
            total_seconds = 0
            for i, entry in enumerate(inputs):
                cmd = command(binary, "bench", record["config"], entry["path"])
                result = json.loads(subprocess.check_output(cmd, text=True))
                expected = record["quality"]["files"][i]
                if result["bytes"] != entry["size_bytes"] or result["chunks"] != expected["chunks"] or result["boundary_digest"] != expected["boundary_digest"]:
                    raise RuntimeError("Timed pass differs from quality boundaries")
                total_seconds += result["seconds"]
                record["timing"].append({**result, "process_repeat": result["repeat"], "repeat": repeat, "input_index": i, "command": cmd})
            record.setdefault("throughput_MB_s", []).append(total_bytes/total_seconds/1e6)
        print(f"Timing repeat {repeat+1}/{args.repeats} complete", flush=True)
        (args.out / "timing.partial.json").write_text(json.dumps({"order": order, "records": records}, indent=2) + "\n")
    whole_seen, whole_unique = set(), 0
    for entry in inputs:
        if entry["sha256"] not in whole_seen:
            whole_seen.add(entry["sha256"])
            whole_unique += entry["size_bytes"]
    results = {"schema": 4, "created_unix": time.time(), "command": sys.argv, "platform": platform.platform(),
               "machine": platform.machine(), "machine_note": args.machine_note, "processor": platform.processor(), "cpu_count": __import__("os").cpu_count(),
               "python": sys.version, "build": build_metadata, "source_manifest_sha256": sha(args.manifest),
               "input_manifest_sha256": sha(args.out / "inputs.json"), "inputs": inputs,
               "target_mean_bytes": args.target, "mean_tolerance": args.mean_tolerance, "prefix_bytes": args.prefix_bytes,
               "repmax_implementation": args.repmax_implementation, "horizons": horizons,
               "algorithms": algorithms, "fixed_minimum": "repmax" in algorithms and not args.skip_fixed_minimum,
               "fixed_minimum_only": args.fixed_minimum_only,
               "calibration_policy": args.calibration_policy, "max_calibration_trials": args.max_calibration_trials,
               "native_profile": args.native_profile, "maxcdc_ratio": args.maxcdc_ratio,
               "index_backend": args.index_backend, "max_index_bytes": args.max_index_bytes,
               "paper_prediction": args.paper_prediction,
               "expected_labels": [c["label"] for c in selected],
               "calibration_inputs": calibration_inputs,
               "calibration_manifest_sha256": sha(args.calibration_manifest) if args.calibration_manifest else None,
               "calibration_mode": "separate-manifest-frozen-parameters" if args.calibration_manifest else "same-corpus-descriptive",
               "calibration_engine": "resident count-only; same next-cut implementations; untimed; selected counts independently reconstructed from quality cuts",
               "refill_check_bytes": args.refill_check_bytes,
               "input_storage": "verified-shared-files" if args.reuse_inputs else "copied",
               "gear_table_sha256": sha(gear_path), "max_index_entries": args.max_index_entries,
               "timing_scope": "resident C++ next-cut loop, virtual dispatch, bounds checks and boundary digest; excludes I/O, buffering copies, construction/reset, SHA256, dedup map and output; one warmup then at least 20 ms cumulative timed loops per file/process, reported seconds averaged over iterations",
               "cache_conditions": "resident input; untimed warmup; OS cache uncontrolled; no cold-cache claims",
               "cpu_affinity": sorted(__import__("os").sched_getaffinity(0)) if hasattr(__import__("os"), "sched_getaffinity") else None,
               "order_seed": 20261115, "order": order, "whole_file_unique_bytes": whole_unique,
               "whole_file_saving_fraction": 1-whole_unique/total_bytes, "records": records,
                "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in [HERE / "evaluate.py", HERE / "policies.py", HERE / "storage.py", HERE / "repmax.hpp", HERE / "maxcdc.hpp", HERE / "runner.cpp", HERE / "build.py", ROOT / "gear_table.go"]}}
    (args.out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    lines = ["# Native C++ evaluation", "", "Real-file prefix smoke evaluation." if args.prefix_bytes else "Full manifest evaluation.", "", f"Calibration: {results['calibration_mode']}.", "",
             f"Target mean: {args.target} B; tolerance: {args.mean_tolerance:.1%}; input bytes: {total_bytes:,}.", "",
             "Resident loop throughput is decimal MB/s. Fixed-minimum sweep rows are not mean matched.", "",
             "Population size variance counts every emitted chunk before deduplication, including duplicates and file tails.", "",
             "| Case | Series | Mean B | Match | Variance B² | Std. dev. B | CV | Saving % | Median MB/s | Min–max MB/s |", "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in records:
        rates = r["throughput_MB_s"]
        match = ("pass" if r.get("mean_match_pass") else "FAIL") if r["series"] == "matched-mean" else "n/a"
        q = r["quality"]
        lines.append(f"| {r['label']} | {r['series']} | {q['mean_bytes']:.2f} | {match} | {q['variance_bytes_squared']:.2f} | {q['stddev_bytes']:.2f} | {q['coefficient_of_variation']:.4f} | {100*q['saving_fraction']:.3f} | {statistics.median(rates):.2f} | {min(rates):.2f}–{max(rates):.2f} |")
    lines += ["", "These are comparisons of named C++ implementations. Native FastCDC uses its shipped table/masks/cut convention; it is not boundary-equivalent to Go FastCDC. Rows failing the mean audit are excluded from matched-mean conclusions.", "",
              "Throughput divides logical input bytes by loop time. Fixed-size and h=0 controls skip most or all byte inspection, so their rates are not memory-scan bandwidth.", "",
              "Reference RepMax is the primary regular/scalar comparison; optimized RepMax, when included, is a separate implementation comparison. Paper reproduction requires aligned workloads, parameters and metrics; see the experiment protocol.", ""]
    (args.out / "summary.md").write_text("\n".join(lines))
    print(args.out / "summary.md")


if __name__ == "__main__":
    main()
