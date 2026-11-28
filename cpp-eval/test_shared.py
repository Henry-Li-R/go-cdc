#!/usr/bin/env python3
"""Cross-check the shared DedupBench MaxCDC/RepMaxCDC classes.

For every mode (signed char, unsigned char, ASan/UBSan) the shared-class runner
must produce exactly the boundaries of our independent ports (and the optimized
RepMax), through short reads and DedupBench's unchanged chunk_stream. The
ordinary-mode boundaries are also compared to the Go oracles, and the untimed
rolling-hash work counters must agree between the two source families.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import struct
import subprocess

from build import HERE, ROOT, build, sha
from evaluate import command, config, cuts
from verify import oracle

SIZES = (0, 1, 63, 64, 65, 127, 128, 255, 256, 257, 511, 512, 1023, 1024, 2047, 2048, 4095,
         4096, 6123, 6124, 12247, 12248, 12249, 16384, 40000, 65543, 300001)
PATTERNS = ("random", "zero", "ff", "periodic", "highbit", "blocks")


def sample(rng, size, pattern):
    if pattern == "random":
        return rng.randbytes(size)
    if pattern == "zero":
        return bytes(size)
    if pattern == "ff":
        return b"\xff" * size
    if pattern == "periodic":
        return (bytes(range(256)) * (size // 256 + 1))[:size]
    if pattern == "highbit":
        return bytes(0x80 | b for b in rng.randbytes(size))
    block = rng.randbytes(997)  # Repeats with sparse edits: exercises ties and rescans.
    data = bytearray((block * (size // 997 + 1))[:size])
    for _ in range(size // 5000):
        data[rng.randrange(size)] ^= 0xA5
    return bytes(data)


def configurations(directory, gear):
    result = []
    for n in (64, 257, 1024, 6124):
        for horizon in ("zero", "n", "sync", "8n"):
            result.append(config("repmax-reference", n, horizon, n, directory, gear))
        for ratio in (1, 2.5, 8):
            result.append(config("maxcdc-reference", n, "none", n, directory, gear, maxcdc_ratio=ratio))
    return result


def work(binary, c, path):
    return json.loads(subprocess.check_output(command(binary, "work", c, path), text=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dedupbench", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new --out directory")
    args.out.mkdir(parents=True)
    out = args.out.resolve()
    table = [int(v, 16) for v in re.findall(r"0x[0-9a-f]+", (ROOT / "gear_table.go").read_text())]
    assert len(table) == 256
    gear = out / "go-default-gear.bin"
    gear.write_bytes(struct.pack("<256Q", *table))
    rng = random.Random(20261128)
    samples = []
    for size in SIZES:
        for pattern in PATTERNS:
            data = sample(rng, size, pattern)
            path = out / f"{size}-{pattern}.bin"
            path.write_bytes(data)
            samples.append({"path": str(path), "size": size, "sha256": hashlib.sha256(data).hexdigest()})
    configs = configurations(out, gear)
    summary = {"samples": len(samples), "configs": len(configs), "modes": [], "oracle_comparisons": 0,
               "stream_comparisons": 0, "work_comparisons": 0, "dedupbench_commit": subprocess.check_output(
                   ["git", "rev-parse", "HEAD"], cwd=args.dedupbench, text=True).strip(),
               "dedupbench_status": subprocess.check_output(["git", "status", "--porcelain"], cwd=args.dedupbench, text=True)}
    reference = {}
    for sanitize, unsigned in ((False, False), (False, True), (True, False)):
        shared = build(sanitize, unsigned, args.dedupbench, shared_ports=True)
        independent = build(sanitize, unsigned, args.dedupbench)
        compared = 0
        for c in configs:
            optimized = dict(c, algorithm="repmax-optimized") if c["algorithm"] == "repmax-reference" else None
            for s in samples:
                expected = cuts(independent, c, s["path"], block=7)
                if cuts(shared, c, s["path"], block=7) != expected or cuts(shared, c, s["path"]) != expected:
                    raise SystemExit(f"Shared/independent mismatch {c['algorithm']} n={c['n']} h={c['h']} {s['path']}")
                if optimized and cuts(independent, optimized, s["path"]) != expected:
                    raise SystemExit("Optimized/reference mismatch")
                compared += 1
                if not sanitize and not unsigned:
                    reference[(json.dumps(c, sort_keys=True), s["sha256"], s["size"])] = expected
                # DedupBench's own chunk_stream on the shared class, not our driver loop.
                if s["size"] in (0, 1, 6124, 16384, 65543, 300001) and s["path"].endswith(("random.bin", "blocks.bin")):
                    stream = unpack_stream(subprocess.check_output(command(shared, "native-stream", c, s["path"])))
                    if stream != expected:
                        raise SystemExit("chunk_stream disagrees with resident cuts")
                    summary["stream_comparisons"] += 1
        summary["modes"].append({"sanitize": sanitize, "unsigned_char": unsigned, "comparisons": compared,
                                 "shared_sha256": sha(shared), "independent_sha256": sha(independent)})
    # Untimed work counters, from instrumented builds of both source families.
    shared_work = build(False, False, args.dedupbench, instrumented=True, shared_ports=True)
    independent_work = build(False, False, args.dedupbench, instrumented=True)
    for c in configs:
        for s in samples:
            if s["size"] in (0, 1, 4096, 65543, 300001) and s["path"].split("-")[-1] in ("random.bin", "blocks.bin"):
                a, b = work(shared_work, c, s["path"]), work(independent_work, c, s["path"])
                if a != b:
                    raise SystemExit(f"Work counters differ {c['algorithm']} n={c['n']} h={c['h']}: {a} vs {b}")
                summary["work_comparisons"] += 1
    # Go oracles for the same cases (ordinary build already equals the others).
    requests, keys = [], []
    for c in configs:
        maxcdc = c["algorithm"] == "maxcdc-reference"
        for s in samples:
            requests.append({"path": s["path"], "n": c["n"], "h": 0 if maxcdc else c["h"], "algorithm": "maxcdc" if maxcdc else "repmax",
                             "maximum": c["h"] if maxcdc else 0, "seed": None})
            keys.append((json.dumps(c, sort_keys=True), s["sha256"], s["size"]))
    raw = out / "go-oracle.jsonl"
    oracle(requests, raw)
    responses = [json.loads(line) for line in raw.read_text().splitlines()]
    if len(responses) != len(keys):
        raise SystemExit("Missing oracle responses")
    for response, key in zip(responses, keys, strict=True):
        if response["lengths"] != reference[key] and not (response["lengths"] == [] and reference[key] == []):
            raise SystemExit(f"Go oracle mismatch {key[0]} {key[2]}")
        summary["oracle_comparisons"] += 1
    summary["oracle_sha256"] = sha(raw)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "dedupbench_status"}, indent=2))


def unpack_stream(data):
    return [v[0] for v in struct.iter_unpack("<Q", data)]


if __name__ == "__main__":
    main()
