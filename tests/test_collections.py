"""Exercise native list/loop semantics, editing and the ONS representation."""
from hashlib import sha256
from copy import deepcopy
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from test_package import canonical, revision
from runtime_compare import run_cli

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "build/omnis.exe"
EXAMPLE = ROOT / "examples/collections/점수판.omni"


def program(type_, body):
    return f"1 함수 이름:main\n1-1 출력 종류:{type_}\n{body}\n"


def expression(type_, value):
    return program(type_, "1-2 반환 값:" + value)


class NativeFixture(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "tmp"
        folder = tempfile.TemporaryDirectory(dir=scratch if scratch.is_dir() else None)
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.source = self.base / "점수 목록.omni"
        self.pkg = self.base / "점수 목록.ons"

    def cli(self, *args, error=None):
        proc = run_cli([EXE, *args], timeout=15)
        stdout, stderr = (stream.decode("utf-8").strip() for stream in (proc.stdout, proc.stderr))
        if error:
            self.assertEqual(proc.returncode, 3 if error == "E_RESOURCE" else 2, stderr)
            self.assertIn(" " + error + ":", stderr)
            self.assertEqual(stdout, "")
        else:
            self.assertEqual(proc.returncode, 0, stderr)
            self.assertEqual(stderr, "")
        return stdout

    def both(self, text, expected, error=None):
        self.source.write_text(text, encoding="utf-8")
        self.cli("pack", self.pkg, self.source)
        for path in (self.source,self.pkg):
            self.assertEqual(self.cli("run", path, error=error), expected)
        self.pkg.unlink()

    def rejects(self, text, code):
        self.source.write_text(text, encoding="utf-8")
        self.cli("check", self.source, error=code)
        self.cli("pack", self.pkg, self.source, error=code)
        self.assertFalse(self.pkg.exists())

class Collections(NativeFixture):
    def test_scoreboard(self):
        self.cli("pack", self.pkg, EXAMPLE)
        for fn, output in (("주함수","60"),("첫점수","있음(10)"),("빈점수판","없음"),("빈합계","0")):
            for path in (EXAMPLE,self.pkg):
                self.assertEqual(self.cli("run",path,fn),output)

    def test_homogeneous_inference_and_large_literal(self):
        for typ, code, expected in [
            ("목록<정수>","[]","[]"), ("목록<분수>","[1, 0.5]","[1, 1/2]"),
            ("목록<분수>","[0.5, 1]","[1/2, 1]"), ("목록<논리>","[모름, 참]","[모름, 참]"),
            ("목록<목록<정수>>","[[], [1, 2]]","[[], [1, 2]]"),
            ("목록<선택<정수>>","[없음, 있음(3)]","[없음, 있음(3)]"),
            ("목록<글자>",'list<text>.of("a",\n"나")','["a", "나"]'),
            ("정수","목록.길이([" + ",".join(str(i) for i in range(100)) + "])","100"),
            ("목록<정수>","list.append([],3)","[3]"),
        ]:
            with self.subTest(code=code[:40]):
                self.both(expression(typ,code),expected)
        for literal, expected in [("[[], [3]]","[[], [3]]"),("[[3], []]","[[3], []]"),
                                  ("[있음(3), 없음]","[있음(3), 없음]"),("[없음, 있음(3)]","[없음, 있음(3)]")]:
            typ = "list<list<integer>>" if "3]" in literal else "list<option<integer>>"
            self.both(program(typ,f"1-2 상수 이름:x 값:{literal}\n1-3 반환 값:x"),expected)

    def test_lookup_never_wraps(self):
        for idx, expected in [("1","있음(4)"),("3","있음(6)"),("0","없음"),("-1","없음"),
                              ("4","없음"),("4294967297","없음"),("9"*500,"없음")]:
            self.both(expression("선택<정수>",f"[4,5,6][{idx}]"),expected)
        self.both(expression("option<option<integer>>","[없음, 있음(3)][1]"),"있음(없음)")
        for idx in ("1.0","true",'"1"'):
            self.rejects(expression("선택<정수>",f"[1][{idx}]"),"E_TYPE")

    def test_result_and_observation_aware_equality(self):
        for lhs,rhs,expected in [("[모름,참]","[모름,거짓]","거짓"),("[모름,참]","[모름,참]","모름"),
                                 ("[확인(1)]","[관측<정수>.미확인(\"사유\")]","모름")]:
            self.both(expression("논리",lhs+" = "+rhs),expected)
        self.both(expression("판정","관측.구조같음(확인([모름]),확인([모름]))"),"참")
        self.both(expression("판정","[1,2] != [2,1]"),"참")
        self.both(expression("판정","[1] != [1,2]"),"참")

    def test_each_takes_a_snapshot(self):
        body = ('1-2 변수 이름:원본 종류:목록<정수> 값:[1,2,3]\n1-3 변수 이름:합 종류:정수 값:0\n'
                '1-4 반복 방식:각각 모음:원본 이름:x\n1-4-1 바꾸기 대상:합 값:합*10+x\n'
                '1-4-2 바꾸기 대상:원본 값:목록.추가(원본,9)\n1-5 반환 값:[합,목록.길이(원본)]')
        self.both(program("목록<정수>",body),"[123, 6]")

    def test_growing_list_keeps_prefixes_and_lookup_values(self):
        body = ("1-2 상수 이름:a 값:list.append([],1)\n"
                "1-3 상수 이름:ab 값:list.append(a,2)\n"
                "1-4 상수 이름:b 값:ab[2]\n"
                "1-5 상수 이름:ac 값:list.append(a,8)\n"
                "1-6 상수 이름:abc 값:list.append(ab,3)\n"
                "1-7 상수 이름:abd 값:list.append(ab,9)\n"
                "1-8 상수 이름:가지 종류:list<list<integer>> 값:[a, ab, ac, abc, abd]\n"
                "1-9 return value:가지")
        self.both(program("목록<목록<정수>>",body), "[[1], [1, 2], [1, 8], [1, 2, 3], [1, 2, 9]]")
        self.both(program("선택<정수>",body.replace("return value:가지", "return value:b")), "있음(2)")
        grow = ("1-2 var name:xs type:list<integer> value:[]\n"
                "1-3 loop mode:times count:10000\n1-3-1 set target:xs value:list.append(xs,42)\n"
                "1-4 return value:")
        self.both(program("integer",grow + "list.length(xs)"), "10000")
        self.both(program("option<integer>",grow + "xs[10000]"), "있음(42)")

    def test_four_modes_and_budget(self):
        body = ('1-2 변수 이름:x 종류:정수 값:0\n1-3 반복 횟수:3 방식:정해진횟수\n1-3-1 바꾸기 대상:x 값:x+1\n'
                '1-4 loop mode:while test:(x < 7)\n1-4-1 set target:x value:x+1\n'
                '1-5 반복 방식:계속\n1-5-1 반환 값:x')
        self.both(program("정수",body),"7")
        self.both(program("정수","1-2 loop mode:times count:0\n1-2-1 return value:1\n1-3 return value:7"),"7")
        self.both(program("정수","1-2 loop mode:times count:"+"9"*120+"\n1-2-1 return value:7"),"7")
        self.both(program("정수","1-2 loop mode:times count:-1\n1-3 return value:7"),"",error="E_DOMAIN")
        self.both(program("정수","1-2 loop mode:forever"),"",error="E_RESOURCE")
        self.rejects(program("정수","1-2 loop mode:while test:모름\n1-3 return value:7"),"E_TYPE")

    def test_targeted_control_and_stable_ids(self):
        body = ('1-2 변수 이름:x 종류:정수 값:0\n1-3 반복 방식:각각 이름:a 모음:[1,2,3]\n'
                '1-3-1 반복 방식:각각 이름:b 모음:[5,6]\n1-3-1-1 바꾸기 대상:x 값:x*10+a\n'
                '1-3-1-2 건너뜀 대상:"1-3"\n1-4 반환 값:x')
        self.both(program("정수",body),"123")
        self.both(program("정수",body.replace("건너뜀","중단")),"1")
        self.source.write_text(program("정수",body),encoding="utf-8")
        stamped, renamed = self.base/"고정.omni", self.base/"새.ons"
        self.cli("stamp",self.source,stamped)
        self.cli("pack",self.pkg,stamped)
        doc=json.loads(self.pkg.read_bytes())
        loop=next(n for n in doc["nodes"] if n["attributes"].get("name")=="a")
        jump=next(n for n in doc["nodes"] if n["kind"]=="continue")
        self.assertEqual(jump["attributes"]["target"],loop["id"])
        self.cli("rename",self.pkg,loop["id"],"현재 점수",renamed)
        self.assertEqual(self.cli("run",renamed),"123")
        self.assertIn("현재 점수",self.cli("show",renamed))
        restored, again = self.base/"복원.omni", self.base/"재저장.ons"
        self.cli("unpack",renamed,restored)
        self.cli("pack",again,restored)
        self.assertEqual(again.read_bytes(),renamed.read_bytes())

    def test_implicit_jump_pins_on_stamp(self):
        body = '1-2 반복 방식:계속\n1-2-1 중단\n1-3 반환 값:5'
        self.source.write_text(program("정수",body),encoding="utf-8")
        stamped=self.base/"표시.omni"
        self.cli("stamp",self.source,stamped)
        content=stamped.read_text(encoding="utf-8")
        self.assertIn('target:@"',content)
        self.assertEqual(self.cli("run",stamped),"5")

    def test_saved_loop_and_list_validation(self):
        text = program("integer", "1-2 loop mode:each name:x items:[4]\n1-2-1 break\n1-3 return value:7")
        self.source.write_text(text, encoding="utf-8")
        self.cli("pack", self.pkg, self.source)
        original = json.loads(self.pkg.read_bytes())
        self.assertEqual(self.pkg.read_bytes(), canonical(original))
        self.assertEqual(original["revision"], revision(original))
        return_id = next(n["id"] for n in original["nodes"] if n["kind"] == "return")
        for kind, key, changed, error in [
            ("loop", "mode", "other", "E_PACKAGE"),
            ("loop", "items", ["list", "integer", []], "E_PACKAGE"),
            ("loop", "items", ["list", "list<integer>", 4], "E_PACKAGE"),
            ("loop", "items", ["list", "list<integer>", [["boolean", True]]], "E_TYPE"),
            ("break", "target", return_id, "E_LOOP"),
        ]:
            with self.subTest(kind=kind, changed=changed):
                doc = deepcopy(original)
                node = next(n for n in doc["nodes"] if n["kind"] == kind)
                node["attributes"][key] = changed
                doc["revision"] = revision(doc)
                self.pkg.write_bytes(canonical(doc))
                self.cli("check", self.pkg, error=error)
                self.cli("unpack", self.pkg, self.base / "rejected.omni", error=error)
                self.assertFalse((self.base / "rejected.omni").exists())

    def test_schema_bounds_and_scope(self):
        for code,error in [
            (expression("list<integer>",'[1,"b"]'),"E_TYPE"),
            (program("정수",'1-2 상수 이름:a 값:[]\n1-3 반환 값:2'),"E_TYPE"),
            (expression("정수",'목록.길이("b")'),"E_TYPE"),
            (program("정수","1-2 loop mode:each name:x items:1\n1-3 return value:1"),"E_TYPE"),
            (program("정수","1-2 loop mode:each name:x items:[1]\n1-2-1 set target:x value:3\n1-3 return value:1"),"E_IMMUTABLE"),
            (program("정수","1-2 loop mode:each name:x items:[1]\n1-3 return value:x"),"E_NAME"),
            (program("정수","1-2 loop mode:each name:x items:[1] count:1\n1-3 return value:1"),"E_FIELD"),
            (program("정수","1-2 중단"),"E_LOOP"),
            (program("정수",'1-2 loop mode:forever\n1-2-1 break target:"1-3"\n1-3 return value:1'),"E_LOOP"),
            (program("정수","1-2 loop mode:each name:x items:list<integer>.of()\n1-2-1 return value:1"),"E_RETURN"),
            (program("정수","1-2 loop mode:times count:2\n1-2-1 건너뜀"),"E_RETURN"),
            (program("정수","1-2 대조 값:[1]\n1-2-1 경우 패턴:없음\n1-2-1-1 반환 값:0"),"E_TYPE"),
        ]:
            with self.subTest(code=code[-40:]):
                self.rejects(code,error)

    def test_result_obligations_cross_iterations(self):
        intro="1-2 상수 이름:결과들 종류:목록<결과<정수,글자>> 값:[성공(1),실패(\"x\")]\n"
        each="1-3 반복 방식:각각 이름:r 모음:결과들\n"
        match=("1-3-1 대조 값:r\n1-3-1-1 경우 패턴:성공(a)\n1-3-1-2 경우 패턴:실패(e)\n")
        self.both(program("정수",intro+each+match+"1-3-2 건너뜀\n1-4 반환 값:7"),"7")
        for branch in ("1-3-1 건너뜀\n",match+"1-3-2 중단\n",match+"1-3-2 반환 값:2\n"):
            self.rejects(program("정수",intro+each+branch+"1-4 반환 값:7"),"E_UNHANDLED")
        self.rejects(program("정수",intro+"1-3 반환 값:목록.길이(결과들)"),"E_UNHANDLED")
        self.rejects(expression("정수","목록.길이([결과<정수,글자>.성공(2)])"),"E_UNHANDLED")
        self.both(expression("선택<결과<정수,글자>>","[결과<정수,글자>.실패(\"x\")][1]"),'있음(실패("x"))')
        loop=("1-2 변수 이름:r 종류:결과<정수,글자> 값:성공(1)\n1-3 대조 값:r\n"
              "1-3-1 경우 패턴:성공(a)\n1-3-2 경우 패턴:실패(e)\n"
              "1-4 반복 방식:정해진횟수 횟수:2\n1-4-1 바꾸기 대상:r 값:성공(2)\n1-5 반환 값:r")
        self.rejects(program("결과<정수,글자>",loop),"E_UNHANDLED")
        self.both(program("결과<정수,글자>",loop.replace("횟수:2","횟수:1")),"성공(2)")

    def test_reference_sums(self):
        source=EXAMPLE.read_text(encoding="utf-8")
        rng=random.Random(20261203)
        for n in (0,1,2,6,17,40):
            data=[rng.randint(-999,999) for _ in range(n)]
            self.both(source.replace("합산([10, 20, 30])","합산("+str(data)+")"),str(sum(data)))


if __name__ == "__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Collections))
    report={"suite":"collections-loops","methods":result.testsRun,"passed":result.wasSuccessful(),
            "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-collections.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
