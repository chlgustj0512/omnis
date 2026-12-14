"""Round-trip multilingual syntax without translating user-owned data."""
from hashlib import sha256
import itertools
import json
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture


class ProjectionViews(NativeFixture):
    def source_file(self, code):
        self.source.write_bytes(code.encode())

    def project(self, path, *flags):
        return subprocess.check_output([EXE,"show",path,*flags],timeout=20).decode()

    def compare(self, expected, required=()):
        self.assertEqual(self.cli("run", self.source), expected)
        self.cli("pack", self.pkg, self.source)
        stored = self.pkg.read_bytes()
        for lang, labels in itertools.product(("ko","en","both"),("--explicit","--compact")):
            with self.subTest(lang=lang,labels=labels):
                args = ["--lang",lang,labels]
                shown = self.project(self.source,*args)
                for name in required:
                    self.assertIn(name,shown)
                visible = self.base/"읽기.omni"
                visible.write_bytes(shown.encode())
                self.assertEqual(self.cli("run",visible),expected)
                self.assertEqual(shown,self.project(visible,*args))
                pinned = self.base/"편집.omni"
                again = self.base/"편집.ons"
                self.cli("unpack",self.pkg,pinned,*args)
                self.cli("pack",again,pinned)
                self.assertEqual(again.read_bytes(),stored)
                pinned.unlink()
                again.unlink()

    def test_names_and_quoted_contents_are_not_keywords(self):
        literal = "함수(function) 값:value 정수 int \\u1112\\u1161\\u11ab"
        self.source_file(f'1 함수(function) 이름:main\n1-1 출력 글자\n'
                         f'1-2 const 함수 종류:글자 값:"{literal}"\n'
                         '1-3 반환 value:함수\n')
        self.compare("함수(function) 값:value 정수 int 한", (literal, "`함수`"))

    def test_nominal_types_and_builtins_in_same_program(self):
        self.source_file('1 묶음 이름:"integer"\n1-1 칸 이름:값 종류:정수\n'
                         '2 function main\n2-1 output 정수\n'
                         '2-2 const p type:`integer` value:`integer`(값:5)\n'
                         '2-3 const q value:묶음(record).copy(복사)(p,값:6)\n'
                         '2-4 return q.값\n')
        self.compare("6", ("`integer`","`값`"))

    def test_bare_constructor_never_becomes_a_same_named_function(self):
        self.source_file('1 function some\n1-1 input a type:integer\n1-2 output integer\n'
                         '1-3 return a+1\n2 함수 주함수\n2-1 출력 선택<정수>\n'
                         '2-2 반환 있음(some(5))\n')
        self.compare("있음(6)",("`some`",))

    def test_unknown_truth_and_missing_observation(self):
        self.source_file('1 function main\n1-1 output logic\n'
                         '1-2 const x type:observation<integer> value:미확인("사유")\n'
                         '1-3 return (x=x) and 논리.모름\n')
        both=self.project(self.source,"--lang","both")
        self.assertIn("미확인(unknown_value)",both)
        self.assertIn("모름(unknown_value)",both)
        self.compare("모름")

    def test_nested_patterns_and_named_args(self):
        self.source.write_bytes((ROOT/"examples/values/연락처.omni").read_bytes())
        self.compare("등록된 연락처 없음",("조회값","오류코드"))

    def test_dense_dependency_selection_and_patterns(self):
        self.source_file('2 function main\n2-4 output integer\n2-9 var x type:integer value:0\n'
                         '2-40 loop mode:each name:a items:[4,3]\n'
                         '2-40-10 set target:x value:x+a\n2-40-11 break target:"2-40"\n'
                         '2-41 return x\n8 function other\n8-1 output integer\n8-2 return 9\n')
        args=["--lang","ko","--explicit","--dense","1-3-2","--deps"]
        text=self.project(self.source,*args)
        self.assertIn('1-3-2 중단 대상:"1-3"',text)
        self.assertIn("바꾸기 대상:x 값:x+a",text)
        self.assertNotIn("other",text)
        self.source_file(text)
        self.assertEqual(self.cli("run",self.source),"4")

    def test_adjacent_bilingual_words_and_multiline_text(self):
        self.source_file('1 function(함수)name(이름):main\r\n1-1 output(출력)type:text\r\n'
                         '1-2 return(반환)value:"값\nname(이름)"\r\n')
        # Windows text stdout uses CRLF, while show preserves literal bytes.
        self.compare("값\r\nname(이름)",('"값\nname(이름)"',))

    def test_pinned_ids_and_error_lines(self):
        marker="249bf0b8-6110-4fb7-ad0f-310f814af393"
        self.source_file(f'1 함수 main\n1-10 출력 분수\n1-20 반환 3/0 @id:"{marker}"\n')
        self.cli("pack",self.pkg,self.source)
        pinned=self.base/"보기.omni"
        for lang in ("ko","en","both"):
            self.cli("unpack",self.pkg,pinned,"--lang",lang,"--compact")
            result=subprocess.run([EXE,"run",pinned],capture_output=True,timeout=15)
            self.assertEqual(result.returncode,2)
            self.assertIn(b":4 [1-20] E_ZERO_DIVIDE:",result.stderr)
            self.assertIn(marker.encode(),result.stderr)
            self.assertFalse(result.stdout)
            pinned.unlink()

    def test_expansion_and_existing_editor(self):
        self.source_file('1 함수 main\n1-1 출력 정수\n1-2 상수 점수 값:7\n1-3 반환 점수')
        self.assertIn('1-2 상수 이름:점수 값:7',self.project(self.source,"--explicit"))
        stamped=self.base/"고정.omni"
        self.cli("stamp",self.source,stamped)
        renamed=self.base/"고침.omni"
        self.cli("rename",stamped,"1-2","이름",renamed)
        self.assertEqual(self.cli("run",renamed),"7")
        self.assertIn("`이름`",self.project(renamed,"--lang","en","--explicit"))

    def test_invalid_flags_and_fields(self):
        self.source_file('1 함수 main\n1-1 출력 정수\n1-2 반환 5')
        for opts in [("--lang","xx"),("--lang",),("--compact","--explicit"),("--deps",),
                     ("--lang","ko","--lang","en"),("--dense","--dense")]:
            self.cli("show",self.source,*opts,error="E_VIEW")
        self.cli("pack",self.pkg,self.source)
        out=self.base/"out.omni"
        self.cli("unpack",self.pkg,out,"--dense",error="E_VIEW")
        self.assertFalse(out.exists())
        self.source_file('1 함수 main\n1-1 출력 정수\n1-2 반환 5 값:6')
        self.cli("check",self.source,error="E_FIELD")

    def test_many_string_literals(self):
        items=",".join(['"'+"가"*30+'"']*2048)
        self.source_file(f'1 function main\n1-1 output integer\n1-2 return list.length([{items}])')
        self.assertEqual(self.cli("run",self.source),"2048")
        self.cli("pack",self.pkg,self.source)
        pinned=self.base/"큰목록.omni"
        self.cli("unpack",self.pkg,pinned,"--lang","both","--compact")
        self.assertEqual(self.cli("run",pinned),"2048")


if __name__ == "__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(ProjectionViews))
    report={"suite":"projection","methods":result.testsRun,"passed":result.wasSuccessful(),
            "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-projection.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
