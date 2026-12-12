"""Offline KitNET qualification on fixed aggregate security counters only.

No network, persistence, online adaptation, chat data, or enforcement.
The caller must supply independently reviewed normal training/calibration rows.
"""
import math
import contextlib
import io

FEATURES = ("probe_blocked", "auth_rate_limited", "refresh_replay",
            "device_mismatch", "session_revoked", "agent_access_warning",
            "tool_policy_denied", "secret_scan_alert")
MAX_ROWS = 10000
MAX_COUNT = 1000000
MIN_TRAIN = 120
MIN_CALIBRATION = 60


def vector(row):
    if not isinstance(row, dict) or set(row) != set(FEATURES):
        raise ValueError("invalid_feature_schema")
    values = []
    for code in FEATURES:
        value = row[code]
        if type(value) is not int or not 0 <= value <= MAX_COUNT:
            raise ValueError("invalid_counter")
        values.append(math.log1p(value))
    return values


def rows(data, minimum):
    if not isinstance(data, list) or not minimum <= len(data) <= MAX_ROWS:
        raise ValueError("invalid_sample_count")
    return [vector(row) for row in data]


def qualify(train, calibration, evaluation):
    """Fit only approved baseline; calibrate threshold separately, then freeze."""
    train_x = rows(train, MIN_TRAIN)
    cal_x = rows(calibration, MIN_CALIBRATION)
    eval_x = rows(evaluation, 1)
    # Delayed import keeps numpy/scipy out of the HTTP service.
    import numpy as np
    from third_party.guardian_kitnet.KitNET import KitNET

    # Fixed semantic groups: edge, identity, agent and credential events.
    with contextlib.redirect_stdout(io.StringIO()):
        model = KitNET(len(FEATURES), FM_grace_period=0,
                       AD_grace_period=len(train_x), feature_map=[[0, 1], [2, 3, 4], [5, 6], [7]])
        for sample in train_x:
            model.train(np.asarray(sample, dtype=np.float64))

    def score(sample):
        value = float(model.execute(np.asarray(sample, dtype=np.float64)))
        if not math.isfinite(value) or value < 0:
            raise ValueError("nonfinite_model_score")
        return value

    scores = sorted(score(sample) for sample in cal_x)
    # Empirical 99th-percentile threshold; no calibrated attack probability.
    threshold = max(1e-9, scores[math.ceil(.99 * len(scores)) - 1])
    flags = [score(sample) > threshold for sample in eval_x]
    return {"engine": "kitnet", "mode": "offline_qualification",
            "training_rows": len(train_x), "calibration_rows": len(cal_x),
            "evaluation_rows": len(eval_x), "flagged_rows": sum(flags),
            "flags": flags, "threshold": threshold,
            "automatic_remediation": False, "production_qualified": False}
