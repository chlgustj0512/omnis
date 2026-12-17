"""A smaller total must not hide a new dependency on an input line number."""
import unittest

from bootstrap_host import LINK_IMAGES, host_outputs, host_view_count
from probe_bootstrap_views import check_regressions


class BootstrapViews(unittest.TestCase):
    def setUp(self):
        self.existing = dict(stage="a", rule="emit", source="source", output="target",
                             outcome="E_VIEW_START", usage="bootstrap")
        self.current = dict(self.existing, output="used", usage="direct")
        self.baseline = dict(format="omnis-view-probe/1", generations=2,
                             rows=[self.existing, self.current])

    def test_host_generations(self):
        # Unknown images use the old file layout. A partial upgrade must
        # never silently select either layout, even if the host binary matches.
        old = {key: "0" * 64 for key in LINK_IMAGES}
        before, after = ({"verified": images} for images in (old, LINK_IMAGES))
        self.assertEqual(host_view_count(before), 10)
        self.assertEqual(host_view_count(after), 8)
        self.assertEqual(host_outputs(before) - host_outputs(after),
                         {"readback_words.inc", "readback_imports.inc"})
        for key in LINK_IMAGES:
            for base, other in ((old, LINK_IMAGES), (LINK_IMAGES, old)):
                with self.subTest(image=key), self.assertRaisesRegex(AssertionError, "mixed link"):
                    host_outputs({"verified": {**base, key: other[key]}})

    def test_removal_and_repairs(self):
        self.assertFalse(check_regressions([], self.baseline))
        for outcome in ("identical", "leading-newline"):
            repaired = dict(self.current, outcome=outcome)
            independent = dict(self.existing, rule="another", outcome=outcome, usage="upstream")
            self.assertFalse(check_regressions([repaired, independent], self.baseline))
        self.assertEqual(check_regressions(self.baseline["rows"], self.baseline),
                         dict(bootstrap=1, direct=1))

    def test_new_dependency_despite_lower_count(self):
        for key in ("stage", "rule", "source", "output"):
            new = dict(self.current, **{key: "changed"})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "new line dependency"):
                check_regressions([new], self.baseline)

    def test_stable_rule_becomes_fragile(self):
        prior = dict(self.baseline, rows=[dict(self.current, outcome="leading-newline")])
        with self.assertRaisesRegex(ValueError, "new line dependency"):
            check_regressions([self.current], prior)

    def test_new_consumer(self):
        for usage in ("direct", "upstream"):
            with self.subTest(usage=usage), self.assertRaisesRegex(ValueError, "now used by compiler"):
                check_regressions([dict(self.existing, usage=usage)], self.baseline)

    def test_output_change_is_never_grandfathered(self):
        with self.assertRaisesRegex(ValueError, "unexpected output"):
            check_regressions([dict(self.current, outcome="changed")], self.baseline)


if __name__ == "__main__":
    unittest.main()
