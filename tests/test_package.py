"""Check the ONS1 seed public commands against an independent JSON/hash oracle."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from runtime_compare import run_cli

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "build/omnis.exe"
FIXTURES = ROOT / "examples/package"
SCORE = "8f42e229-2431-4ba9-ad19-2c728a8667c8"
ENTRY = "99a7e6a6-fbd2-413a-8168-613abd56786a"
RETURN = "c5678125-6eb3-4b21-82a7-41dea3507ddc"
MISSING = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def revision(data):
    content = {key: value for key, value in data.items() if key != "revision"}
    return sha256(canonical(content)).hexdigest()


def node(doc, ident):
    return next(n for n in doc["nodes"] if n["id"] == ident)


class Packages(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=ROOT / "tmp")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.score = self.base / "별도 파일.omni"
        self.entry = self.base / "시작.omni"
        self.score.write_bytes((FIXTURES / "점수.omni").read_bytes())
        self.entry.write_bytes((FIXTURES / "시작.omni").read_bytes())
        self.package = self.base / "묶음.ons"
        self.cli("pack", self.package, self.entry, self.score)
        self.doc = json.loads(self.package.read_bytes())

    def cli(self, *args, error=None):
        result = run_cli([EXE, *args], timeout=10)
        out = result.stdout.decode("utf-8")
        err = result.stderr.decode("utf-8")
        if error:
            self.assertIn(result.returncode, (2, 3), (out, err))
            self.assertEqual(out, "")
            self.assertIn(error, err)
            return err
        self.assertEqual(result.returncode, 0, err)
        self.assertEqual(err, "")
        return out.strip()

    def test_canonical_and_standalone(self):
        self.assertEqual(self.package.read_bytes(), (FIXTURES / "점수.ons").read_bytes())
        self.assertEqual(canonical(self.doc), self.package.read_bytes())
        self.assertEqual(revision(self.doc), self.doc["revision"])
        self.assertEqual(sorted(n["id"] for n in self.doc["nodes"]), [n["id"] for n in self.doc["nodes"]])
        self.assertEqual(self.doc["roots"], sorted([ENTRY, SCORE]))
        self.assertEqual(node(self.doc, RETURN)["attributes"]["value"][1], SCORE)
        self.score.unlink()
        self.entry.unlink()
        self.cli("check", self.package)
        self.assertEqual(self.cli("run", self.package), "5")
        export = self.base / "복원.omni"
        self.cli("unpack", self.package, export)
        self.assertIn(self.doc["packageId"], export.read_text(encoding="utf-8"))
        self.assertEqual(self.cli("run", export), "5")
        rebuilt = self.base / "왕복.ons"
        self.cli("pack", rebuilt, export)
        self.assertEqual(self.package.read_bytes(), rebuilt.read_bytes())
        view = self.cli("show", self.package)
        self.assertIn("점수더하기", view)
        self.assertNotIn("@", view)

    def test_file_move_order_line_labels_and_spelling(self):
        moved = self.base / "옮긴 계산.omni"
        source = self.score.read_text(encoding="utf-8")
        source = re.sub(r"^1", "42", source, flags=re.M).replace("함수 ", "function(함수) ")
        moved.write_bytes(b"\xef\xbb\xbf" + ("\r\n" + source.replace("\n", "\r\n  ")).encode())
        self.score.unlink()
        output = self.base / "재배치.ons"
        self.cli("pack", output, moved, self.entry)
        self.assertEqual(self.package.read_bytes(), output.read_bytes())

    def test_semantic_edit_keeps_ids_and_changes_revision(self):
        result = self.base / "이름변경.ons"
        self.cli("rename", self.package, SCORE, "최종 점수", result)
        edited = json.loads(result.read_bytes())
        self.assertEqual(self.doc["packageId"], edited["packageId"])
        self.assertEqual([n["id"] for n in self.doc["nodes"]], [n["id"] for n in edited["nodes"]])
        self.assertEqual(node(edited, SCORE)["attributes"]["name"], "최종 점수")
        self.assertEqual(node(edited, RETURN), node(self.doc, RETURN))
        self.assertEqual(edited["revision"], revision(edited))
        self.assertNotEqual(self.doc["revision"], edited["revision"])
        self.assertEqual(self.cli("run", result), "5")
        self.assertIn("최종 점수", self.cli("show", result))
        self.assertEqual(self.cli("run", self.package), "5")

    def test_metadata_preservation(self):
        extensions = {"fixture": [None, True, {"글": '따옴표"와\n줄', "수": -2147483648}], "형식": 1}
        self.entry.write_text(self.entry.read_text(encoding="utf-8").replace("{}", canonical(extensions).decode()), encoding="utf-8")
        first, second, source = (self.base / name for name in ("one.ons", "two.ons", "out.omni"))
        self.cli("pack", first, self.score, self.entry)
        self.cli("unpack", first, source)
        self.cli("pack", second, source)
        self.assertEqual(json.loads(second.read_bytes())["extensions"], extensions)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertNotEqual(self.doc["revision"], json.loads(first.read_bytes())["revision"])

    def test_conflicts_and_preservation(self):
        original = self.package.read_bytes()
        self.cli("pack", self.package, self.entry, self.score, error="E_IO")
        self.assertEqual(self.package.read_bytes(), original)
        self.cli("unpack", self.package, self.score, error="E_IO")
        self.assertEqual(self.score.read_bytes(), (FIXTURES / "점수.omni").read_bytes())
        head = '@package "' + MISSING + '" {}\n'
        self.score.write_text(head + self.score.read_text(encoding="utf-8"), encoding="utf-8")
        failed = self.base / "생성실패.ons"
        self.cli("pack", failed, self.entry, self.score, error="E_PACKAGE")
        self.assertFalse(failed.exists())
        self.assertFalse(list(self.base.glob("*.omnis-*")))

    def test_errors_identify_source_and_are_not_published(self):
        invalid = self.score.read_text(encoding="utf-8").replace("기존 + 획득", "없는이름")
        self.score.write_text(invalid, encoding="utf-8")
        output = self.base / "error.ons"
        error = self.cli("pack", output, self.score, self.entry, error="E_NAME")
        self.assertIn(str(self.score) + ":5 [1-4]", error)
        self.assertFalse(output.exists())

    def test_resigned_invalid_structures(self):
        cases = {
            "unknown format": lambda d: d.update(formatVersion=2),
            "missing reference": lambda d: node(d, RETURN)["attributes"]["value"].__setitem__(1, MISSING),
            "wrong argument identity": lambda d: node(d, RETURN)["attributes"]["value"][2][0].__setitem__(0, SCORE),
            "lost subtree": lambda d: node(d, ENTRY)["children"].pop(),
            "cycle": lambda d: node(d, ENTRY)["children"][0].update(id=ENTRY),
            "repeated child": lambda d: node(d, ENTRY)["children"][1].update(id=node(d, ENTRY)["children"][0]["id"]),
            "duplicate position": lambda d: node(d, ENTRY)["children"][1].update(positionKey="1"),
            "unknown mandatory field": lambda d: node(d, RETURN)["attributes"].update(requiredFeature=True),
            "unsorted nodes": lambda d: d["nodes"].reverse(),
            "duplicate root": lambda d: d["roots"].append(ENTRY),
            "unsorted roots": lambda d: d["roots"].reverse(),
            "aliased node id": lambda d: d["nodes"][1].update(id=d["nodes"][0]["id"]),
            "invalid number type": lambda d: node(d, RETURN)["attributes"].update(value=["integer", "1e0"]),
        }
        bad = self.base / "잘못된.ons"
        dest = self.base / "복원.omni"
        for name, mutate in cases.items():
            with self.subTest(name=name):
                damaged = deepcopy(self.doc)
                mutate(damaged)
                damaged["revision"] = revision(damaged)
                bad.write_bytes(canonical(damaged))
                self.cli("unpack", bad, dest, error=" E_")
                self.assertFalse(dest.exists())

    def test_encoding_and_fingerprint_errors(self):
        original = self.package.read_bytes()
        for name, data in {
            "hash": original.replace(self.doc["revision"].encode(), b"f" * 64),
            "duplicate key": original.replace(b'{"extensions":', b'{"extensions":{},"extensions":', 1),
            "whitespace": original + b"\n",
            "bom": b"\xef\xbb\xbf" + original,
        }.items():
            with self.subTest(name=name):
                self.package.write_bytes(data)
                self.cli("run", self.package, error="E_PACKAGE")

    def test_exact_numbers_types_and_short_circuit(self):
        source, output = self.base / "식.omni", self.base / "식.ons"
        expressions = [
            ("rational", "001.2000E-1", "3/25"),
            ("rational", "0.00000e+12", "0"),
            ("integer", "(2 ^ 3) ^ 2 - 10", "54"),
            ("rational", "-2 ^ 2 + (-2) ^ 2 + 2 ^ 3 ^ 2", "512"),
            ("integer", "9 - (6 - 2)", "5"),
            ("boolean", "(1 < 2) = (3 < 4)", "참"),
            ("boolean", "(true or (1/0 = 0)) and not false", "참"),
            ("text", '"줄\\n바꿈\\t🙂"', "줄\r\n바꿈\t🙂"),
            ("integer", "+".join(["1"] * 125), "125"),
        ]
        for kind, expression, expected in expressions:
            with self.subTest(expression=expression):
                source.write_text(f"1 함수 이름:main\n1-1 출력 종류:{kind}\n1-2 반환 값:{expression}\n", encoding="utf-8")
                self.cli("pack", output, source)
                self.assertEqual(self.cli("run", output), expected)
                self.assertEqual(self.cli("run", source), expected)
                output.unlink()

    def test_numeric_spelling_and_type_affect_hash(self):
        source = self.entry.read_text(encoding="utf-8")
        source = source.replace("종류:정수", "종류:분수").replace("점수더하기(획득:3, 기존:2)", "{}")
        outputs = []
        for i, literal in enumerate(("12.00e-1", "1.2", "1.20e0", "1", "1.0")):
            self.entry.write_text(source.replace("값:{}", "값:" + literal), encoding="utf-8")
            output = self.base / f"표기{i}.ons"
            self.cli("pack", output, self.entry)
            outputs.append(output.read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])
        self.assertNotEqual(outputs[3], outputs[4])

    def test_existing_examples_keep_results_and_runtime_errors(self):
        for source in sorted((ROOT / "examples").glob("*.omni")):
            with self.subTest(source=source):
                output = self.base / (source.stem + ".ons")
                self.cli("pack", output, source)
                if source.name.startswith("05"):
                    self.cli("check", output)
                    self.cli("run", output, error="E_ZERO_DIVIDE")
                else:
                    self.assertEqual(self.cli("run", output), self.cli("run", source))

    def test_nested_calls_near_the_source_depth_limit(self):
        source, output = self.base / "호출.omni", self.base / "호출.ons"
        expression = "f(" * 120 + "5" + ")" * 120
        source.write_text("1 함수 이름:f\n1-1 입력 이름:x 종류:정수\n1-2 출력 종류:정수\n"
                          "1-3 반환 값:x\n2 함수 이름:main\n2-1 출력 종류:정수\n2-2 반환 값:" + expression,
                          encoding="utf-8")
        self.assertEqual(self.cli("run", source), "5")
        self.cli("pack", output, source)
        self.assertEqual(self.cli("run", output), "5")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Packages))
    report = {"suite": "ONS1-package", "methods": result.testsRun, "passed": result.wasSuccessful(),
              "executable_sha256": sha256(EXE.read_bytes()).hexdigest()}
    (ROOT / "build" / (EXE.stem + "-package.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
