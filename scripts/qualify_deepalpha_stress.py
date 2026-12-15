"""Compare the lightweight moving-block sampler with the upstream MIT library."""
import argparse
import json
import math

from services.velia_deepalpha_stress import (BLOCK, HORIZON, PATHS, SEED,
    moving_block_indices, path_drawdown_pct, quantile)


def run_reference():
    from tsbootstrap import MovingBlock, bootstrap
    from importlib.metadata import version

    # Synthetic, correlated inputs; no market data or external requests.
    pair = [
        [math.sin(i/8)*.012 + (.023 if i % 17 == 0 else -.004),
         math.sin(i/8)*.017 + (.011 if i % 19 == 0 else -.003)]
        for i in range(256)
    ]
    proxy = [sum(row)/2 for row in pair]
    # The reference returns full-length paths. Only the first 30 aligned dates
    # are needed; both asset columns are gathered by the same index.
    result = bootstrap(pair, method=MovingBlock(block_length=BLOCK),
                       n_bootstraps=PATHS, random_state=SEED)
    indices = result.indices()
    if indices is None or len(indices) != PATHS:
        raise RuntimeError("reference indices unavailable")
    reference, local = [], []
    for path, ours in zip(indices, moving_block_indices(len(pair)), strict=True):
        ids = [int(i) for i in path[:HORIZON]]
        if len(ids) != HORIZON or any(i<0 or i>=len(pair) for i in ids):
            raise RuntimeError("invalid reference sample")
        if any(ids[i] != ids[i-1]+1 for i in range(1,HORIZON) if i % BLOCK):
            raise RuntimeError("reference no longer returns synchronized moving blocks")
        reference.append(path_drawdown_pct(proxy, ids))
        local.append(path_drawdown_pct(proxy, ours))
    quantiles = {"reference_p10_pct":quantile(reference,.1), "local_p10_pct":quantile(local,.1),
                 "reference_median_pct":quantile(reference,.5), "local_median_pct":quantile(local,.5)}
    # Independent reproducible pseudorandom streams, not exact per-path equivalence.
    tolerance = 3.0
    if max(abs(quantiles[f"reference_{k}_pct"] - quantiles[f"local_{k}_pct"]) for k in ("p10","median")) > tolerance:
        raise RuntimeError("reference disagreed outside synthetic tolerance")
    return {"status":"passed", "fixture":"synthetic_pair_v1", "reference":version("tsbootstrap"),
            "paths":PATHS, "block_days":BLOCK, "horizon_days":HORIZON,
            "tolerance_percentage_points":tolerance, **quantiles}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(run_reference(), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
