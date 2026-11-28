#!/usr/bin/env python3
"""Hash an ordered file list into a source manifest, applying a predeclared size rule.

The first --calibration files are calibration inputs. Evaluation files then follow
in the given order until adding the next one would exceed --evaluation-cap-bytes
(at least one is always taken). Files beyond that are recorded as not used; no
content is inspected to choose them. Paths are stored relative to --path-base.
"""
import argparse
import json
import os
from pathlib import Path

from build import sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", type=Path, required=True, help="Text file: one path per line, in declared order")
    parser.add_argument("--path-base", type=Path, required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--semantics", required=True)
    parser.add_argument("--source-dataset", required=True)
    parser.add_argument("--calibration", type=int, required=True)
    parser.add_argument("--evaluation-cap-bytes", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new output manifest")
    paths = [Path(line) for line in args.list.read_text().split("\n") if line]
    base = args.path_base.resolve()
    chosen, skipped, evaluation_bytes = [], [], 0
    for i, path in enumerate(paths):
        size = (base/path).stat().st_size
        if i < args.calibration:
            chosen.append(path)
        elif not skipped and (evaluation_bytes == 0 or evaluation_bytes + size <= args.evaluation_cap_bytes):
            chosen.append(path)
            evaluation_bytes += size
        else:
            skipped.append(str(path))
    if len(chosen) <= args.calibration:
        raise SystemExit("No evaluation files fit")
    inputs = [{"dataset": args.source_dataset, "name": str(p), "path": str(p), "size_bytes": (base/p).stat().st_size,
               "sha256": sha(base/p)} for p in chosen]
    manifest = {"schema": 1, "source_dataset": args.source_dataset, "semantics": args.semantics,
                "size_rule": {"calibration_files": args.calibration, "evaluation_cap_bytes": args.evaluation_cap_bytes,
                              "evaluation_bytes": evaluation_bytes, "listed": len(paths), "not_used": skipped},
                "inputs": inputs, "path_resolution": f"Paths are relative to {base.name}; pass --path-base when preparing."}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(manifest, stream, indent=2)
        stream.write("\n")
    print(args.out, len(chosen), "files", evaluation_bytes, "evaluation bytes")


if __name__ == "__main__":
    main()
