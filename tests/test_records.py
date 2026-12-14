"""Exercise nominal records through the native source, package and editor commands."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from test_collections import EXE, ROOT, NativeFixture, expression, program
from test_package import canonical, revision

EXAMPLE = ROOT / "examples/records/선수.omni"
PLAYER = ('2 record name:선수\n2-1 field name:성명 type:text\n'
          '2-2 field name:점수 type:integer\n2-3 field name:별명 type:option<text>\n')
PLAYER_VALUE = '선수(성명:"민지", 점수:30)'
PAIR = ('2 record name:쌍\n2-1 field name:왼쪽 type:result<integer,text>\n'
        '2-2 field name:오른쪽 type:result<integer,text>\n')


class Records(NativeFixture):
    def test_player(self):
        self.cli("pack", self.pkg, EXAMPLE)
        for entry, expected in [("주함수", "30"), ("누구", "민지"), ("별명확인", "없음"), ("득점전후","[30, 35]")]:
            for path in (self.pkg, EXAMPLE):
                self.assertEqual(self.cli("run", path, entry), expected)

    def test_required_optional_and_field_selection(self):
        for value, expected, typ in [
            (PLAYER_VALUE, '선수(성명: "민지", 점수: 30, 별명: 없음)', "선수"),
            ('선수(점수:30, 별명:있음("주장"), 성명:"민지").별명', '있음("주장")', "option<text>"),
            (PLAYER_VALUE + ".점수", "30", "integer"),
            ('선수(점수:0,별명:없음,성명:"").점수', "0", "integer"),
            ('등록().값', "없음", "option<option<text>>"),
        ]:
            with self.subTest(value=value):
                extra = '3 묶음 이름:등록\n3-1 칸 이름:값 종류:선택<선택<글자>>\n'
                self.both(expression(typ, value) + PLAYER + extra, expected)
        for value, error in [('선수(성명:"민지")', "E_ARGUMENT"),
                             ('선수("민지",30)', "E_ARGUMENT"),
                             ('선수(점수:1,점수:2,성명:"민지")', "E_ARGUMENT"),
                             ('선수(성명:"민지",점수:"30")', "E_TYPE"),
                             ('선수(성명:"민지",점수:3,등급:2)', "E_FIELD"),
                             (PLAYER_VALUE + ".등급", "E_FIELD"), ('"민지".점수', "E_TYPE")]:
            self.rejects(expression("선수", value) + PLAYER, error)

    def test_nested_records_in_containers_and_named_arguments(self):
        decl = "3 record name:팀\n3-1 field name:선수단 type:list<선수>\n"
        value = "팀(선수단:[" + PLAYER_VALUE + "]).선수단"
        self.both(expression("option<선수>", value + "[1]") + PLAYER + decl,
                  '있음(선수(성명: "민지", 점수: 30, 별명: 없음))')
        self.both(expression("list<선수>", "list<선수>.of()") + PLAYER, "[]")
        self.both(expression("option<선수>", "option<선수>.none()") + PLAYER, "없음")
        fn = "3 함수 이름:읽기\n3-1 입력 이름:p 종류:선수\n3-2 출력 종류:정수\n3-3 반환 값:p.점수\n"
        self.both(expression("integer", "읽기("+PLAYER_VALUE+")") + PLAYER + fn, "30")

    def test_equality_and_nominal_distinction(self):
        r = "2 record name:R\n2-1 field name:x type:logic\n2-2 field name:y type:integer\n"
        for rhs, answer in [("R(y:7,x:모름)", "모름"), ("R(x:모름,y:8)", "거짓")]:
            self.both(expression("logic", "R(x:모름,y:7) = " + rhs) + r, answer)
        self.both(expression("판정", "관측.구조같음(확인(R(x:모름,y:2)),확인(R(y:2,x:모름)))") + r, "참")
        self.both(expression("판정", PLAYER_VALUE + ' = 선수(점수:30,성명:"민지",별명:없음)') + PLAYER, "참")
        other = r.replace("2 record name:R", "3 record name:S").replace("2-", "3-")
        self.rejects(expression("logic", "R(x:참,y:1) = S(x:참,y:1)") + r + other, "E_TYPE")
        self.rejects(expression("R", "S(x:참,y:1)") + r + other, "E_TYPE")

    def test_field_counts_and_empty_record(self):
        self.both(expression("빈묶음", "빈묶음()") + "2 묶음 이름:빈묶음\n", "빈묶음()")
        fields = "".join(f"2-{i+1} 칸 이름:f{i} 종류:정수\n" for i in range(64))
        arguments = ",".join(f"f{i}:{i}" for i in reversed(range(64)))
        self.both(expression("정수", "행(" + arguments + ").f63") + "2 묶음 이름:행\n" + fields, "63")

    def test_copy_preserves_unspecified_fields_and_checks_replacements(self):
        initial = '선수(성명:"민지",점수:30,별명:있음("주장"))'
        self.both(expression("선수", "record.copy(" + initial + ',성명:"다빈",점수:0)') + PLAYER,
                  '선수(성명: "다빈", 점수: 0, 별명: 있음("주장"))')
        self.both(expression("선택<글자>", "묶음.복사(" + initial + ',별명:없음).별명') + PLAYER, "없음")
        self.both(program("선수","1-2 상수 이름:복사 값:"+initial+"\n1-3 반환 값:record.copy(복사)") + PLAYER,
                  '선수(성명: "민지", 점수: 30, 별명: 있음("주장"))')
        self.rejects(expression("정수","record.copy(1)"), "E_TYPE")
        self.rejects(expression("선수","record.copy("+initial+",점수:8,점수:9)") + PLAYER, "E_ARGUMENT")
        self.rejects(expression("선수","record.copy("+initial+',점수:"9")') + PLAYER, "E_TYPE")
        init = '1-2 상수 이름:p 값:쌍(왼쪽:성공(1),오른쪽:실패("오류"))\n'
        replace = "묶음.복사(p,왼쪽:성공(2))"
        self.rejects(program("쌍",init+"1-3 반환 값:"+replace) + PAIR, "E_UNHANDLED")
        process = "1-3 대조 값:p.왼쪽\n1-3-1 경우 패턴:성공(x)\n1-3-2 경우 패턴:실패(e)\n"
        self.both(program("쌍",init+process+"1-4 반환 값:"+replace) + PAIR, '쌍(왼쪽: 성공(2), 오른쪽: 실패("오류"))')

    def test_recursive_definitions_and_observable_depth(self):
        tree = "2 묶음 이름:가지\n2-1 칸 이름:다음 종류:선택<가지>\n"
        val = "가지(다음:있음(가지()))"
        self.both(expression("판정", f"{val} = {val}") + tree, "참")
        self.both(expression("선택<가지>", val + ".다음") + tree, "있음(가지(다음: 없음))")
        mutual = "2 record name:A\n2-1 field name:b type:B\n3 record name:B\n3-1 field name:a type:list<A>\n"
        self.both(expression("정수", "list.length(A(b:B(a:[])).b.a)") + mutual, "0")
        self.rejects(expression("정수", "1") + mutual.replace("list<A>", "A"), "E_TYPE")
        self.rejects(expression("정수", "1") + tree.replace("선택<가지>", "가지"), "E_TYPE")
        chain = ("1-2 var name:x type:가지 value:가지()\n1-3 loop mode:times count:180\n"
                 "1-3-1 set target:x value:가지(다음:있음(x))\n1-4 return value:")
        self.both(program("가지", chain + "x") + tree, "", error="E_RESOURCE")
        self.both(program("판정", chain + "x = x") + tree, "", error="E_RESOURCE")

    def test_field_obligations_are_independent(self):
        init = '1-2 상수 이름:p 값:쌍(왼쪽:성공(1),오른쪽:실패("오류"))\n'
        left = '1-3 대조 값:p.왼쪽\n1-3-1 경우 패턴:성공(x)\n1-3-2 경우 패턴:실패(e)\n'
        self.both(program("result<integer,text>", init + left + "1-4 반환 값:p.오른쪽") + PAIR, '실패("오류")')
        self.rejects(program("integer", init + left + "1-4 반환 값:0") + PAIR, "E_UNHANDLED")
        self.rejects(program("result<integer,text>", init + "1-3 반환 값:p.왼쪽") + PAIR, "E_UNHANDLED")
        self.both(program("result<integer,text>", init + left + "1-4 상수 이름:q 값:p\n1-5 반환 값:q.오른쪽") + PAIR, '실패("오류")')
        temp = '쌍(왼쪽:성공(1),오른쪽:실패("오류")).왼쪽'
        self.rejects(expression("result<integer,text>", temp) + PAIR, "E_UNHANDLED")
        extra = "3 record name:외부\n3-1 field name:내용 type:쌍\n"
        body = init + "1-3 상수 이름:q 값:외부(내용:p)\n" + left.replace("1-3", "1-4").replace("p.왼쪽", "q.내용.왼쪽")
        self.both(program("result<integer,text>", body + "1-5 반환 값:q.내용.오른쪽") + PAIR + extra, '실패("오류")')

    def test_default_none_and_failure_order(self):
        opt = "2 record name:보고\n2-1 field name:추가 type:option<result<integer,text>>\n"
        self.both(program("정수", "1-2 상수 이름:x 값:보고()\n1-3 반환 값:1") + opt, "1")
        stage = "2 record name:R\n2-1 field name:r type:result<integer,text>\n2-2 field name:n type:integer\n"
        result = 'result<integer,text>.err("앞")'
        fail = '전파(result<integer,text>.err("뒤"))'
        self.rejects(program("result<R,text>", f"1-2 반환 값:성공(R(r:{result},n:{fail}))") + stage, "E_UNHANDLED")
        self.both(program("result<R,text>", f"1-2 반환 값:성공(R(n:{fail},r:{result}))") + stage, '실패("뒤")')

    def test_duplicate_definitions_wrong_scope_and_immutable_fields(self):
        for decl, error in [
            (PLAYER + "3 묶음 이름:선수\n", "E_NAME"),
            (PLAYER + "2-4 칸 이름:점수 종류:글자\n", "E_NAME"),
            (PLAYER + "3 함수 이름:선수\n3-1 출력 종류:정수\n3-2 반환 값:0\n", "E_NAME"),
            ("2 묶음 이름:R\n2-1 반환 값:1\n", "E_STRUCTURE"),
            ("2 칸 이름:x 종류:정수\n", "E_STRUCTURE"),
            ("2 묶음 이름:R\n2-1 칸 이름:x 종류:없는종류\n", "E_UNSUPPORTED"),
        ]:
            self.rejects(expression("정수", "1") + decl, error)
        self.rejects(program("정수", "1-2 변수 이름:p 종류:선수 값:" + PLAYER_VALUE +
                             "\n1-3 바꾸기 대상:p.점수 값:9\n1-4 반환 값:p.점수") + PLAYER, "E_IMMUTABLE")

    def test_package_rename_nested_types_and_round_trip(self):
        main = expression("list<option<선수>>", "list<option<선수>>.of(있음(" + PLAYER_VALUE + "))")
        self.source.write_text(main, encoding="utf-8")
        library = self.base / "정의.omni"
        library.write_text(PLAYER, encoding="utf-8")
        self.cli("pack", self.pkg, self.source, library)
        self.source.unlink()
        library.unlink()
        doc = json.loads(self.pkg.read_bytes())
        rec = next(n for n in doc["nodes"] if n["kind"] == "record")
        field = next(n for n in doc["nodes"] if n["attributes"].get("name") == "점수")
        typ = next(n for n in doc["nodes"] if n["kind"] == "output")["attributes"]["type"]
        self.assertEqual(typ, ["list", ["option", ["record", rec["id"]]]])
        one, two = self.base/"one.ons", self.base/"two.ons"
        self.cli("rename", self.pkg, rec["id"], "등록 선수", one)
        self.cli("rename", one, field["id"], "최종 점수", two)
        updated = json.loads(two.read_bytes())
        self.assertEqual(revision(updated), updated["revision"])
        self.assertEqual([n["id"] for n in doc["nodes"]], [n["id"] for n in updated["nodes"]])
        self.assertIn("최종 점수", self.cli("run", two))
        view = self.cli("show", two)
        self.assertIn("등록 선수", view)
        self.assertNotIn("@", view)
        self.cli("unpack", two, self.source)
        self.cli("pack", self.base/"again.ons", self.source)
        self.assertEqual((self.base/"again.ons").read_bytes(), two.read_bytes())

    def test_stamp_and_same_spelling_different_owner(self):
        other = "3 record name:B\n3-1 field name:점수 type:integer\n"
        self.source.write_text(expression("정수", PLAYER_VALUE + ".점수+B(점수:4).점수") + PLAYER + other, encoding="utf-8")
        pinned, renamed, second = (self.base/name for name in ("pinned.omni","renamed.omni","second.omni"))
        self.cli("stamp", self.source, pinned)
        self.cli("rename", pinned, "2-2", "최종 점수", renamed)
        self.assertEqual(self.cli("run", renamed), "34")
        self.assertIn("B(점수:4).점수", self.cli("show", renamed))
        self.cli("stamp", renamed, second)
        self.assertEqual(renamed.read_bytes(), second.read_bytes())

    def test_builtin_family_names_as_record_variables(self):
        for name in ("목록", "result", "논리", "묶음"):
            body = f"1-2 상수 이름:{name} 값:{PLAYER_VALUE}\n1-3 반환 값:{name}.점수"
            self.both(program("integer", body) + PLAYER, "30")

    def test_read_subtree_by_position_and_id(self):
        text = ('1 function name:main\r\n1-1 output type:text @id:"3b1ddfe8-ab6d-4a61-b8b9-2e184b555c85"\r\n'
                '2 function name:other\r\n1-2 return value:"첫줄\n2-99 가짜 번호"\r\n'
                '2-1 output type:integer\r\n2-2 return value:7')
        self.source.write_bytes(text.encode())
        self.assertEqual(self.cli("run",self.source),"첫줄\n2-99 가짜 번호".replace("\n","\r\n"))
        focus = self.cli("show",self.source,"1").replace("\r\n","\n")
        self.assertEqual(focus,'1 function name:main\n1-1 output type:text\n1-2 return value:"첫줄\n2-99 가짜 번호"')
        self.cli("pack",self.pkg,self.source)
        self.assertRegex(self.cli("show",self.pkg,"3b1ddfe8-ab6d-4a61-b8b9-2e184b555c85"), r'^\d+-1 output type:text$')
        self.cli("show",self.pkg,"404",error="E_ID")

    def test_corrupt_nominal_ids_rejected(self):
        self.source.write_text(expression("선수", PLAYER_VALUE) + PLAYER, encoding="utf-8")
        self.cli("pack", self.pkg, self.source)
        original = json.loads(self.pkg.read_bytes())
        name_id = next(n["id"] for n in original["nodes"] if n["attributes"].get("name") == "성명")
        for typ in (["record", name_id], ["record"], ["list", "integer"], "선수"):
            doc = deepcopy(original)
            next(n for n in doc["nodes"] if n["kind"] == "output")["attributes"]["type"] = typ
            doc["revision"] = revision(doc)
            self.pkg.write_bytes(canonical(doc))
            error = "E_TYPE" if typ == ["list", "integer"] else "E_PACKAGE"
            self.cli("check", self.pkg, error=error)
            self.cli("unpack", self.pkg, self.base/"invalid.omni", error=error)
            self.assertFalse((self.base/"invalid.omni").exists())


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Records))
    report = {"suite":"records", "methods":result.testsRun, "passed":result.wasSuccessful(),
              "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-records.json")).write_text(json.dumps(report,indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
