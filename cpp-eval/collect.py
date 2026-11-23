#!/usr/bin/env python3
"""Monitor an authorized remote run and collect its evidence without copying datasets.

The host is supplied at invocation; no access credentials are stored in source.
Metadata is collected periodically; all raw result artifacts are collected once
the driver succeeds or stops. Remote sources and datasets are preserved.
"""
import argparse
import datetime
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import time


PROBE = """
import json, os, pathlib, sys
base = pathlib.Path(sys.argv[1])
out = base / 'results'
audited = sorted(p.parent.name for p in out.glob('*-*/audit-go-summary.json') if p.parent.name.startswith(('vmdk-', 'source-')))
complete = (out / 'complete.json').exists()
alive = False
pid_path = out / 'driver.pid'
if pid_path.exists():
    try:
        os.kill(int(pid_path.read_text()), 0)
        alive = True
    except ProcessLookupError:
        pass
log = out / 'experiment.log'
tail = log.read_text(errors='replace').splitlines()[-5:] if log.exists() else []
print(json.dumps(dict(complete=complete, alive=alive, audited=audited, log_tail=tail)))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="SSH destination already authorized by the user")
    parser.add_argument("--remote-base", default="/local/repmax-eval")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--once", action="store_true", help="Collect one metadata snapshot and exit; useful to validate access")
    args = parser.parse_args()
    if args.host.startswith("-") or any(c.isspace() for c in args.host) or args.poll_seconds < 10:
        raise SystemExit("Invalid SSH destination/poll interval")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = out / "remote-results"
    results.mkdir(exist_ok=True)
    status = out / "STATUS.md"
    failures = 0
    while True:
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            remote_command = "python3 -c " + shlex.quote(PROBE) + " " + shlex.quote(args.remote_base)
            raw = subprocess.check_output(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
                                           args.host, remote_command], text=True, timeout=45)
            state = json.loads(raw)
            terminal = state["complete"] or not state["alive"]
            if shutil.disk_usage(out).free < 50*1024**3 and terminal:
                raise RuntimeError("Need 50 GiB free for conservative raw-artifact collection budget")
            command = ["rsync", "-a", "--partial", "--timeout=120"]
            if not terminal:
                command += ["--include=*/", "--include=*.json", "--include=*.md", "--include=*.log", "--exclude=*"]
            source = args.host+":"+shlex.quote(args.remote_base.rstrip("/")+"/results/")
            command += [source, str(results)+"/"]
            subprocess.run(command, check=True)
            label = "COMPLETE" if state["complete"] else "STOPPED — inspect remote logs" if terminal else "RUNNING"
            lines = ["# CloudLab experiment status", "", label, "", "Updated UTC: "+now, "",
                     f"Audited full workload/target cases: {len(state['audited'])}/14.", "",
                     "Goal: reproduce and assess the bundled RepMax paper. Primary comparison uses reference C++ RepMax on both full real workloads; seven targets, five timing repeats, scalar baselines, separate horizon and untuned paper-mean rows.", "",
                     "[Protocol](../../REMOTE.md) · [Local results](remote-results/)", ""]
            if state["complete"]:
                lines += ["[Report](remote-results/REPORT.md) · [Figures PDF](remote-results/figures/all-figures.pdf)", "",
                          "Remote completion marker and all raw result artifacts have been collected. Dataset payloads remain in their original local/remote data directories.", ""]
            elif not terminal:
                lines += ["Metadata is mirrored here periodically. Complete raw boundaries/fingerprints and figures will be collected when the remote driver finishes. No full-matrix result is claimed yet.", ""]
            lines += ["Recent remote driver log:", "", "```", *state["log_tail"], "```", ""]
            temporary = out / "STATUS.tmp"
            temporary.write_text("\n".join(lines))
            temporary.replace(status)
            (out / "collector-state.json").write_text(json.dumps(dict(state, checked_utc=now), indent=2)+"\n")
            print(now, label, f"audited={len(state['audited'])}/14", flush=True)
            failures = 0
            if terminal or args.once:
                return
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
            failures += 1
            print(now, "Collection attempt failed:", error, flush=True)
            (out / "collector-error.txt").write_text(now+"\n"+str(error)+"\n")
            if args.once or failures >= 60:
                raise
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    main()
