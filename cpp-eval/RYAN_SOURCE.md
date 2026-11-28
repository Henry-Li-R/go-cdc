# Shared implementation source: Ryan's DedupBench contribution

Reviewed 2026-11-28 in response to the user's request for more consistent and
reproducible comparisons with their collaborator. **Use a shared, pinned source
composition with independent validation.** As of 2026-11-28 the runner can use
those classes: `build.py --shared-ports` defines `SHARED_MAXCDC_PORTS`, so
`repmax-reference` and `maxcdc-reference` mean Ryan's classes in `-shared` binaries
(independent ports remain in ordinary builds as cross-checks; `repmax-optimized`
is ours). `test_shared.py` compared shared vs independent vs Go in three build
modes (4,536 comparisons each, no mismatches). The 2026-11-28 CloudLab session
used the `-shared` binaries. The checklist below is kept as the original plan.

## What this repository actually provides

[ryanwng/dedupbench](https://github.com/ryanwng/dedupbench/tree/fe9ebb8b6891743c65b2d9f86561627dea2ae549)
at commit `fe9ebb8b6891743c65b2d9f86561627dea2ae549` contains a README, four
MaxCDC/RepMaxCDC source/header files, and `maxcdc-cpp-port.patch`. It is a patch
bundle, not a complete DedupBench checkout. Configuration/driver registration
and example configs are supplied by the patch.

The [README](https://github.com/ryanwng/dedupbench/blob/fe9ebb8b6891743c65b2d9f86561627dea2ae549/README.md)
identifies upstream base `8e2697c` and the simple Go reference algorithm. Full
pins verified during this review:

| Component | Identity |
| --- | --- |
| Upstream base | `8e2697cbf6332ac5da6dc615bfab82a720e820e4` |
| Ryan contribution | `fe9ebb8b6891743c65b2d9f86561627dea2ae549` |
| Contribution patch Git blob | `54d2750a1d614f017ce171b8b1cbc736a18ad34f` |
| Contribution patch SHA-256 | `55328962e212f3d2bf3c906f28f701d9e9efaf8faca0bc0ed6fedec74cadc314` |
| Retained baseline corrections SHA-256 | `d8527c9c227dc4dd4af84b485aa0c8e2d709b826caef82b8992b40a69c2c7a54` |

The correction patch is tracked as
[preparation/ryan-baseline-corrections.patch](preparation/ryan-baseline-corrections.patch).
It captures only three existing fixes from our sibling DedupBench checkout
`0f9f3bf46e604eb7c6956f46e73021e0d833f2f1`, relative to the stated upstream base:

- AE interprets input bytes as unsigned before ordering them.
- FastCDC uses unsigned byte indices into its Gear table.
- `chunk_stream` resizes its vector before using its storage, replacing `reserve`.

The raw old-base streaming path reproduced an ASan **container-overflow** on a
one-byte input. This is a measured failure of that precise old-base/checker
composition. The byte fixes also matter for platform/char-mode consistency;
their effect on every collaborator's earlier run has not been established.
Nothing here proves which base, fixes or compiler Ryan actually used for earlier
figures. Preserve the fixes and establish a common revision, rather than reverting
to the older base solely to match a name.

## Local compatibility checks

The contribution patch applies cleanly both to the stated upstream base and to
our current sibling checkout. All 256 literal Gear words match this repository.
An isolated candidate composed of **upstream base + Ryan patch + baseline
corrections** passed:

- 336 parameter/input cases spanning RepMax horizons 0,n,2(n−1),8n; MaxCDC
  max/min 1,2.5,8; minima 64,257,6124; empty/short/n/2n/refill/EOF edges;
  random and high-bit periodic data.
- 1,344 boundary comparisons: both ports, regular `-O3` and ASan/UBSan `-O1`,
  resident next-cut and upstream `chunk_stream` paths, compared with both Go
  implementations. Streaming chunk SHA-256 values match too.

[The review record](preparation/ryan-source-review.json) records pins, hashes,
scope and failures. Generated checker/adapter sources, build commands, fixtures,
Go oracles, corrected source tree, summary and failing sanitizer log are retained
under ignored `cpp-eval/artifacts/ryan-source-review-2026-11-28/` in the current
workspace. Preserve that directory separately if transporting the evidence.
These are finite local tests, not an official full-driver build, full-workload
audit, timing result, complete integration, or mathematical equivalence proof.

The example named `recmaxcdc_8kb.conf` chooses
`h=buffer_size−2*min`, with a fixed finite buffer. Treat it as **finite-horizon
RepMax**. It is not general RecMax merely because the horizon fills the buffer;
the whole-file RecMax algorithm/paper claims require separate evidence.

## Reconstruct the candidate without modifying the sibling checkout

Use a fresh ignored directory. The following commands stage source only; they do
not reserve CloudLab, acquire datasets, install dependencies or execute experiments.

```sh
repo_root="$PWD"
shared_source="$repo_root/cpp-eval/artifacts/shared-dedupbench"
ryan_patch="$repo_root/cpp-eval/artifacts/ryan-maxcdc-cpp-port.patch"
git clone https://github.com/UWASL/dedup-bench.git "$shared_source"
git -C "$shared_source" checkout --detach 8e2697cbf6332ac5da6dc615bfab82a720e820e4
curl --fail --location --output "$ryan_patch" \
  https://raw.githubusercontent.com/ryanwng/dedupbench/fe9ebb8b6891743c65b2d9f86561627dea2ae549/maxcdc-cpp-port.patch
python3 -c 'import hashlib,pathlib,sys; assert hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest()=="55328962e212f3d2bf3c906f28f701d9e9efaf8faca0bc0ed6fedec74cadc314"' "$ryan_patch"
git -C "$shared_source" apply --check "$ryan_patch"
git -C "$shared_source" apply "$ryan_patch"
git -C "$shared_source" apply --check "$repo_root/cpp-eval/preparation/ryan-baseline-corrections.patch"
git -C "$shared_source" apply "$repo_root/cpp-eval/preparation/ryan-baseline-corrections.patch"
git -C "$shared_source" diff --check
```

Record both patch hashes, all source hashes and dirty status; `rev-parse HEAD`
alone identifies only the unpatched base. Building the official framework still
requires its dependencies; our local review compiled the two classes and common
streaming/config/hash code with a small checker, not every framework executable.

## Required before the next measurement

1. Establish the actual common upstream base, fixes and patch revision for the
   collaborator comparison. The pinned composition above is our verified
   candidate, not a claim about Ryan's unprovided run manifests.
2. Wire the shared `MaxCDC_Chunking` and `RepMaxCDC_Chunking` into our ordinary
   resident runner and calibration/quality passes, and record their source pins.
   Current `build.py --dedupbench` links native baselines but does not select
   these contributed classes; `runner.cpp` still constructs our independent
   reference ports. Keep the optimized RepMax implementation study distinct.
3. Preserve configuration semantics: explicit min/max/horizon, table, tie and
   EOF behavior; safe arithmetic/ranges; adequate logical lookahead and actual
   stream buffer initialization. A common **physical** buffer must not expand a
   native algorithm's declared **logical** search window. AE in particular has
   no constructor maximum; name its bound explicitly. Revalidate refill behavior.
4. Re-run full conformance/preparation checks, including high-bit data, native
   signed/unsigned-char behavior, tails, short reads and both Go oracles. Update
   ordinary/instrumented source parity and untimed work injection sites for the
   shared ports. Changing source invalidates the old source-bound proofs.
5. Keep common means, dataset checksums/order, calibration split, policy settings,
   scalar/SIMD modes, compiler flags and timing scope frozen. Re-run resource
   pilots on the actual host before admitting the matrix.

Using the same algorithm source removes a source of implementation divergence.
It does not make different datasets, nominal means, bounds, timing methods or
hardware directly comparable. Official DedupBench per-cut timers and end-to-end
rates are separate from the prepared resident-loop timing scope; report each
explicitly if both are measured. Retain the previous independent ports as
correctness cross-checks rather than silently mixing their timings into a
shared-source result set. This preparation has not started a CloudLab run or
modified the sibling checkout.
