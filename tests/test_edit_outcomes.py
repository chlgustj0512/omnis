import unittest

from edit_outcomes import first, second, summary, read, VER


class PairedEditCost(unittest.TestCase):
    def setUp(self):
        self.data = read(second.OUT/"trial.json")
        self.audit = read(VER)["primary"]["109"]
        self.config = read(second.LOCK)

    def result(self):
        return summary(self.data, self.audit, self.config)

    def test_no_success(self):
        report = summary(read(first.OUT/"trial.json"),read(VER)["primary"]["108"],read(first.LOCK))
        self.assertEqual(len(report["paired"]["neither"]), 12)
        self.assertIsNone(report["differencePerSuccess"])
        self.assertIsNone(report["primary"]["names"]["perSuccess"])
        self.assertEqual(report["separate"]["located"]["names"]["success"], 2)

    def test_observed(self):
        result = self.result()
        self.assertEqual(result["paired"], dict(both=[2,6],candidateOnly=[0,3,4],baselineOnly=[],neither=[1,5,7]))
        self.assertEqual(result["differencePerSuccess"]["includingSetupMs"], -7411.7157)
        self.assertEqual(result["primary"]["labels"]["failed"]["retries"], 3)
        self.assertFalse(result["automaticPromotion"])

    def test_missing_failure(self):
        self.data["pairs"].pop()
        with self.assertRaises(AssertionError):
            self.result()

    def test_wrong_save_overrides_completion(self):
        self.data["groups"]["ask"]["labels"]["wrong"] = 1
        self.assertEqual(self.result()["signal"],"inspect-incorrect-save")

    def test_no_omitting_failed_cost(self):
        costs = self.data["groups"]["single"]["labels"]["totals"]
        costs["includingSetupCalls"] -= self.audit["labels"]["failedIncludingSetup"]["includingSetupCalls"]
        with self.assertRaises(AssertionError):
            self.result()

    def test_reuse_and_swapped_groups(self):
        self.data["overlap"]["repeatedRequests"] = ["old"]
        with self.assertRaises(AssertionError):
            self.result()
        self.data["overlap"]["repeatedRequests"] = []
        self.data["pairs"][0]["group"] = "ask"
        with self.assertRaises(AssertionError):
            self.result()

    def test_equal_accuracy(self):
        # Synthetic counterfactual only exercises the comparison, never enters the report.
        base = self.data["groups"]["single"]["names"]
        self.data["groups"]["single"]["labels"] = dict(base,totals=dict(base["totals"]),perSuccess=dict(base["perSuccess"]))
        self.audit["labels"] = dict(self.audit["names"],totals=dict(self.audit["names"]["totals"]))
        for pair in self.data["pairs"]:
            if pair["group"]=="single":
                for key in ("done","retried"):
                    pair[key][1] = pair[key][0]
        self.assertEqual(self.result()["signal"],"equal-completions-review-costs")
        def adjust(metric, amount):
            row = self.data["groups"]["single"]["labels"]
            row["totals"][metric] += amount
            self.audit["labels"]["totals"][metric] += amount
            row["perSuccess"][metric] += amount/row["success"]
        adjust("inputTokens",-4)
        self.assertEqual(self.result()["signal"],"equal-completions-candidate-cost-lower")
        adjust("includingSetupMs",20)
        self.assertEqual(self.result()["signal"],"equal-completions-review-costs")


if __name__ == "__main__":
    unittest.main()
