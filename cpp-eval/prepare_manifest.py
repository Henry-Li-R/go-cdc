#!/usr/bin/env python3
"""Prepare disjoint session manifests from already acquired, checksum-pinned files."""
import argparse
import json
import os
from pathlib import Path

from build import ROOT, sha
from session import DATASETS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, required=True, help="Existing JSON with ordered inputs")
    parser.add_argument("--path-base", type=Path, default=ROOT, help="Resolve relative input paths against this directory")
    parser.add_argument("--dataset", choices=DATASETS, required=True)
    parser.add_argument("--source", required=True, help="Publisher/archive URL or pinned provenance reference")
    parser.add_argument("--representation", required=True)
    parser.add_argument("--scope", required=True, help="Explicitly identify full collection, related subset, or diagnostic")
    parser.add_argument("--family", action="append", default=[], help="Project/distro/site/appliance family; repeat as appropriate")
    parser.add_argument("--calibration-indices", required=True, help="Predeclared comma-separated zero-based indices")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new output manifest; preserve previous selections")
    source = json.loads(args.source_manifest.read_text())
    entries = source["inputs"]
    selected = {int(i) for i in args.calibration_indices.split(",")}
    if not selected or not selected.issubset(range(len(entries))) or len(selected) == len(entries):
        raise SystemExit("Choose nonempty, disjoint calibration and evaluation sets")
    groups = {"inputs": [], "calibration_inputs": []}
    for i, entry in enumerate(entries):
        path = Path(entry["path"])
        path = path if path.is_absolute() else args.path_base/path
        if path.stat().st_size != entry["size_bytes"] or sha(path) != entry["sha256"]:
            raise SystemExit("Source input checksum/size mismatch: "+str(path))
        copied = dict(entry, path=os.path.relpath(path.resolve(), args.out.parent.resolve()))
        groups["calibration_inputs" if i in selected else "inputs"].append(copied)
    if {e["sha256"] for e in groups["inputs"]} & {e["sha256"] for e in groups["calibration_inputs"]}:
        raise SystemExit("Selected train/test contents overlap")
    manifest = {"schema": 1, "dataset": args.dataset, "representation": args.representation,
                "scope": args.scope, "source": args.source, "families": args.family,
                "source_manifest": os.path.relpath(args.source_manifest.resolve(), args.out.parent.resolve()),
                "source_manifest_sha256": sha(args.source_manifest), "calibration_indices": sorted(selected),
                "selection": "Predeclared file selection; counts-only calibration, no evaluation-quality tuning", **groups}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(manifest, stream, indent=2)
        stream.write("\n")
    print(args.out)


if __name__ == "__main__":
    main()
