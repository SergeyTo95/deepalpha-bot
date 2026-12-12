import unittest
from services.velia_guardian_anomaly import FEATURES
from services.velia_guardian_training_contract import prepare_dataset, metrics


def dataset():
    minute = 0
    result = {"schema": "guardian-minute-v1"}
    for name, size in (("training", 120), ("calibration", 60), ("evaluation", 2)):
        records = []
        for i in range(size):
            records.append({"minute_utc": minute, "coverage": dict.fromkeys(FEATURES, True),
                            "label": "anomaly" if name == "evaluation" and i == 1 else "normal",
                            "counts": dict.fromkeys(FEATURES, 0)})
            minute += 60
        result[name] = records
    return result


class TrainingContractTests(unittest.TestCase):
    def test_valid_split(self):
        prepared, labels = prepare_dataset(dataset())
        self.assertEqual(len(prepared["training"]), 120)
        self.assertEqual(labels, ["normal", "anomaly"])

    def test_missing_signal_rejected(self):
        data = dataset()
        data["training"][0]["coverage"]["secret_scan_alert"] = False
        with self.assertRaises(ValueError):
            prepare_dataset(data)

    def test_overlap_rejected(self):
        data = dataset()
        data["calibration"][0]["minute_utc"] = data["training"][-1]["minute_utc"]
        with self.assertRaises(ValueError):
            prepare_dataset(data)

    def test_anomaly_in_baseline_rejected(self):
        data = dataset()
        data["training"][0]["label"] = "anomaly"
        with self.assertRaises(ValueError):
            prepare_dataset(data)

    def test_private_fields_rejected(self):
        data = dataset()
        data["training"][0]["user_id"] = 1
        with self.assertRaises(ValueError):
            prepare_dataset(data)

    def test_metrics(self):
        result = metrics([True, False, True, False], ["anomaly", "anomaly", "normal", "normal"])
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["false_positive_rate"], 0.5)
        self.assertEqual(result["precision"], 0.5)

    def test_no_detection_precision_undefined(self):
        result = metrics([False, False], ["anomaly", "normal"])
        self.assertIsNone(result["precision"])
