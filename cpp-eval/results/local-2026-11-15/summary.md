# C++ local evaluation

Real-file prefix smoke evaluation; same-corpus mean matching.

Target mean: 8192 B; tolerance: 1.0%; input bytes: 6,291,456.

Resident loop throughput is decimal MB/s. Fixed-minimum sweep rows are not mean matched.

| Case | Series | Mean B | Match | Saving % | Median MB/s | Min–max MB/s |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| repmax-optimized-h-zero | matched-mean | 8192.00 | pass | 23.958 | 153078.88 | 140551.35–163802.33 |
| repmax-reference-h-zero | matched-mean | 8192.00 | pass | 23.958 | 218754.46 | 191421.28–232131.62 |
| repmax-optimized-h-n | matched-mean | 8160.12 | pass | 40.860 | 2302.90 | 1782.72–2696.30 |
| repmax-reference-h-n | matched-mean | 8160.12 | pass | 40.860 | 1572.68 | 1456.51–1658.83 |
| repmax-optimized-h-sync | matched-mean | 8192.00 | pass | 42.924 | 1481.69 | 1109.80–1867.83 |
| repmax-reference-h-sync | matched-mean | 8192.00 | pass | 42.924 | 700.01 | 623.94–803.17 |
| repmax-optimized-h-8n | matched-mean | 8170.72 | pass | 43.229 | 1635.45 | 1126.63–2065.93 |
| repmax-reference-h-8n | matched-mean | 8170.72 | pass | 43.229 | 770.20 | 258.16–791.47 |
| native-ae | matched-mean | 8181.35 | pass | 25.674 | 1578.85 | 1517.84–1673.75 |
| native-ram | matched-mean | 8192.00 | pass | 23.946 | 1215.91 | 1101.42–1231.76 |
| native-fastcdc | matched-mean | 8213.39 | pass | 40.708 | 1289.19 | 570.85–1352.11 |
| native-rabin | matched-mean | 8192.00 | pass | 41.519 | 130.02 | 33.53–138.44 |
| fixed | matched-mean | 8192.00 | pass | 23.958 | 2961335.66 | 113876.76–3183467.86 |
| repmax-fixed-min-h-zero | fixed-minimum | 6168.09 | n/a | 24.512 | 118597.70 | 109870.63–132654.60 |
| repmax-fixed-min-h-n | fixed-minimum | 8987.79 | n/a | 40.355 | 2945.29 | 2528.69–3037.27 |
| repmax-fixed-min-h-sync | fixed-minimum | 8213.39 | n/a | 42.930 | 1625.79 | 1306.32–2007.69 |
| repmax-fixed-min-h-8n | fixed-minimum | 8245.68 | n/a | 43.214 | 1662.83 | 1284.15–2159.01 |

These are comparisons of named C++ implementations. Native FastCDC uses its shipped table/masks/cut convention; it is not boundary-equivalent to Go FastCDC. Rows failing the mean audit are excluded from matched-mean conclusions.

Throughput divides logical input bytes by loop time. Fixed-size and h=0 controls skip most or all byte inspection, so their rates are not memory-scan bandwidth.

The RepMax reference is a correctness/implementation control. Prefix dedup savings do not establish full-workload quality. Full Go/C++ parity, held-out calibration and remote measurements remain separate acceptance stages.
