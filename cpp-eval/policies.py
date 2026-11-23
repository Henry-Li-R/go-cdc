"""Explicit boundary policies for new experiments (historical results stay frozen)."""
import math

HORIZONS = ("zero", "n", "sync", "4n", "8n", "16n")
ALGORITHMS = ("repmax", "maxcdc-reference", "native-ae", "native-ram",
              "native-fastcdc", "native-rabin", "fixed")


def parameters(algorithm, n, horizon, target, native_min=None, profile="native",
               maxcdc_ratio=2.5, legacy_lookahead=False):
    n = int(n)
    if n < 1 or profile not in ("native", "paper-fastcdc"):
        raise ValueError("Invalid size/policy profile")
    if algorithm.startswith("repmax"):
        if n < 64 or horizon not in HORIZONS:
            raise ValueError("RepMax requires n >= 64 and an explicit horizon")
        h = {"zero": 0, "n": n, "sync": 2*(n-1), "4n": 4*n,
             "8n": 8*n, "16n": 16*n}[horizon]
        return h, 2*n+h, None
    if algorithm == "maxcdc-reference":
        if n < 64 or not math.isfinite(maxcdc_ratio) or maxcdc_ratio < 1:
            raise ValueError("MaxCDC requires n >= 64 and maximum/minimum >= 1")
        maximum = max(n, round(n*maxcdc_ratio))
        return maximum, n+maximum, None
    if algorithm == "fixed":
        return 0, max(n, 4*target), None
    if algorithm not in ALGORITHMS or not algorithm.startswith("native-"):
        raise ValueError("Unknown algorithm: "+algorithm)
    if algorithm in ("native-ae", "native-ram") and n < 257:
        raise ValueError("Native AE/RAM require nominal size >= 257")
    if algorithm == "native-rabin" and n < 64:
        raise ValueError("Native Rabin requires nominal size >= 64")
    if algorithm == "native-fastcdc" and n < 512:
        raise ValueError("Native FastCDC requires nominal size >= 512")
    values = {"simd_mode": "none", "ae_extreme_mode": "max", "ae_avg_block_size": n,
              "ram_avg_block_size": n, "ram_max_block_size": 4*n,
              "fastcdc_min_block_size": max(1, n//4), "fastcdc_avg_block_size": n,
              "fastcdc_max_block_size": (8 if profile == "paper-fastcdc" else 4)*n,
              "fastcdc_normalization_level": 2 if profile == "paper-fastcdc" else 1,
              "fastcdc_disable_normalization": "false", "rabinc_window_size": 64,
              "rabinc_min_block_size": max(1, n//4), "rabinc_avg_block_size": n,
              "rabinc_max_block_size": 4*n}
    if native_min is not None:
        if algorithm not in ("native-fastcdc", "native-rabin") or not 1 <= native_min <= n:
            raise ValueError("Invalid explicit minimum override")
        prefix = "fastcdc" if algorithm == "native-fastcdc" else "rabinc"
        values[prefix+"_min_block_size"] = native_min
    # AE has no constructor maximum: 4*nominal is an explicitly named capped
    # policy. Other methods get their entire declared maximum, independent of
    # the desired comparison mean. An I/O buffer must not impose another cap.
    peek = (values["fastcdc_max_block_size"] if algorithm == "native-fastcdc" else 4*n)
    if legacy_lookahead:
        peek = 4*target
    return 0, peek, values


def validate_config(c, target):
    """Reconstruct policy settings without writing a config file."""
    h, peek, values = parameters(c["algorithm"], c["n"], c["horizon_policy"], target,
                                 c.get("native_min_override"), c.get("policy_profile", "native"),
                                 c.get("maxcdc_ratio", 2.5), c.get("legacy_lookahead", False))
    if (c["h"], c["peek"], c.get("native_config")) != (h, peek, values):
        raise ValueError("Saved configuration does not implement its declared policy")
    if values is not None:
        with open(c["config_path"]) as source:
            actual = dict(line.rstrip("\n").split("=", 1) for line in source if line.strip())
        if actual != {k: str(v) for k, v in values.items()}:
            raise ValueError("Native config file differs from the recorded policy")
