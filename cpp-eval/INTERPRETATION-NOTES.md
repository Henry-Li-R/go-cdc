# Amendment to interpretation of the 2026-11-23 deadline pilot

This note supplements [the frozen report](results/cloudlab-2026-11-23/REPORT.md).
It does not change its raw JSON, histograms, audit files, figures or source
snapshots. Those audits verify the behavior of the recorded harness, not an
assertion that every recorded setup is an unconstrained native algorithm.

During next-session preparation, code inspection identified an additional
boundary-policy confound. The historical evaluator set each native method's
lookahead to `4*target`, independently of its calibrated nominal parameter.
The native method receives only that window, so the harness can cut earlier
than its configuration's nominal maximum would permit.

For the frozen Linux Rabin row, nominal=16,384 B and native maximum=65,536 B,
while harness lookahead=32,768 B. Its saved histogram indeed ends at 32,768 B.
This is evidence for **Rabin under the recorded additional window cap**, not
the uncapped declared 64-KiB policy. In the VMDK RAM row, nominal=527 B,
native maximum=2,108 B, but lookahead=2,048 B. Size, quality and throughput
comparisons inherit that restriction. The exact magnitude of the effect on
each real corpus has not been remeasured.

New policy construction gives RAM/FastCDC/Rabin their complete declared maximum,
independently of the desired comparison target. AE's 4×nominal search cap is
explicitly named because that implementation lacks its own maximum. The
buffered harness also presents only the declared logical window even when
physical capacity is larger. A constant-byte Rabin regression demonstrates that
the historical extra cap can change boundaries; random/native-stream parity
and capacity tests verify the new behavior. The historical deadline script
explicitly requests legacy lookahead when rerun, preserving its old protocol.

This strengthens the earlier fairness limitation: Linux means already differed
because frozen VMDK-prefix parameters were transferred without recalibration;
some native policies also differed through harness-imposed bounds. Retain
unmatched rows and actual means. Do not infer algorithm-level quality rankings,
or attribute differences solely to an implementation's speed, from those rows.
Paper FastCDC/Gear settings and timing conditions remain distinct as documented
in the original report. The next comparison must record the whole boundary
policy and audit it, as well as matching observed means.
