#!/usr/bin/env python3
"""Independently recompute evaluation metrics and optionally check selected cuts against Go."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct
import tempfile

from build import HERE, ROOT, sha
from evaluate import boundary_digest, check_length, check_lengths, unpack, cuts
from policies import validate_config
from storage import ExactIndex, mapped_input, lengths_from_file
from verify import oracle


def audit_file(directory, row, entry, i, seen, histogram):
    """Reconstruct one file at a time; never retain the corpus or length list."""
    c, saved = row["config"], row["quality"]["files"][i]
    raw_path = directory / row["label"] / f"{i}.lengths.bin"
    fingerprints = directory / row["label"] / f"{i}.sha256.txt"
    if sha(raw_path) != saved["lengths_sha256"] or sha(fingerprints) != saved["fingerprints_sha256"]:
        raise RuntimeError("Raw boundary/fingerprint checksum mismatch")
    offset, count, added, boundary = 0, 0, 0, 0
    with mapped_input(entry["path"]) as data, fingerprints.open() as lines:
        if len(data) != entry["size_bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise RuntimeError("Input checksum/size mismatch")
        for length, line in zip(lengths_from_file(raw_path), lines, strict=True):
            check_length(length, len(data), c)
            if offset+length > len(data):
                raise RuntimeError("Chunk extends past EOF")
            digest = hashlib.sha256(data[offset:offset+length]).hexdigest()
            if line != f"{digest},{length}\n":
                raise RuntimeError("Chunk fingerprint mismatch")
            if seen.add(digest, length):
                added += length
            histogram[length] += 1
            offset += length
            count += 1
            boundary = (boundary*0x100000001b3+offset) % (1 << 64)
    if offset != entry["size_bytes"] or offset != saved["bytes"] or count != saved["chunks"] or added != saved["incremental_unique_bytes"] or boundary != saved["boundary_digest"]:
        raise RuntimeError("File coverage/count/digest/unique-byte mismatch")
    if c["algorithm"].startswith(("repmax", "maxcdc")) and entry["size_bytes"] < c["n"] and count != int(bool(offset)):
        raise RuntimeError("Short/empty-file chunk count mismatch")
    return offset, count, added


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path)
    p.add_argument("--go-oracle", action="store_true")
    p.add_argument("--go-oracle-summary", action="store_true", help="Check complete Go boundaries/fingerprints by SHA-256 without huge JSON arrays")
    p.add_argument("--scratch", type=Path, help="Scratch directory for bounded-memory audit indexes")
    args = p.parse_args()
    result = json.loads(args.results.read_text())
    directory = args.results.parent
    output = directory / ("audit-go-summary.json" if args.go_oracle_summary else "audit-go.json" if args.go_oracle else "audit.json")
    if output.exists():
        raise SystemExit("Audit exists; preserve it")
    for path, digest in result["source_sha256"].items():
        if sha(ROOT / path) != digest:
            raise RuntimeError("Evaluation source changed: " + path)
    for path, digest in result["build"]["sources"].items():
        if sha(path) != digest:
            raise RuntimeError("Build source changed: " + path)
    if result.get("schema") == 4 and sha(Path(result["build"]["command"][-1])) != result["build"]["binary_sha256"]:
        raise RuntimeError("Calibration audit runner differs from recorded build")
    labels = result.get("expected_labels", [
        f"repmax-{implementation}-h-{policy}" for policy in ("zero", "n", "sync", "8n")
        for implementation in ("optimized", "reference")
    ] + ["native-"+a for a in ("ae", "ram", "fastcdc", "rabin")] + ["fixed"] +
        ["repmax-fixed-min-h-"+h for h in ("zero", "n", "sync", "8n")])
    # Derive the expected matrix independently of the saved label list.
    if result.get("schema", 1) == 4:
        algorithms, horizons = result["algorithms"], result["horizons"]
        methods = ("reference",) if result["repmax_implementation"] == "reference" else ("optimized", "reference")
        expected = {f"repmax-{m}-h-{h}" for m in methods for h in horizons} if "repmax" in algorithms else set()
        expected.update(a for a in algorithms if a != "repmax")
        if result.get("fixed_minimum_only"):
            if algorithms != ["repmax"] or not result["fixed_minimum"] or result.get("paper_prediction"):
                raise RuntimeError("Invalid fixed-minimum-only declaration")
            expected = set()
        if result["fixed_minimum"]:
            expected.update("repmax-fixed-min-h-"+h for h in horizons)
        if result.get("paper_prediction"):
            expected.add("repmax-paper-h8")
        if set(labels) != expected or len(labels) != len(expected):
            raise RuntimeError("Invalid policy-preserving matrix")
    elif result.get("schema", 1) == 3:
        expected = {f"repmax-reference-h-{h}" for h in ("zero", "n", "sync", "8n")}
        expected.update("native-"+a for a in ("ae", "ram", "fastcdc", "rabin"))
        expected.add("fixed")
        if set(labels) != expected or len(labels) != len(expected):
            raise RuntimeError("Invalid deadline matrix")
    elif result.get("schema", 1) >= 2:
        horizons = result["horizons"]
        methods = ("reference",) if result["repmax_implementation"] == "reference" else ("optimized", "reference")
        expected = {f"repmax-{method}-h-{h}" for method in methods for h in horizons}
        expected.update("native-"+a for a in ("ae", "ram", "fastcdc", "rabin"))
        expected.add("fixed")
        expected.update("repmax-fixed-min-h-"+h for h in horizons)
        if result.get("paper_prediction"):
            expected.add("repmax-paper-h8")
        if set(labels) != expected or len(labels) != len(expected):
            raise RuntimeError("Invalid declared matrix")
    if sorted(r["label"] for r in result["records"]) != sorted(labels):
        raise RuntimeError("Missing/duplicate matrix rows")
    repeats = len(result["order"])
    for order in result["order"]:
        if sorted(order) != list(range(len(labels))):
            raise RuntimeError("Invalid timing permutation")
    input_data = result["inputs"]
    for entry in result["inputs"]:
        if Path(entry["path"]).stat().st_size != entry["size_bytes"] or sha(entry["path"]) != entry["sha256"]:
            raise RuntimeError("Input checksum/size mismatch")
    if result.get("schema", 1) in (2, 4):
        calibration = json.loads((directory / "calibration.json").read_text())
        for entry in result["calibration_inputs"]:
            if Path(entry["path"]).stat().st_size != entry["size_bytes"] or sha(entry["path"]) != entry["sha256"]:
                raise RuntimeError("Calibration input checksum/size mismatch")
    scratch = tempfile.TemporaryDirectory(prefix="cdc-audit-", dir=args.scratch)
    oracle_keys, requests, oracle_expected = {}, [], []

    def add_oracle(c, entry, expected, summary_only):
        algorithm = "maxcdc" if c["algorithm"] == "maxcdc-reference" else "repmax"
        key = (entry["sha256"], entry["size_bytes"], algorithm, c["n"], c["h"])
        if key in oracle_keys:
            return
        oracle_keys[key] = len(requests)
        requests.append({"path": entry["path"], "n": c["n"], "h": c["h"] if algorithm == "repmax" else 0,
                         "algorithm": algorithm, "maximum": c["h"] if algorithm == "maxcdc" else 0,
                         "seed": None, "summary_only": summary_only})
        oracle_expected.append(dict(expected, input_sha256=entry["sha256"], summary_only=summary_only))

    for r in result["records"]:
        c, q = r["config"], r["quality"]
        if result.get("schema") == 4:
            if r["series"] == "matched-mean":
                label = c["algorithm"] + ("-h-"+c["horizon_policy"] if c["algorithm"].startswith("repmax") else "")
                if label != r["label"]:
                    raise RuntimeError("Row label differs from its algorithm/policy")
            validate_config(c, result["target_mean_bytes"])
            if r["series"] == "fixed-minimum" and (c["n"] != 3*result["target_mean_bytes"]//4 or
                    r["label"] != "repmax-fixed-min-h-"+c["horizon_policy"]):
                raise RuntimeError("Fixed-minimum diagnostic policy changed")
            if result["calibration_policy"] == "fixed-family" and "native_min_override" in c:
                raise RuntimeError("Fixed-family calibration changed the minimum ratio")
        if r["series"] == "paper-prediction" and (c["algorithm"] != "repmax-reference" or
                c["n"] != round(result["target_mean_bytes"]*0.7475979202534114) or c["h"] != 8*c["n"]):
            raise RuntimeError("Untuned paper prediction config changed")
        seen = ExactIndex(result.get("index_backend", "memory"), result.get("max_index_entries", 1000000),
                          Path(scratch.name) / (r["label"]+".sqlite3"), result.get("max_index_bytes", 0))
        histogram, chunks, total, unique = Counter(), 0, 0, 0
        for i, entry in enumerate(result["inputs"]):
            size, count, added = audit_file(directory, r, entry, i, seen, histogram)
            total += size
            chunks += count
            unique += added
            if (args.go_oracle or args.go_oracle_summary) and (c["algorithm"].startswith("repmax") or c["algorithm"] == "maxcdc-reference"):
                saved = q["files"][i]
                add_oracle(c, entry, dict(saved, lengths_path=str(directory / r["label"] / f"{i}.lengths.bin"),
                                          fingerprints_path=str(directory / r["label"] / f"{i}.sha256.txt")), args.go_oracle_summary)
        seen.close()
        mean = total/chunks
        if q["bytes"] != total or q["chunks"] != chunks or q["unique_bytes"] != unique or q["unique_chunks"] != len(seen) or q["histogram"] != [list(v) for v in sorted(histogram.items())]:
            raise RuntimeError("Aggregate quality mismatch")
        if q["mean_bytes"] != mean or q["saving_fraction"] != 1-unique/total:
            raise RuntimeError("Mean or savings mismatch")
        variance = sum(count*(size-mean)**2 for size, count in histogram.items())/chunks
        if abs(variance-q["variance_bytes_squared"]) > max(1e-9, variance*1e-12):
            raise RuntimeError("Variance mismatch")
        if "stddev_bytes" in q and not math.isclose(q["stddev_bytes"], math.sqrt(variance), rel_tol=1e-12, abs_tol=1e-12):
            raise RuntimeError("Standard deviation mismatch")
        if "coefficient_of_variation" in q and not math.isclose(q["coefficient_of_variation"], math.sqrt(variance)/mean, rel_tol=1e-12, abs_tol=1e-12):
            raise RuntimeError("Coefficient of variation mismatch")
        if r["series"] == "matched-mean":
            passed = abs(mean/result["target_mean_bytes"]-1) <= result["mean_tolerance"]
            if passed != r["mean_match_pass"]:
                raise RuntimeError("Mean audit mismatch")
            if result.get("schema", 1) == 1:
                if mean != r["calibration_mean_bytes"]:
                    raise RuntimeError("Calibration mean mismatch")
            else:
                measured = [t for t in calibration if
                            dict(t["config"], algorithm=c["algorithm"].replace("reference", "optimized")) ==
                            dict(c, algorithm=c["algorithm"].replace("reference", "optimized"))]
                if not measured or measured[-1]["mean_bytes"] != r["calibration_mean_bytes"]:
                    raise RuntimeError("Selected calibration trial missing")
                calibration_bytes, calibration_chunks = 0, 0
                for entry in result["calibration_inputs"]:
                    matching = next((i for i,e in enumerate(result["inputs"]) if
                                     e["sha256"] == entry["sha256"] and e["size_bytes"] == entry["size_bytes"]), None)
                    calibration_bytes += entry["size_bytes"]
                    if matching is not None:
                        calibration_chunks += q["files"][matching]["chunks"]
                    else:
                        # Disjoint training files: independently reconstruct the
                        # selected count through buffered cuts, not count mode.
                        lengths = cuts(Path(result["build"]["command"][-1]), c, entry["path"])
                        check_lengths(lengths, entry["size_bytes"], c)
                        calibration_chunks += len(lengths)
                        if (args.go_oracle or args.go_oracle_summary) and (c["algorithm"].startswith("repmax") or c["algorithm"] == "maxcdc-reference"):
                            length_hash, fingerprint_hash = hashlib.sha256(), hashlib.sha256()
                            offset = 0
                            with mapped_input(entry["path"]) as data:
                                for length in lengths:
                                    length_hash.update(struct.pack("<Q", length))
                                    digest = hashlib.sha256(data[offset:offset+length]).hexdigest()
                                    fingerprint_hash.update(f"{digest},{length}\n".encode())
                                    offset += length
                            add_oracle(c, entry, {"chunks": len(lengths), "lengths_sha256": length_hash.hexdigest(),
                                                  "fingerprints_sha256": fingerprint_hash.hexdigest()}, True)
                if calibration_bytes/calibration_chunks != r["calibration_mean_bytes"]:
                    raise RuntimeError("Count-only calibration disagrees with independent full quality cuts")
                if r["calibration_mean_match_pass"] != (abs(r["calibration_mean_bytes"]/result["target_mean_bytes"]-1) <= result["mean_tolerance"]):
                    raise RuntimeError("Calibration mean gate mismatch")
        elif r["series"] == "frozen-parameters":
            if r["mean_match_pass"] != (abs(mean/result["target_mean_bytes"]-1) <= result["mean_tolerance"]):
                raise RuntimeError("Frozen-parameter observed mean gate mismatch")
        timing_inputs = result.get("timing_inputs", result["inputs"])
        timing_files = r.get("timing_files", q["files"])
        if len(r["timing"]) != repeats*len(timing_inputs):
            raise RuntimeError("Incomplete timing matrix")
        cells = set()
        for timing in r["timing"]:
            pair = (timing["repeat"], timing["input_index"])
            if pair in cells or not 0 <= pair[0] < repeats:
                raise RuntimeError("Duplicate/invalid timing repeat")
            cells.add(pair)
            expected = timing_files[timing["input_index"]]
            if timing["bytes"] != expected["bytes"] or timing["chunks"] != expected["chunks"] or timing["boundary_digest"] != expected["boundary_digest"]:
                raise RuntimeError("Timed boundaries mismatch")
            if timing["bytes"] and timing.get("cumulative_seconds", 0) < 0.020:
                raise RuntimeError("Timing sample too short")
            if timing["iterations"] < 1 or timing["seconds"] != timing["cumulative_seconds"]/timing["iterations"]:
                raise RuntimeError("Iteration timing mismatch")
        for repeat in range(repeats):
            seconds = sum(t["seconds"] for t in r["timing"] if t["repeat"] == repeat)
            timing_bytes = sum(e["size_bytes"] for e in timing_inputs)
            if not math.isclose(r["throughput_MB_s"][repeat], timing_bytes/seconds/1e6, rel_tol=1e-12):
                raise RuntimeError("Throughput mismatch")
        if "timing_inputs" in result:
            binary = Path(result["runner"])
            if sha(binary) != result["build"]["binary_sha256"]:
                raise RuntimeError("Timing runner changed")
            for i, entry in enumerate(timing_inputs):
                if sha(entry["path"]) != entry["sha256"] or Path(entry["path"]).stat().st_size != entry["size_bytes"]:
                    raise RuntimeError("Timing sample changed")
                source = result["inputs"][entry["source_input_index"]]
                with Path(source["path"]).open("rb") as stream:
                    stream.seek(entry["source_offset"])
                    sample = stream.read(entry["size_bytes"])
                if hashlib.sha256(sample).hexdigest() != entry["sha256"]:
                    raise RuntimeError("Timing sample source mismatch")
                lengths = cuts(binary, c, entry["path"])
                check_lengths(lengths, entry["size_bytes"], c)
                if len(lengths) != timing_files[i]["chunks"] or boundary_digest(lengths) != timing_files[i]["boundary_digest"]:
                    raise RuntimeError("Independent timing sample boundary mismatch")
    oracle_digest = None
    if requests:
        raw = directory / ("selected-go-summaries.jsonl" if args.go_oracle_summary else "selected-go-oracles.jsonl")
        oracle(requests, raw)
        responses = [json.loads(line) for line in raw.read_text().splitlines()]
        if len(responses) != len(requests):
            raise RuntimeError("Missing selected oracle responses")
        for response, expected in zip(responses, oracle_expected, strict=True):
            if response["sha256"] != expected["input_sha256"]:
                raise RuntimeError("Oracle input hash mismatch")
            if expected["summary_only"]:
                if (response["lengths_sha256"] != expected["lengths_sha256"] or
                    response["fingerprints_sha256"] != expected["fingerprints_sha256"] or
                    response.get("chunks", 0) != expected["chunks"]):
                    raise RuntimeError("Selected full-input C++/Go summary mismatch")
            else:
                if unpack(Path(expected["lengths_path"]).read_bytes()) != response["lengths"]:
                    raise RuntimeError("Selected C++/Go boundary mismatch")
                hashes = Path(expected["fingerprints_path"]).read_text().splitlines()
                if [line.split(",")[0] for line in hashes] != response["chunk_sha256"]:
                    raise RuntimeError("Selected C++/Go fingerprint mismatch")
        oracle_digest = sha(raw)
    summary = {"pass": True, "results_sha256": sha(args.results), "rows": len(result["records"]),
               "repeats": repeats, "mean_matches": sum(r.get("mean_match_pass", False) for r in result["records"]),
               "selected_go_cases": len(requests), "selected_go_oracles_sha256": oracle_digest,
               "source_sha256": sha(Path(__file__))}
    if requests:
        import subprocess
        summary["oracle_source_sha256"] = sha(HERE / "oracle/main.go")
        summary["go_version"] = subprocess.check_output(["go", "version"], text=True).strip()
    scratch.cleanup()
    output.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
