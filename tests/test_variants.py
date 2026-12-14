"""Public CLI tests for closed variants, nested coverage, bindings and early returns."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from runtime_compare import run_cli

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "build/omnis.exe"
CONTACT = (ROOT / "examples/values/연락처.omni").read_text(encoding="utf-8")


def main(kind, body):
    return f"1 함수 이름:main\n1-1 출력 종류:{kind}\n{body}\n"


def expr(kind, value):
    return main(kind, f"1-2 반환 값:{value}")


class Variants(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT / "tmp")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.source = self.base / "시험.omni"
        self.package = self.base / "저장.ons"

    def cli(self, *args, error=None):
        p = run_cli([EXE, *args], timeout=12)
        stdout = p.stdout.decode("utf-8").strip()
        stderr = p.stderr.decode("utf-8")
        if error is None:
            self.assertEqual(p.returncode, 0, stderr)
            self.assertEqual(stderr, "")
            return stdout
        self.assertEqual(p.returncode, 3 if error == "E_RESOURCE" else 2, stderr)
        self.assertIn(" " + error + ":", stderr)
        self.assertEqual("", stdout)
        return stderr

    def both(self, source, expected, entry=None):
        self.source.write_text(source, encoding="utf-8")
        args = [entry] if entry else []
        self.assertEqual(self.cli("run", self.source, *args), expected)
        self.cli("pack", self.package, self.source)
        self.assertEqual(self.cli("run", self.package, *args), expected)
        self.package.unlink()

    def rejected(self, source, error):
        self.source.write_text(source, encoding="utf-8")
        msg = self.cli("check", self.source, error=error)
        self.cli("pack", self.package, self.source, error=error)
        self.assertFalse(self.package.exists())
        return msg

    def test_contact(self):
        for entry, answer in (("주함수", "등록된 연락처 없음"), ("미확인예제", "전화번호 확인 권한이 없음"),
                              ("실패예제", "조회 요청 실패"), ("등록예제", "내선 204")):
            with self.subTest(entry=entry):
                self.both(CONTACT, answer, entry)

    def test_construct_infer_and_print(self):
        for kind, value, answer in [
            ("선택<정수>", "option.none()", "없음"),
            ("option<분수>", "선택.있음(3)", "있음(3)"),
            ("관측<선택<정수>>", "관측.확인(선택.없음())", "확인(없음)"),
            ("선택<선택<정수>>", "option.some(option.none())", "있음(없음)"),
            ("관측<정수>", '관측.미확인("닫힘")', '미확인("닫힘")'),
            ("결과<정수,선택<글자>>", 'result.err(option.some("원인"))', '실패(있음("원인"))'),
            ("결과<정수,글자>", '결과(result).성공(ok)(3)', "성공(3)"),
        ]:
            with self.subTest(value=value):
                self.both(expr(kind, value), answer)
        self.both(main("선택<정수>", "1-2 변수 이름:x 종류:선택<정수> 값:선택.없음()\n"
                       "1-3 바꾸기 대상:x 값:선택.있음(7)\n1-4 반환 값:x"), "있음(7)")
        self.both(main("관측<선택<정수>>", "1-2 상수 이름:x 값:관측.확인(선택.있음(3))\n1-3 반환 값:x"), "확인(있음(3))")

    def test_structural_equality(self):
        for left, right, answer in [
            ("option<integer>.none()", "option<integer>.none()", "참"),
            ("option<integer>.some(0)", "option<integer>.none()", "거짓"),
            ("option<option<integer>>.none()", "option.some(option<integer>.none())", "거짓"),
            ('result<text,text>.ok("같음")', 'result<text,text>.err("같음")', "거짓")
        ]:
            with self.subTest(left=left, right=right):
                self.both(expr("판정", f"{left} = {right}"), answer)

    def test_missing_branch_and_non_exhaustive_return(self):
        lines = CONTACT.splitlines()
        missing = "\n".join(line for line in lines if not line.startswith("1-3-2 "))
        missing = "\n".join(line for line in missing.splitlines() if not line.startswith("1-3-2-"))
        self.assertIn("성공(확인(없음))", self.rejected(missing, "E_PATTERN"))
        incomplete = CONTACT.replace('1-3-2-1 반환 값:"등록된 연락처 없음"', '')
        self.rejected(incomplete, "E_RETURN")

    def test_overlap_scope_and_kind(self):
        for source, code in [
            (CONTACT.replace("성공(확인(없음))", "성공(확인(기타))"), "E_PATTERN"),
            (CONTACT.replace("성공(확인(있음(번호)))", "성공(번호)").replace("반환 값:번호", '반환 값:"있음"'), "E_PATTERN"),
            (CONTACT.replace("성공(확인(없음))", "성공(확인(미확인(사유)))"), "E_TYPE"),
            (CONTACT.replace('반환 값:"등록된 연락처 없음"', "반환 값:번호"), "E_NAME"),
            (CONTACT.replace('1-3-1-1 반환 값:번호', '1-3-1-1 바꾸기 대상:번호 값:"새 번호"\n1-3-1-2 반환 값:번호'), "E_IMMUTABLE"),
        ]:
            with self.subTest(code=code, source=source[:50]):
                self.rejected(source, code)

    def test_separate_types_and_checks_in_unselected_code(self):
        for kind, value in [
            ("정수", "선택.있음(4)"), ("정수", "선택<정수>.없음()"),
            ("선택<정수>", "3"), ("선택<정수>", '선택.있음("3")'),
            ("선택<정수>", "관측.확인(3)"), ("관측<정수>", '관측.미확인(4)'),
            ("결과<정수,글자>", '결과.실패(404)'),
            ("판정", "선택<정수>.없음() = 선택<글자>.없음()"),
            ("판정", "선택<정수>.없음() < 선택<정수>.없음()"),
        ]:
            with self.subTest(kind=kind, value=value):
                self.rejected(expr(kind, value), "E_TYPE")
        self.rejected(CONTACT.replace("반환 값:사유", "반환 값:2"), "E_TYPE")
        self.rejected(main("정수", "1-2 상수 이름:x 값:선택.없음()\n1-3 반환 값:1"), "E_TYPE")

    def test_refactoring_case_declaration_and_nested_reference(self):
        self.source.write_text(CONTACT, encoding="utf-8")
        stamped = self.base / "고정.omni"
        self.cli("stamp", self.source, stamped)
        self.cli("pack", self.package, stamped)
        obj = json.loads(self.package.read_bytes())
        identifier = next(n["id"] for n in obj["nodes"] if n["attributes"].get("name") == "번호")
        for original, suffix in [(stamped, "omni"), (self.package, "ons")]:
            with self.subTest(suffix=suffix):
                renamed = self.base / ("수정." + suffix)
                self.cli("rename", original, identifier, "조회된 번호", renamed)
                self.assertEqual(self.cli("run", renamed, "등록예제"), "내선 204")
                self.assertIn("조회된 번호", self.cli("show", renamed))
                if suffix == "ons":
                    after = json.loads(renamed.read_bytes())
                    self.assertNotEqual(obj["revision"], after["revision"])
                    export, again = self.base / "복원.omni", self.base / "재저장.ons"
                    self.cli("unpack", renamed, export)
                    self.cli("pack", again, export)
                    self.assertEqual(again.read_bytes(), renamed.read_bytes())

    def test_explicit_propagation_boundaries(self):
        signature = "결과<분수,글자>"
        fail = '전파(result<integer,text>.err("원인"))'
        success = "결과.전파(result<integer,text>.ok(7))"
        self.both(expr(signature, f"결과.성공({success} + 3)"), "성공(10)")
        self.both(expr(signature, f"결과.성공({fail} + 1 / 0)"), '실패("원인")')
        self.both(expr(signature, f"결과.성공(-{fail})"), '실패("원인")')
        self.both(main(signature, f"1-2 조건 값:{fail} = 0\n1-2-1 참일때\n1-2-1-1 반환 값:결과.성공(0)\n"
                       "1-2-2 거짓일때\n1-2-2-1 반환 값:결과.성공(1)"), '실패("원인")')
        self.both(main(signature, f"1-2 변수 이름:x 종류:정수 값:3\n1-3 바꾸기 대상:x 값:{fail}\n"
                       "1-4 반환 값:결과.성공(1 / 0)"), '실패("원인")')
        self.both(main(signature, '1-2 대조 값:전파(결과<선택<정수>,글자>.실패("중단"))\n'
                       "1-2-1 경우 패턴:있음(x)\n1-2-1-1 반환 값:결과.성공(x)\n1-2-2 경우 패턴:없음\n"
                       "1-2-2-1 반환 값:결과.성공(1/0)"), '실패("중단")')
        self.both(expr(signature, f"결과.성공(f(a:{fail},b:1/0))") +
                  "2 함수 이름:f\n2-1 입력 이름:a 종류:정수\n2-2 입력 이름:b 종류:분수\n"
                  "2-3 출력 종류:분수\n2-4 반환 값:b\n", '실패("원인")')
        # A failing callee returns to its own caller, which may handle the failure.
        inner = expr("결과<정수,글자>", '결과.성공(전파(결과<정수,글자>.실패("안쪽")))')
        outer = '2 함수 이름:다룸\n2-1 출력 종류:정수\n2-2 대조 값:main()\n' \
                '2-2-1 경우 패턴:성공(x)\n2-2-1-1 반환 값:x\n2-2-2 경우 패턴:실패(e)\n2-2-2-1 반환 값:5\n'
        self.both(inner + outer, "5", "다룸")

    def test_no_implicit_propagation_or_discard(self):
        self.rejected(expr("정수", "전파(결과<정수,글자>.성공(1))"), "E_TYPE")
        self.rejected(expr("결과<정수,글자>", "결과.성공(전파(결과<정수,정수>.실패(9)))"), "E_TYPE")
        self.rejected(expr("결과<정수,글자>", "결과.성공(전파(선택.있음(3)))"), "E_TYPE")
        source = main("정수", "1-2 호출 값:시도()\n1-3 반환 값:1")
        self.rejected(source + '2 함수 이름:시도\n2-1 출력 종류:결과<정수,글자>\n2-2 반환 값:결과.실패("x")\n',
                      "E_UNHANDLED")

    def test_legacy_keyword_names_and_persistent_propagation(self):
        legacy = expr("정수", "전파(3)") + "2 함수 이름:전파\n2-1 입력 이름:x 종류:정수\n2-2 출력 종류:정수\n2-3 반환 값:x\n"
        self.both(legacy, "3")
        self.both(main("판정", "1-2 상수 이름:option 값:5\n1-3 반환 값:option < 7"), "참")
        source = expr("결과<정수,글자>", '결과.성공(전파(결과<정수,글자>.성공(4)))')
        self.source.write_text(source, encoding="utf-8")
        stamped = self.base / "고정.omni"
        self.cli("stamp", self.source, stamped)
        self.assertIn("결과.전파", stamped.read_text(encoding="utf-8"))
        with stamped.open("a", encoding="utf-8") as f:
            f.write("\n2 함수 이름:전파\n2-1 출력 종류:글자\n2-2 반환 값:\"옛 이름\"\n")
        self.assertEqual(self.cli("run", stamped), "성공(4)")

    def test_type_budget(self):
        acceptable = "option<" * 32 + "integer" + ">" * 32
        self.both(expr(acceptable, "선택.없음()"), "없음")
        self.rejected(expr("option<" + acceptable + ">", "선택.없음()"), "E_RESOURCE")

    def test_three_valued_truth_tables(self):
        words = ("거짓", "모름", "참")
        for i, left in enumerate(words):
            self.both(expr("논리", f"not {left}"), words[2-i])
            for j, right in enumerate(words):
                with self.subTest(left=left, right=right):
                    self.both(expr("logic", f"{left} 그리고 {right}"), words[min(i,j)])
                    self.both(expr("논리", f"{left} or {right}"), words[max(i,j)])
                    expected = "모름" if i==1 or j==1 else ("참" if i==j else "거짓")
                    self.both(expr("논리", f"{left} = {right}"), expected)

    def test_logic_conditions_and_short_circuit(self):
        branches = "1-3-1 참일때\n1-3-1-1 반환 값:1\n1-3-2 거짓일때\n1-3-2-1 반환 값:0\n"
        unknown = "1-3-3 모름일때\n1-3-3-1 반환 값:2"
        for value, expected in [("참", "1"), ("거짓", "0"), ("미확인", "2")]:
            body = f"1-2 상수 이름:승인 종류:논리 값:{value}\n1-3 조건 값:승인\n"
            self.both(main("정수", body+branches+unknown), expected)
        missing = main("정수", "1-3 조건 값:모름\n"+branches)
        self.assertIn("모름일때", self.rejected(missing, "E_STRUCTURE"))
        self.rejected(main("정수", "1-3 조건 값:참\n"+branches+unknown), "E_STRUCTURE")
        self.rejected(expr("판정", "모름"), "E_TYPE")
        self.both(expr("논리", "거짓 and (1/0 = 1)"), "거짓")
        self.both(expr("논리", "참 or (1/0 = 1)"), "참")
        for op in ("and","or"):
            self.source.write_text(expr("논리",f"모름 {op} (1/0 = 1)"), encoding="utf-8")
            self.cli("run", self.source, error="E_ZERO_DIVIDE")
            self.cli("pack", self.package, self.source)
            self.cli("run", self.package, error="E_ZERO_DIVIDE")
            self.package.unlink()

    def test_observed_values_and_observation_records(self):
        a = '관측<정수>.미확인("자료 없음")'
        b = '관측<정수>.미확인("권한 없음")'
        known = "확인(7)"
        for left, right, ordinary, structural in [
            (a,a,"모름","참"), (a,b,"모름","거짓"), (a,known,"모름","거짓"),
            (known,known,"참","참"), (known,"확인(8)","거짓","거짓")
        ]:
            with self.subTest(left=left, right=right):
                self.both(expr("논리",f"{left} = {right}"), ordinary)
                self.both(expr("판정",f"관측.구조같음({left},{right})"), structural)
        self.both(expr("논리", f"있음({a}) != 있음({b})"), "모름")
        self.rejected(expr("판정",f"{a} = {a}"), "E_TYPE")
        self.rejected(expr("판정","관측.구조같음(1,1)"), "E_TYPE")

    def test_short_forms_and_name_collisions(self):
        self.both(expr("관측<선택<정수>>", "확인(없음)"), "확인(없음)")
        self.both(expr("결과<정수,글자>", "성공(ok)(4)"), "성공(4)")
        self.both(main("정수", "1-2 상수 이름:없음 값:9\n1-3 반환 값:없음"), "9")
        self.both(main("선택<정수>", "1-2 상수 이름:있음 값:9\n1-3 반환 값:선택.있음(있음)"), "있음(9)")
        self.both(expr("정수", "성공(5)") + "2 함수 이름:성공\n2-1 입력 이름:x 종류:정수\n2-2 출력 종류:정수\n2-3 반환 값:x", "5")

    def test_result_overwrite_scope_exit_and_alias(self):
        decl = "1-2 변수 이름:r 종류:결과<정수,정수> 값:실패(7)\n"
        for tail in (
            "1-3 반환 값:성공(0)",
            "1-3 바꾸기 대상:r 값:성공(0)\n1-4 반환 값:r",
            "1-3 상수 이름:복사 값:r\n1-4 반환 값:성공(0)",
            "1-3 상수 이름:묶음 값:있음(r)\n1-4 반환 값:성공(0)",
            "1-3 상수 이름:같음 값:r = r\n1-4 반환 값:성공(0)",
        ):
            with self.subTest(tail=tail):
                self.rejected(main("결과<정수,정수>", decl+tail), "E_UNHANDLED")
        self.both(main("결과<정수,정수>", decl+"1-3 바꾸기 대상:r 값:r\n1-4 반환 값:r"), "실패(7)")
        self.both(main("결과<정수,정수>", decl+"1-3 상수 이름:다음 값:r\n1-4 반환 값:다음"), "실패(7)")
        nested = "1-2 상수 이름:묶음 값:있음(결과<정수,정수>.실패(7))\n1-3 대조 값:묶음\n"
        self.rejected(main("정수", nested+"1-3-1 경우 패턴:있음(r)\n1-3-1-1 반환 값:0\n"
                           "1-3-2 경우 패턴:없음\n1-3-2-1 반환 값:0"), "E_UNHANDLED")
        local = "1-2 조건 값:참\n1-2-1 참일때\n1-2-1-1 상수 이름:r 값:결과<정수,정수>.성공(3)\n1-2-2 거짓일때\n1-3 반환 값:0"
        self.rejected(main("정수", local), "E_UNHANDLED")

    def test_path_merge_and_nested_forwarding(self):
        sig = "결과<정수,정수>"
        prefix = ("1 함수 이름:판단\n1-1 입력 이름:조건값 종류:판정\n1-2 출력 종류:결과<정수,정수>\n"
                  "1-3 변수 이름:r 종류:결과<정수,정수> 값:성공(7)\n1-4 조건 값:조건값\n")
        caller = "\n2 함수 이름:main\n2-1 출력 종류:결과<정수,정수>\n2-2 반환 값:판단(참)\n"
        branch = "1-4-1 참일때\n1-4-1-1 상수 이름:a 값:전파(r)\n1-4-2 거짓일때\n"
        self.rejected(prefix+branch+"1-5 반환 값:성공(0)"+caller, "E_UNHANDLED")
        self.both(prefix+branch+"1-4-2-1 상수 이름:b 값:전파(r)\n1-5 반환 값:성공(0)"+caller, "성공(0)")
        self.both(prefix+"1-4-1 참일때\n1-4-1-1 반환 값:r\n1-4-2 거짓일때\n1-5 반환 값:r"+caller, "성공(7)")
        # The right operand can be skipped, so it cannot unconditionally discharge r.
        self.rejected(main(sig, "1-2 상수 이름:r 종류:결과<판정,정수> 값:성공(참)\n"
                           "1-3 상수 이름:조건값 값:거짓 and 전파(r)\n1-4 반환 값:성공(0)"), "E_UNHANDLED")

    def test_failure_during_argument_evaluation(self):
        helper = ("2 함수 이름:f\n2-1 입력 이름:a 종류:결과<정수,정수>\n2-2 입력 이름:b 종류:정수\n"
                  "2-3 출력 종류:결과<정수,정수>\n2-4 반환 값:a\n")
        body = ("1-2 변수 이름:r 종류:결과<정수,정수> 값:성공(10)\n"
                "1-3 반환 값:f(a:r,b:전파(결과<정수,정수>.실패(2)))")
        self.rejected(main("결과<정수,정수>",body)+helper, "E_UNHANDLED")
        self.both(main("결과<정수,정수>",body.replace("실패(2)", "성공(2)"))+helper, "성공(10)")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Variants))
    report = {"suite": "typed-variants", "methods": result.testsRun, "passed": result.wasSuccessful(),
              "executable_sha256": hashlib.sha256(EXE.read_bytes()).hexdigest()}
    (ROOT / "build" / (EXE.stem + "-variants.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
