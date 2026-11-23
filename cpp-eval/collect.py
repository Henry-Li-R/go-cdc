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
expected = 0
minimum_complete = False
export_bytes = 0
session_status = out / 'status.json'
if session_status.exists():
    session = json.loads(session_status.read_text())
    audited = sorted(session.get('completed', {}))
    expected = len(session['jobs'])
    complete = session.get('all_complete', False)
    minimum_complete = session.get('minimum_complete', False)
    export_bytes = session.get('export_bytes', 0)
elif (out / 'plan.json').exists():
    expected = len(json.loads((out / 'plan.json').read_text()).get('order', []))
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
print(json.dumps(dict(complete=complete, alive=alive, audited=audited, expected=expected,
                     minimum_complete=minimum_complete, export_bytes=export_bytes,
                     session=session_status.exists(), log_tail=tail)))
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
            required = max(1024**3, int(state.get("export_bytes", 0)*1.1))
            if shutil.disk_usage(out).free < required and terminal:
                raise RuntimeError("Insufficient local space for the recorded raw export budget")
            command = ["rsync", "-a", "--partial", "--timeout=120", "--exclude=dedup-index.sqlite3*"]
            if not terminal:
                command += ["--include=*/", "--include=*.json", "--include=*.md", "--include=*.log", "--exclude=*"]
            source = args.host+":"+shlex.quote(args.remote_base.rstrip("/")+"/results/")
            command += [source, str(results)+"/"]
            subprocess.run(command, check=True)
            label = ("COMPLETE" if state["complete"] else "MINIMUM COMPLETE — optional jobs unfinished"
                     if terminal and state.get("minimum_complete") else "STOPPED — inspect remote logs" if terminal else "RUNNING")
            lines = ["# CloudLab experiment status", "", label, "", "Updated UTC: "+now, "",
                     f"Audited cases/configuration jobs: {len(state['audited'])}/{state.get('expected', 0)}.", "",
                     "Goal: compare calibrated algorithms across the declared workloads and validate selected paper results. The frozen plan and completed audits define actual coverage; minimum completion is distinct from the optional full matrix.", "",
                     "[Protocol](../../REMOTE.md) · [Local results](remote-results/)", ""]
            if state["complete"]:
                report = "remote-results/report/REPORT.md" if state.get("session") else "remote-results/REPORT.md"
                figures = "remote-results/report/figures/figures.pdf" if state.get("session") else "remote-results/figures/all-figures.pdf"
                lines += [f"[Report]({report}) · [Figures PDF]({figures}) (generate the report before final collection)", "",
                          "Remote completion marker and all raw result artifacts have been collected. Dataset payloads remain in their original local/remote data directories.", ""]
            elif not terminal:
                lines += ["Metadata is mirrored here periodically. Complete raw boundaries/fingerprints and figures will be collected when the remote driver finishes. No full-matrix result is claimed yet.", ""]
            lines += ["Recent remote driver log:", "", "```", *state["log_tail"], "```", ""]
            temporary = out / "STATUS.tmp"
            temporary.write_text("\n".join(lines))
            temporary.replace(status)
            (out / "collector-state.json").write_text(json.dumps(dict(state, checked_utc=now), indent=2)+"\n")
            print(now, label, f"audited={len(state['audited'])}/{state.get('expected', 0)}", flush=True)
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
