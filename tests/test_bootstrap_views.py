"""A smaller total must not hide a new dependency on an input line number."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from bootstrap_host import CIRCUIT_IMAGES, LINK_IMAGES, RV_IMAGES, host_outputs, host_view_count
from probe_bootstrap_views import check_regressions, page_stages


class BootstrapViews(unittest.TestCase):
    def setUp(self):
        self.existing = dict(stage="a", rule="emit", source="source", output="target",
                             outcome="E_VIEW_START", usage="bootstrap")
        self.current = dict(self.existing, output="used", usage="direct")
        self.baseline = dict(format="omnis-view-probe/1", generations=2,
                             rows=[self.existing, self.current])

    def test_static_drivers(self):
        root = Path(__file__).resolve().parents[1]
        for script in [*root.glob("build-*.ps1"), *root.glob("src/assembly/*.ps1")]:
            code = script.read_text("utf8").lower()
            self.assertNotRegex(code, r"\[scriptblock\]\s*::\s*create|invoke-expression", script.name)
        for variant in "values revision compare examples roles diagnostics stream side trace".split():
            wrapper = (root / f"build-{variant}.ps1").read_text("utf8")
            self.assertIn("src/assembly/build-variant.ps1", wrapper)
            self.assertIn(f"-Variant '{variant}'", wrapper)
            self.assertNotRegex(wrapper, r"(?i)readall|[.]replace\(|get-content")

    def test_host_generations(self):
        # Unknown images use the old file layout. A partial upgrade must
        # never silently select either layout, even if the host binary matches.
        old = {key: "0" * 64 for key in LINK_IMAGES}
        before, after = ({"verified": images} for images in (old, LINK_IMAGES))
        self.assertEqual(host_view_count(before), 10)
        self.assertEqual(host_view_count(after), 8)
        self.assertEqual(host_outputs(before) - host_outputs(after),
                         {"readback_words.inc", "readback_imports.inc"})
        current = {"verified": CIRCUIT_IMAGES}
        self.assertEqual(host_view_count(current), 4)
        self.assertEqual(host_outputs(after) - host_outputs(current),
                         {"gates_net.inc", "stage/seed/main.c", "stage/bootstrap/portable/board.c",
                          "stage/bootstrap/portable/board.inc"})
        for key in LINK_IMAGES:
            for previous in (old, LINK_IMAGES):
                for base, other in ((previous, CIRCUIT_IMAGES), (CIRCUIT_IMAGES, previous)):
                    with self.subTest(image=key), self.assertRaisesRegex(AssertionError, "mixed circuit"):
                        host_outputs({"verified": {**base, key: other[key]}})
            for base, other in ((old, LINK_IMAGES), (LINK_IMAGES, old)):
                with self.subTest(image=key), self.assertRaisesRegex(AssertionError, "mixed link"):
                    host_outputs({"verified": {**base, key: other[key]}})

    def test_direct_rv_stages(self):
        old = {"verified": CIRCUIT_IMAGES}
        current = {"verified": RV_IMAGES}
        self.assertEqual(host_view_count(current), 3)
        self.assertEqual(host_outputs(old) - host_outputs(current), {"stage/bootstrap/lower/expr_link.c"})
        self.assertEqual([name for name, _ in page_stages(current)], ["view", "denseview", "pageview"])
        self.assertEqual(len(page_stages(old)), 5)
        for end in (1, 2):
            short = {"verified": dict(list(RV_IMAGES.items())[:end])}
            self.assertEqual(host_outputs(short), host_outputs(current))
            with self.assertRaisesRegex(AssertionError, "incomplete"):
                page_stages(short)
        for key in RV_IMAGES:
            for base, other in ((CIRCUIT_IMAGES, RV_IMAGES), (RV_IMAGES, CIRCUIT_IMAGES)):
                with self.subTest(image=key), self.assertRaisesRegex(AssertionError, "mixed RV"):
                    host_outputs({"verified": {**base, key: other[key]}})
        for key in ("stateview.obc", "romview.obc", "rv64.inc", "base/rv64.inc", "rv_fixed.inc",
                    "stage/bootstrap/lower/expr_link.c", "base/stage/bootstrap/lower/expr_link.c"):
            with self.subTest(legacy=key), self.assertRaisesRegex(AssertionError, "mixed RV"):
                host_outputs({"verified": {**RV_IMAGES, key: "0" * 64}})
        for key in ("view.obc", "denseview.obc"):
            with self.subTest(missing=key), self.assertRaisesRegex(AssertionError, "mixed RV"):
                host_outputs({"verified": {k: v for k, v in RV_IMAGES.items() if k != key}})

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required for the optional archive driver")
    def test_variant_rejects_mixed_inputs_before_compiling(self):
        driver = Path(__file__).resolve().parents[1] / "build-trace.ps1"
        for extra in ("mixed", "first/rv64.inc", "second/rv_fixed.inc", "second/stage/bootstrap/lower/expr_link.c"):
            with self.subTest(extra=extra), TemporaryDirectory() as temp:
                home = Path(temp)
                files = RV_IMAGES.copy()
                if extra == "mixed":
                    files["pageview.obc"] = CIRCUIT_IMAGES["pageview.obc"]
                    error = "E_VARIANT_GENERATION"
                else:
                    # An unlisted old file can win header lookup via -I.
                    (home / extra).parent.mkdir(parents=True)
                    (home / extra).touch()
                    error = "E_VARIANT_SHADOW"
                (home / "rebuild.json").write_text(json.dumps({"verified": files}), encoding="utf8")
                result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", driver,
                                         "-Prepared", home, "-Destination", home / "out",
                                         "-ZigPath", home / "unused.exe"], capture_output=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error.encode(), result.stderr)
                self.assertFalse((home / "out/first").exists())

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
