# CloudLab deadline pilot — 2026-11-23

The goal is to reproduce and assess Ed Schouten's *Content-Defined Chunking with tight chunk size bounds* (August 2026), bundled as papers/cdc.pdf. The machine reservation ends at noon. The planned two-workload, seven-target matrix could not finish; this report covers only the completed, audited cases below.

[Figures PDF](figures/figures.pdf) · [Every measured row](all-rows.csv) · [Source last-pair metrics](source-last-pair.json)

## Completed scope

Both full real datasets are measured: six packaged, internally compressed VMDKs (2,481,613,312 bytes) and four official uncompressed Linux tars (5,687,787,520 bytes). No raw conversion or tar normalization. Chunker resets per file; exact SHA-256/length indexing spans each corpus in manifest order. Counts and size distributions include duplicates and EOF tails.

VMDK: completed target 512 B, six matched-mean reference RepMax horizons, four scalar native baselines, fixed control, six separate fixed-minimum rows, and an untuned h=8n paper-mean row. Source: nine configurations frozen from the earlier 8 KiB VMDK-prefix pilot, transferred without tuning to Linux. Source settings are not calibrated on .100/.101 in this deadline protocol. The last-pair statistics use .102/.103 with an empty starting index under the same frozen pilot settings.

The primary RepMax implementation is reference C++. All native algorithms use -O3, disabled auto-vectorization, simd_mode=none and no LTO; byte-at-a-time reference/native bodies still differ in dispatch/inlining and scan policy. Optimized RepMax is used only for correctness parity, not timed in these cases. Baselines retain native Gear/masks/cut conventions and FastCDC norm=1/max=4×, different from the paper.

Machine: CloudLab AMD EPYC 7302P (16 cores/32 threads), 125 GiB RAM, Ubuntu 22.04, GCC 11.4.0. VMDK measurements/audit use CPU 2; source measurements/audit use CPU 4. Go 1.27.3 supplies correctness oracles only. CPU frequency, SMT and OS cache are not controlled. Full inventory and build commands are preserved in [machine-environment.json](machine-environment.json) and raw result build metadata.

