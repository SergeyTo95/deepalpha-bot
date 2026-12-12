"""Offline, reviewed training dataset contract. No collector or runtime hook."""
from services.velia_guardian_anomaly import FEATURES, MAX_ROWS, MIN_TRAIN, MIN_CALIBRATION, vector

SCHEMA = "guardian-minute-v1"
PARTITIONS = ("training", "calibration", "evaluation")


def prepare_dataset(document):
    """Require one deployment scope, reviewed complete minutes, chronological splits.

    Scope and coverage are operator attestations, not proof of source completeness.
    Never infer idle observations from missing telemetry.
    """
    if not isinstance(document, dict) or set(document) != {"schema", *PARTITIONS}:
        raise ValueError("invalid_dataset_schema")
    if document["schema"] != SCHEMA:
        raise ValueError("unsupported_schema")
    prepared = {}
    labels = []
    previous = None
    for partition in PARTITIONS:
        records = document[partition]
        minimum = {"training": MIN_TRAIN, "calibration": MIN_CALIBRATION, "evaluation": 2}[partition]
        if not isinstance(records, list) or not minimum <= len(records) <= MAX_ROWS:
            raise ValueError("invalid_partition_size")
        prepared[partition] = []
        for record in records:
            if not isinstance(record, dict) or set(record) != {"minute_utc", "coverage", "label", "counts"}:
                raise ValueError("invalid_record")
            minute = record["minute_utc"]
            if type(minute) is not int or minute < 0 or minute % 60 != 0:
                raise ValueError("invalid_minute")
            if previous is not None and minute <= previous:
                raise ValueError("duplicate_or_unordered_minute")
            previous = minute
            coverage = record["coverage"]
            if not isinstance(coverage, dict) or set(coverage) != set(FEATURES) or not all(v is True for v in coverage.values()):
                raise ValueError("incomplete_coverage")
            label = record["label"]
            if partition != "evaluation" and label != "normal":
                raise ValueError("unreviewed_baseline")
            if partition == "evaluation":
                if label not in ("normal", "anomaly"):
                    raise ValueError("invalid_evaluation_label")
                labels.append(label)
            vector(record["counts"])
            prepared[partition].append(dict(record["counts"]))
    if set(labels) != {"normal", "anomaly"}:
        raise ValueError("evaluation_requires_both_classes")
    return prepared, labels


def metrics(flags, labels):
    if len(flags) != len(labels) or not labels or any(type(f) is not bool for f in flags):
        raise ValueError("invalid_results")
    if set(labels) != {"normal", "anomaly"}:
        raise ValueError("evaluation_requires_both_classes")
    tp = sum(f and l == "anomaly" for f, l in zip(flags, labels))
    fp = sum(f and l == "normal" for f, l in zip(flags, labels))
    fn = sum(not f and l == "anomaly" for f, l in zip(flags, labels))
    tn = sum(not f and l == "normal" for f, l in zip(flags, labels))
    return {"true_positive": tp, "false_positive": fp, "false_negative": fn,
            "true_negative": tn, "recall": tp / (tp + fn),
            "false_positive_rate": fp / (fp + tn),
            "precision": tp / (tp + fp) if tp + fp else None}
