#!/usr/bin/env python3
"""Verify collected raw artifact bytes against the completed remote audit records."""
import argparse
import json
from pathlib import Path

from build import sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    base = args.directory.resolve()
    verified, cases = {}, {}
    for name in ("vmdk-512", "source-deadline-8192"):
        directory = base / name
        result_path, audit_path = directory / "results.json", directory / "audit-go-summary.json"
        result, audit = json.loads(result_path.read_text()), json.loads(audit_path.read_text())
        if not audit["pass"] or sha(result_path) != audit["results_sha256"]:
            raise RuntimeError("Collected result differs from its passing remote audit")
        oracle = directory / "selected-go-summaries.jsonl"
        if sha(oracle) != audit["selected_go_oracles_sha256"]:
            raise RuntimeError("Collected Go summary differs from audited bytes")
        for row in result["records"]:
            for entry in row["quality"]["files"]:
                i = entry["input_index"]
                for suffix, key in (("lengths.bin", "lengths_sha256"), ("sha256.txt", "fingerprints_sha256")):
                    path = directory / row["label"] / f"{i}.{suffix}"
                    digest = sha(path)
                    if digest != entry[key]:
                        raise RuntimeError("Raw export checksum mismatch: "+str(path))
                    verified[str(path.relative_to(base))] = digest
        cases[name] = {"results_sha256": sha(result_path), "audit_sha256": sha(audit_path),
                       "rows": len(result["records"]), "full_go_cases": audit["selected_go_cases"]}
    summary = {"pass": True, "scope": "Export integrity; remote audits establish metrics and complete input/Go parity",
               "cases": cases, "raw_files_checked": len(verified), "raw_file_sha256": verified,
               "verifier_source_sha256": sha(Path(__file__))}
    (base / "export-integrity.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k != "raw_file_sha256"}))


if __name__ == "__main__":
    main()