Quality x = total input bytes / all emitted chunks before deduplication. Y = dimensionless deduplication ratio 1 − unique bytes/input bytes, matching the pinned benchmark [eval_dedup.R lines 42–43](https://github.com/mrd0ll4r/cdc-bench/blob/fce34df9/plotting/eval_dedup.R#L42-L43). Figure 3/Section 6.1 of the paper specifies the observed-mean x-axis. × marks a mean outside ±1% of that case's target; retain these rows and exclude them from matched-mean claims. No seven-target quality curve is claimed.

Timing covers resident next-cut loops, dispatch, bounds checks and a boundary digest; excludes I/O, buffer movement, reset/construction, SHA-256, indexing and output. VMDK timings use full files; source timings use 12 recorded 4 MiB crops (start/center/end of every tar), each treated as its own file. Five shuffled repeats follow warmup and at least 20 ms accumulated loops. Source timing boundaries/means differ from full-file quality and are separately retained and independently reconstructed. Deadline work, audits and artifact transfer overlap on the host: timings are descriptive, not a controlled competitive ranking or directly comparable across these panels.

## Measurements

### Full packaged VMDKs, target 512 B

Independent full-file/Go audit passes 18 rows, 5 timing repeats and 66 distinct full-input RepMax parameter cases.

| Case | Series | Mean B | Target gate | Count | Variance B² | Std B | CV | Dedup ratio | Median MB/s | Min–max MB/s |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| repmax-reference-h-zero | matched-mean | 512.00 | pass | 4846901 | 0.00 | 0.00 | 0.0000 | 0.490121 | 3206.92 | 3156.26–3241.05 |
| repmax-reference-h-n | matched-mean | 511.42 | pass | 4852416 | 9889.75 | 99.45 | 0.1945 | 0.498106 | 1181.58 | 1178.64–1183.06 |
| repmax-reference-h-sync | matched-mean | 511.38 | pass | 4852824 | 11760.86 | 108.45 | 0.2121 | 0.500305 | 714.23 | 707.43–714.91 |
| repmax-reference-h-4n | matched-mean | 511.56 | pass | 4851029 | 11661.63 | 107.99 | 0.2111 | 0.500438 | 657.20 | 656.45–657.76 |
| repmax-reference-h-8n | matched-mean | 511.56 | pass | 4851079 | 11659.55 | 107.98 | 0.2111 | 0.500441 | 656.52 | 656.12–656.90 |
| repmax-reference-h-16n | matched-mean | 511.56 | pass | 4851079 | 11659.55 | 107.98 | 0.2111 | 0.500441 | 656.54 | 656.36–656.95 |
| native-ae | matched-mean | 512.54 | pass | 4841784 | 19722.31 | 140.44 | 0.2740 | 0.501711 | 1313.86 | 1310.10–1315.46 |
| native-ram | matched-mean | 511.62 | pass | 4850488 | 78726.48 | 280.58 | 0.5484 | 0.500819 | 1542.96 | 1537.55–1546.54 |
| native-fastcdc | matched-mean | 550.10 | FAIL | 4511199 | 101307.30 | 318.29 | 0.5786 | 0.496676 | 1629.37 | 1623.98–1630.03 |
| native-rabin | matched-mean | 511.68 | pass | 4849966 | 213468.79 | 462.03 | 0.9030 | 0.506150 | 193.92 | 172.04–200.33 |
| fixed | matched-mean | 512.00 | pass | 4846901 | 0.00 | 0.00 | 0.0000 | 0.490121 | 152790.72 | 152618.37–153083.36 |
| repmax-fixed-min-h-zero | fixed-minimum | 384.00 | n/a | 6462533 | 0.02 | 0.13 | 0.0003 | 0.299930 | 3324.67 | 3148.65–3361.80 |
| repmax-fixed-min-h-n | fixed-minimum | 574.66 | n/a | 4318433 | 12441.13 | 111.54 | 0.1941 | 0.496874 | 1214.14 | 1202.55–1216.48 |
| repmax-fixed-min-h-sync | fixed-minimum | 511.38 | n/a | 4852824 | 11760.86 | 108.45 | 0.2121 | 0.500305 | 714.38 | 713.68–714.93 |
| repmax-fixed-min-h-4n | fixed-minimum | 512.89 | n/a | 4838511 | 11720.71 | 108.26 | 0.2111 | 0.500398 | 657.42 | 656.70–657.71 |
| repmax-fixed-min-h-8n | fixed-minimum | 512.88 | n/a | 4838551 | 11718.81 | 108.25 | 0.2111 | 0.500401 | 656.63 | 650.29–657.14 |
| repmax-fixed-min-h-16n | fixed-minimum | 512.88 | n/a | 4838551 | 11718.81 | 108.25 | 0.2111 | 0.500401 | 656.70 | 655.99–656.99 |
| repmax-paper-h8 | paper-prediction | 511.56 | n/a | 4851079 | 11659.55 | 107.98 | 0.2111 | 0.500441 | 656.53 | 655.80–656.78 |

Whole-file control deduplication ratio: 0.000000. Fixed/h=0 logical rates skip most byte inspection and are not scan bandwidth.

### Full Linux tars, frozen nominal 8 KiB settings

Independent full-file/Go audit passes 9 rows, 5 timing repeats and 16 distinct full-input RepMax parameter cases.

| Case | Series | Mean B | Target gate | Count | Variance B² | Std B | CV | Dedup ratio | Median MB/s | Min–max MB/s |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| repmax-reference-h-zero | frozen-parameters | 8192.02 | pass | 694308 | 108.74 | 10.43 | 0.0013 | 0.048380 | 127471.39 | 126832.54–128090.40 |
| repmax-reference-h-n | frozen-parameters | 8417.46 | FAIL | 675713 | 2675917.79 | 1635.82 | 0.1943 | 0.545758 | 1566.52 | 1564.63–1568.26 |
| repmax-reference-h-sync | frozen-parameters | 8161.61 | pass | 696895 | 2988273.89 | 1728.66 | 0.2118 | 0.552446 | 868.89 | 868.27–871.18 |
| repmax-reference-h-8n | frozen-parameters | 8181.15 | pass | 695231 | 2982670.08 | 1727.04 | 0.2111 | 0.552597 | 793.88 | 793.66–794.40 |
| native-ae | frozen-parameters | 9139.74 | FAIL | 622314 | 4601868.96 | 2145.20 | 0.2347 | 0.513073 | 1591.88 | 1587.52–1600.25 |
| native-ram | frozen-parameters | 11311.46 | FAIL | 502834 | 53113056.08 | 7287.87 | 0.6443 | 0.449394 | 1631.82 | 1630.91–1632.78 |
| native-fastcdc | frozen-parameters | 9832.74 | FAIL | 578454 | 39922400.78 | 6318.42 | 0.6426 | 0.496499 | 1804.22 | 1803.95–1804.51 |
| native-rabin | frozen-parameters | 11770.16 | FAIL | 483238 | 81155336.38 | 9008.63 | 0.7654 | 0.493968 | 233.43 | 227.68–233.50 |
| fixed | frozen-parameters | 8191.98 | pass | 694312 | 108.74 | 10.43 | 0.0013 | 0.048381 | 2416356.92 | 2399113.91–2418510.28 |

Whole-file control deduplication ratio: 0.000000. Fixed/h=0 logical rates skip most byte inspection and are not scan bandwidth.

## Figures

![quality](figures/quality.png)

![variance](figures/variance.png)

![throughput](figures/throughput.png)

![cdf-bytes](figures/cdf-bytes.png)

![cdf-normalized](figures/cdf-normalized.png)

## Fixed-minimum VMDK horizon diagnostic

[Exact boundary overlap and marginal ratios](horizon-analysis.json). All six policies use n=384; observed means differ. EOF boundaries are excluded from overlap. These data describe a quality/cost tradeoff at one minimum, not an optimal universal horizon or a hashed-byte access distribution.

| Horizon | Observed mean B | Dedup ratio | Internal-boundary Jaccard vs previous | Marginal ratio pp |
| --- | ---: | ---: | ---: | ---: |
| zero | 384.00 | 0.299930 | n/a | n/a |
| n | 574.66 | 0.496874 | 0.001021 | +19.694440 |
| sync | 511.38 | 0.500305 | 0.441525 | +0.343118 |
| 4n | 512.89 | 0.500398 | 0.928446 | +0.009307 |
| 8n | 512.88 | 0.500401 | 0.999443 | +0.000258 |
| 16n | 512.88 | 0.500401 | 1.000000 | +0.000000 |

## Relation to the paper

| Claim | Classification and evidence |
| --- | --- |
| RepMax [n,2n) bounds / EOF behavior | Reproduced on tested full inputs, independently validated with exact Go simple/optimized length/fingerprint parity. |
| Parking-constant mean prediction | VMDK untuned h=8n row tests finite-horizon behavior at one target. Source frozen settings add transfer evidence. This is not an infinite-horizon RecMax proof or a seven-target reproduction. |
| Quality superiority in Section 6.1 | Not directly comparable: paper uses full CODE (244 tarballs), DEB (62 images), LNX/WEB, RecMax and different normalized-Gear baselines; this pilot has smaller related workloads and limited common means. |
| Theoretical CDF deviation <0.8% | Not reproduced: empirical CDFs are retained, but no theoretical parking-distribution subtraction is performed. |
| Section 6.4 horizon access probabilities | Not reproduced: no access counters; VMDK fixed-minimum rows support a separate boundary/quality tradeoff study. No optimal horizon is established. |
| Section 6.6 speed / per-hashed-byte comparison | Not directly comparable: reference C++/EPYC, deadline interference, native FastCDC settings and sampled source timing differ from unrolled Go 1.26.5/M3 Pro/CODE. No hashed-byte counts. |

The remaining common targets, separate source calibration, broader horizon studies, and controlled repeat runs require another reservation. The original frozen local prefix pilot is preserved. No DedupBench integration decision is implied.

Raw results, manifests, source bundles/patches, exact histograms, lengths, fingerprints, commands, build/toolchain metadata and audits are retained in the linked raw artifact directory. The stopped broad driver does not have a full-matrix complete.json; do not treat its partial plan as completed. Preflight passed 2,933 RepMax cases and 304 native stream cases per signed/unsigned/sanitizer build, plus Go tests/vet. Source deadline protocol and exact crop identities are in source-deadline-8192/protocol.json and results.json.

Raw evidence: [artifact directory](../../artifacts/cloudlab-2026-11-23/remote-results/) · [export integrity](export-integrity.json) · [deadline protocol](../../REMOTE.md).
