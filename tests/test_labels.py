"""Use development data only. The paired unseen cases have not been created."""
import unittest
from unittest.mock import patch

import trial_labels as labels
from trial_reconsider import BASE, anchor, read

class Names(unittest.TestCase):
    def setUp(self):
        self.meta = read(BASE / "0/goals.json")
        a, b = self.meta["roles"]
        self.index = {a: ["두레::산정"], b: ["고운::산정"]}
        self.old = anchor.core.signals

    def read(self, q):
        return labels.project_labels.recognize(self.old, q, self.meta, self.index)

    def test_real_case(self):
        q = read(BASE / "cases.json")["cases"][0]["steps"][0]["request"]
        self.assertEqual(self.old(q, self.meta, self.index)[0], [[], []])
        self.assertEqual(self.read(q)[0], [[], ["도예"]])
        with patch.object(anchor.core, "signals", lambda s, m, i: self.read(s)):
            result = anchor.parse_request(q, self.meta, self.index)
            self.assertEqual(result["role"], self.meta["roles"][1])
            self.assertEqual(result["ranges"][0], (0, 2))
            self.assertIsNone(anchor.parse_request("목공과 도예는 수강생당 310원에서 350원으로 올려 줘.", self.meta, self.index))

    def test_boundaries(self):
        for t in ["전통도예는", "도예품은", "무늬::도예", "도예::청구", "도예부는", "도예관은"]:
            self.assertEqual(self.read(t)[0], [[], []])
        for t in ["목공견적은", "두레::산정에서", "앱::도예견적은", "수강생마다"]:
            self.assertEqual(self.read(t), self.old(t, self.meta, self.index))
        self.assertEqual(self.read("목공과 도예")[0], [["목공"], ["도예"]])

    def test_collision(self):
        for field in ("axes", "names"):
            old = self.meta[field]
            self.meta[field] = ["도예", old[1]]
            self.assertEqual(self.read("도예는")[0], [[], []])
            self.meta[field] = old
        self.index[self.meta["roles"][0]] += ["고운::도예"]
        self.assertEqual(self.read("도예는")[0], [[], []])

    def test_no_generic_suffix_stripping(self):
        for names in [["앱::정기고객", "앱::신규고객"], ["앱::정기견적", "앱::신규요금"],
                      ["앱::정기견적", "지점::정기견적"]]:
            self.meta["roles"] = names
            self.index = dict(zip(names, [["가::비"], ["나::비"]]))
            self.assertEqual(self.read("정기는")[0], [[], []])


if __name__ == "__main__":
    unittest.main()
