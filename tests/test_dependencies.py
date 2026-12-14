"""Check that the native dependency view is an independently usable program."""
import json
from hashlib import sha256
import re
import unittest

from test_collections import EXE, ROOT, NativeFixture


class DependencyViews(NativeFixture):
    def subset(self, original, selector):
        out = self.base / "선택.omni"
        out.write_bytes(self.cli("show", original, selector, "--deps").encode())
        self.cli("check", out)
        return out

    def test_calls_include_nested_dependencies_once_and_skip_unrelated(self):
        text = ("1 function name:main\n1-1 output type:integer\n1-2 return value:middle(4)+last(1)\n"
                "2 function name:middle\n2-1 input name:x type:integer\n2-2 output type:integer\n"
                "2-3 return value:last(x)\n3 function name:last\n3-1 input name:x type:integer\n"
                "3-2 output type:integer\n3-3 return value:x*2\n"
                '4 function name:spare\n4-1 output type:text\n4-2 return value:"last(42)"\n')
        self.source.write_bytes(text.encode())
        for selector in ("1", "1-2"):
            sub = self.subset(self.source, selector)
            content = sub.read_text(encoding="utf-8")
            self.assertEqual(self.cli("run", sub), "10")
            self.assertEqual(content.count("function name:last"), 1)
            self.assertNotIn("spare", content)

    def test_recursive_type_annotations_and_unused_name_in_literal(self):
        main_id = "b4367b2c-b3e1-456b-a5ae-d35a8db322ea"
        text = (f'1 function @id:"{main_id}" name:main\n1-1 output type:text\n'
                '1-2 const name:xs value:list<R>.of()\n1-3 return value:"spare()"\n'
                '2 record name:R\n2-1 field name:child type:option<S>\n'
                '3 record name:S\n3-1 field name:parent type:option<R>\n'
                '4 function name:spare\n4-1 output type:integer\n4-2 return value:99\n')
        self.source.write_bytes(text.encode())
        self.cli("pack", self.pkg, self.source)
        for original in (self.source, self.pkg):
            sub = self.subset(original, main_id)
            self.assertEqual(self.cli("run", sub), "spare()")
            data = sub.read_text(encoding="utf-8")
            self.assertEqual(data.count("record name:"), 2)
            self.assertNotIn("function name:spare", data)
        fields = self.subset(self.source, "3-1").read_text(encoding="utf-8")
        self.assertIn("record name:R", fields)
        self.assertNotIn("function", fields)

    def test_mutual_calls_and_runtime_failure(self):
        text = ("1 function name:left\n1-1 input name:n type:integer\n1-2 output type:integer\n"
                "1-3 return value:right(n)\n2 function name:right\n2-1 input name:n type:integer\n"
                "2-2 output type:integer\n2-3 if value:n=0\n2-3-1 then\n"
                "2-3-1-1 return value:1%0\n2-3-2 else\n2-3-2-1 return value:left(n-1)\n"
                "3 function name:main\n3-1 output type:integer\n3-2 return value:left(2)\n")
        self.source.write_bytes(text.encode())
        sub = self.subset(self.source, "3")
        self.assertEqual(sub.read_text(encoding="utf-8").count("function name:"), 3)
        for path in (self.source, sub):
            self.cli("run", path, error="E_ZERO_DIVIDE")

    def test_existing_package_across_files_and_selection_errors(self):
        pkg = ROOT / "examples/package/점수.ons"
        sub = self.subset(pkg, "c5678125-6eb3-4b21-82a7-41dea3507ddc")
        self.assertEqual(self.cli("run", sub), "5")
        self.assertEqual(sub.read_text(encoding="utf-8").count("function name:"), 2)
        self.cli("show", pkg, "404", "--deps", error="E_ID")

    def test_large_program_and_interleaved_source(self):
        # Keep the original interleaving of unrelated top-level statements.
        text = ("1 function name:main\n10 function name:f10\n1-1 output type:integer\n"
                "1-2 return value:f10()\n10-1 output type:integer\n10-2 return value:f11()\n")
        text += "".join(f"{i} function name:f{i}\n{i}-1 output type:integer\n"
                        f"{i}-2 return value:{i}\n" for i in range(11, 106))
        self.source.write_bytes(text.encode())
        sub = self.subset(self.source, "1")
        self.assertEqual(self.cli("run", sub), "11")
        self.assertEqual(re.findall(r"function name:(\w+)", sub.read_text(encoding="utf-8")),
                         ["main", "f10", "f11"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DependencyViews)
    result = unittest.TextTestRunner().run(suite)
    report = {"suite": "dependencies", "methods": result.testsRun, "passed": result.wasSuccessful(),
              "executable_sha256": sha256(EXE.read_bytes()).hexdigest()}
    (ROOT / "build" / (EXE.stem + "-dependencies.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
