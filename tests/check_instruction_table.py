"""Cross-check the whole OBC1 table before compiling even an unrelated example."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import ROOT, read, run
from decode_instructions import CURRENT_OPS, decode
from test_package import canonical, revision

SIMPLE = ROOT / "examples/01-혼용-더하기.omni"
BOUNDED = ROOT / "src/assembly/읽기검사.omni"


def instructions(doc):
    nodes = {n["id"]: n for n in doc["nodes"]}
    fn, = (n for n in nodes.values() if n["kind"] == "function"
           and n["attributes"].get("module") == "명령배치" and n["attributes"]["name"] == "전체기록순서")
    result, = (nodes[x["id"]] for x in fn["children"] if nodes[x["id"]]["kind"] == "return")
    form, _, rows = result["attributes"]["value"]
    assert form == "list"
    return rows


def mutations(rows):
    # Modify only a temporary package. Never patch the compiler input source.
    for number, row in enumerate(rows):
        label, fields = (x[1] for x in row[2])
        assert label == ["text", CURRENT_OPS[number]] and fields[:2] == ["list", "list<text>"]
        payload = fields[2]
        fields[2] = payload[:-1] if payload else [["text", "a"]]
        yield "count", number
        fields[2] = payload
        if len(payload) >= 2:
            fields[2] = payload[::-1]
            yield "order", number
            fields[2] = payload
    rows[40], rows[45] = rows[45], rows[40]  # Identical payload, distinct stack input count.
    yield "number", 40
    rows[40], rows[45] = rows[45], rows[40]
    last = rows.pop()
    yield "missing", None
    rows.append(last)


def wire_numbers(seed, checker):
    """Exercise the Omnis writer's own range check, without reading its source."""
    def emit(numbers, width, same):
        flag = "참" if same else "거짓"
        items = [f"실행기록::기록칸(form:1,value:{n},width:{width},same:{flag})" for n in numbers]
        return run(seed, "run", checker, "실행기록::직렬화", "--arg", "[" + ",".join(items) + "]")

    for width in (0, 1):
        for same in (False, True):
            flags = (0 if width else 64) | (32 if same else 0)
            expected = []
            for n in range(len(CURRENT_OPS)):
                expected.append(min(n, 31) | flags)
                if n >= 31:
                    expected.append(n - 31)
            assert emit(range(len(CURRENT_OPS)), width, same) == f"성공({expected})"
    for n in (-1, len(CURRENT_OPS)):
        assert emit([n], 1, False) == '실패("E_WIRE_OPCODE")'


def cross_run(exe, previous, work):
    from check_checkout import PROGRAMS
    for n, (name, expected, args) in enumerate(PROGRAMS):
        source = ROOT / "examples" / (name + ".omni")
        older, newer = work / f"before-{n}.obc", work / f"after-{n}.obc"
        run(previous, "build", source, older)
        run(exe, "build", source, newer)
        assert older.read_bytes() == newer.read_bytes(), name
        assert run(previous, "run", newer, *args) == run(exe, "run", older, *args) == expected, name
    print(f"이전판과 예제 {len(PROGRAMS)}개 명령 파일 및 양방향 실행 일치")


def write_mutation(image, body, before, after):
    from hashlib import sha256
    assert len(before) == len(after) and before in body
    bad = body.replace(before, after, 1)
    image.write_bytes(bad + sha256(bad).hexdigest().encode())


def reject_text_image(exe, seed, image, body, before, after, *, stack=False):
    write_mutation(image, body, before, after)
    # A valid literal with the wrong type must reach the stack check.
    for runner in (exe, seed):
        run(runner, "run", image, error="E_OBC: 중간 명령" if stack else "E_OBC")


def record_construction(exe, seed, work):
    from test_modules import fn, record
    source = work / "guard.omni"
    api = record(1, "M", "visibility:public") + fn(2, "make", "R(v:7)", "module:M visibility:public", "R")
    record_scope, function_scope = b"\x05\x01R\x03\x01M", b"\x04make\x02\x03\x01M"
    for case, expr in (("factory", "M::make()"), ("direct", "M::R(v:7)"), ("copy", "묶음.복사(M::make(),v:7)")):
        image = work / f"guard-{case}.obc"
        source.write_bytes((api + fn(3, "main", f"({expr}).v")).encode())
        run(exe, "build", source, image)
        body = image.read_bytes()[:-64]
        # Only the scope changes. The same instructions returned 7 in every case.
        for runner in (exe, seed):
            assert run(runner, "run", image) == "7"
        changes = [(record_scope, 7, None if case == "factory" else "[3-2] E_CONSTRUCT")]
        if case == "factory":
            # No flag without a scope, out of range, or on a function declaration.
            changes.extend([(record_scope, 4, "E_OBC"), (record_scope, 8, "E_OBC"), (function_scope, 7, "E_OBC")])
        for marker, scope, error in changes:
            assert body.count(marker) == 1
            write_mutation(image, body, marker, marker[:-3] + bytes([scope]) + marker[-2:])
            for runner in (exe, seed):
                assert run(runner, "run", image, error=error) == ("" if error else "7")


def text_calls(exe, base, work):
    # Parse the expression in the Omnis generator directly. A failed host
    # parse can otherwise hide a disagreement by never invoking it.
    body, src = work / "expression.txt", work / "calls.omni"
    parser = (exe, "fold-file", base / "first/generator.obc", "글자분석::시작",
              "글자분석::읽기", "글자분석::식완료", "--read-file", body)
    for name, result, args, expected in (
        ("byte_length", "integer", ['"가"'], "3"),
        ("byte_at", "option<integer>", ['"A"', "0"], "있음(65)"),
        ("join", "text", ['["A","B"]'], "AB"),
        ("from_utf8", "result<text,text>", ["[65]"], '성공("A")'),
        ("replace", "result<text,text>", ['"AB"', '"A"', '"C"'], '성공("CB")'),
        ("from_number", "text", ["1/2"], "1/2"),
        ("exact_decimal", "text", ["1/2"], "0.5"),
        ("find_any", "option<integer>", ['"가B"', '"B"'], "있음(3)"),
        ("take_until", "option<text>", ['"AB"', "0", '"B"'], '있음("A")'),
    ):
        for actual in (args, args[:-1], args + ["1"]):
            expr = f"글자.{name}({','.join(actual)})"
            body.write_bytes(expr.encode())
            src.write_bytes(f"1 function main\n1-1 output {result}\n1-2 return {expr}\n".encode())
            tree = json.loads(run(*parser))["root"]
            fields = tree["payload"]["fields"]
            if actual == args:
                assert tree["tag"] == "ok", expr
                nodes = fields["nodes"]["list"]
                index = int(fields["root"]["value"])
                assert 1 <= index <= len(nodes), expr
                node = nodes[index-1]["fields"]
                assert node["kind"]["value"] == "call" and node["op"]["value"] == name
                assert len(node["children"]["list"]) == len(args)+1
                for tool in (base / "seed.exe", exe):
                    assert run(tool, "run", src) == expected, expr
            else:
                assert tree["tag"] == "err" and fields["code"]["value"] == "E_SYNTAX", expr
                assert int(fields["byteOffset"]["value"]) == len(expr.encode())-1
                issue = f"[1-2] E_SYNTAX: '글자.{name}'에는 입력 {len(args)}개"
                for tool in (base / "seed.exe", exe):
                    run(tool, "run", src, error=issue)

    for expr, issue in (
        ('text.replace("a",\n , "b")', ":4 [1-2] E_SYNTAX: 'text.replace'에는 입력 3개가 필요합니다. 2번째"),
        ('글자(text).바이트읽기(byte_at)("a")', "2번째 입력이 비어 있습니다"),
        ('text.join([text.from_number(1,2)])', "'text.from_number'에는 입력 1개가 필요합니다. 마지막 입력 뒤"),
        ("- " * 128 + "text.byte_at()", "[1-2] E_RESOURCE"),
    ):
        src.write_bytes(f"1 function main\n1-1 output integer\n1-2 return {expr}\n".encode())
        for tool in (base / "seed.exe", exe):
            run(tool, "run", src, error=issue)


def replace_text(exe, seed, work):
    source, image, package = (work / ("교체." + ext) for ext in ("omni", "obc", "ons"))
    source.write_text("""1 함수 바꿔
1-1 입력 원문 종류:글자
1-2 입력 찾을글 종류:글자
1-3 입력 새글 종류:글자
1-4 출력 결과<글자,글자>
1-5 반환 글자.교체(원문,찾을글,새글)
2 function main
2-1 output result<text,text>
2-2 return text.replace("aababab","abab","한")
""", encoding="utf8")
    run(exe, "pack", package, source)
    run(exe, "build", package, image)
    assert decode(image.read_bytes())["counts"]["text.replace"] == 2
    for runner in (exe, seed):
        for doc in (source, package, image):
            assert run(runner, "run", doc) == '성공("a한ab")'

    def args(*values):
        return [part for value in values for part in ("--arg", json.dumps(value, ensure_ascii=False))]

    for text, needle, new in [("", "a", ""), ("aaaaa", "aa", "b"), ("ab", "ab", ""),
                              ("가🙂가", "가", "가가"), ("é/e\u0301", "é", "글"),
                              ("a"*2048+"b", "a"*511+"b", "끝"), ("hello", "", "x")]:
        expected = f'성공("{text.replace(needle, new)}")' if needle else '실패("E_EMPTY")'
        assert run(exe, "run", image, "바꿔", *args(text, needle, new)) == expected
    # Packages can reorder declarations. Trace the return that uses parameters.
    site, = (node["id"] for node in read(package)["nodes"] if node["kind"] == "return"
             and node["attributes"]["value"][1][0] == "ref")
    for n, limit, reason in [(1024, "256KiB", "--run-memory"), (8192, "128MiB", "계산 예산")]:
        for doc, location in [(source, "[1-5]"), (image, f"[id={site}]")]:
            failure = subprocess.run([exe, "--run-memory", limit, "run", doc, "바꿔", *args("a"*n, "a", "b"*n)],
                                     capture_output=True, timeout=60)
            error = failure.stderr.decode()
            assert failure.returncode == 3 and not failure.stdout
            assert "E_RESOURCE" in error and reason in error and location in error, error
    for operands in ['1,"",""', '"",1,""', '"","",1', '"",""', '"","","",""']:
        source.write_text("1 function main\n1-1 output result<text,text>\n"
                          f"1-2 return text.replace({operands})\n", encoding="utf8")
        for runner in (exe, seed):
            run(runner, "run", source, error="[1-2] " + ("E_TYPE" if "1" in operands else "E_SYNTAX"))
    body = image.read_bytes()[:-64]
    marker = bytes([0x3f, 46 - 31, 6])
    assert body.count(marker) == 2
    reject_text_image(exe, seed, image, body, marker, bytes([0x3f, 46 - 31, 4]))
    # Replace only the middle literal "abab" with integer 1234.
    reject_text_image(exe, seed, image, body, bytes([0x21, 4, 4])+b"abab",
                      bytes([0x21, 1, 4])+b"1234", stack=True)
    # A larger budget can postpone the scheduled collection until after
    # the second buffer request. Keep the computed inputs and KMP table
    # live across that request, including the fallback in abababac.
    half = "abababac" * 80
    for fn, expr, unit, limits in [
            ("늘리기", f'글자.교체(글자.합치기(["{half}","{half}"]),글자.합치기(["aba","bac"]),글자.합치기(["!",조각]))',
             "abababac".replace("ababac", "!" + "y"*220), (40, 64)),
            ("이어서", '성공(글자.합치기([' + ",".join(["조각"]*160) + ']))', "y"*220, (64, 80))]:
        source.write_text(f"""1 함수 {fn}
1-1 입력 조각 종류:글자
1-2 출력 결과<글자,글자>
1-3 반환 {expr}
2 함수 주함수
2-1 출력 결과<정수,글자>
2-2 상수 처음 값:글자.바이트길이(전파({fn}(조각:"{'x'*220}")))
2-3 상수 두번째 값:전파({fn}(조각:"{'y'*220}"))
2-4 조건 값:전파(글자.교체(두번째,"{unit}",""))!=""
2-4-1 참일때
2-4-1-1 반환 실패("E_TEXT")
2-4-2 거짓일때
2-5 반환 성공(처음+글자.바이트길이(두번째))
""", encoding="utf8")
        built = work / (fn + ".obc")
        run(exe, "build", source, built)
        expected = f"성공({len(unit)*320})"
        assert run(seed, "run", built, "주함수") == expected
        for doc in (source, built):
            for limit in limits:
                assert run(exe, "--run-memory", f"{limit}KiB", "run", doc, "주함수") == expected
            run(exe, "--run-memory", "32KiB", "run", doc, "주함수", error="[1-3] E_RESOURCE")
    print("글자 메모리 · 선행 작업 회수, 교체 표와 임시 목록 유지, 실제 부족 위치 대조")
    print("글자 교체 · 한영 원문·패키지·명령 파일, 겹침·빈 찾을글·유니코드·실행 한도")


def exact_text(exe, seed, work):
    from fractions import Fraction
    from hashlib import sha256
    source, image, package = (work / ("수표기." + ext) for ext in ("omni", "obc", "ons"))
    source.write_text("""1 함수 표기
1-1 입력 값 종류:분수
1-2 출력 글자
1-3 반환 글자(text).수에서(from_number)(값)
2 function integerText
2-1 input from_number type:integer
2-2 output text
2-3 return text.from_number(from_number)
3 함수 main
3-1 출력 글자
3-2 반환 글자.수에서(-26/20)
4 함수 십진
4-1 입력 값 종류:분수
4-2 출력 글자
4-3 반환 글자(text).정확소수(exact_decimal)(값)
5 function decimalInteger
5-1 input exact_decimal type:integer
5-2 output text
5-3 return text.exact_decimal(exact_decimal)
6 함수 원래값
6-1 입력 값 종류:분수
6-2 출력 글자
6-3 반환 글자.합치기([글자.정확소수(값)," ",글자.수에서(값)])
""", encoding="utf8")
    run(exe, "pack", package, source)
    run(exe, "build", package, image)
    raw = image.read_bytes()
    operands = []
    decode(raw, operands)
    assert sorted(o["inputs"] for o in operands if o["data"] == "from_number" and o["type"] == 4) == [[1],[2],[2],[2]]
    assert sorted(o["inputs"] for o in operands if o["data"] == "exact_decimal" and o["type"] == 4) == [[1],[2],[2]]
    assert json.loads(run(exe,"profile",image,"--why"))["textBuild"]
    reader = work/"수읽기.obc"
    run(exe, "build", ROOT/"src/tools/수읽기.omni", reader)
    for runner in (exe, seed):
        for program in (source, package, image):
            assert run(runner,"run",program) == "-13/10"
            assert run(runner,"run",program,"integerText","--arg",-73) == "-73"
            assert run(runner,"run",program,"decimalInteger","--arg",-73) == "-73"
            assert run(runner,"run",program,"십진","--arg","-26/20") == "-1.3"
        run(runner,"run",image,"표기","--arg","1/0",error="E_ZERO_DIVIDE")
    for value in ("-0/7","-3/6","1.25e-1","33/11","1/3",f"{2**64-1}/{2**64-2}",
                  f"-{2**64}/3","9"*4096+"/7","1/"+"9"*4096):
        expected = str(Fraction(value))
        actual = run(exe, "run", image, "표기", "--arg", value)
        assert actual == expected
        assert run(exe,"run",reader,"수읽기::분수읽기","--arg",json.dumps(actual)) == f"성공(있음({expected}))"
    # The reader counts both the leading zero and the integer part.
    # Check each independent bound and keep borrowed large values intact.
    for value, expected in [
            ("-0/7","0"), ("-31/125","-0.248"), ("-1/3","-1/3"), ("19/600","19/600"),
            ("-1/10000","-0.0001"), ("1e-4095","0."+"0"*4094+"1"),
            (f"1/{2**4095}","0."+str(5**4095).zfill(4095)),
            (f"1/{2**4096}",f"1/{2**4096}"),
            (f"{2*10**4095-1}/2","9"*4095+".5"),
            (f"{2*10**4095+1}/2",f"{2*10**4095+1}/2")]:
        canonical = str(Fraction(value))
        assert run(exe,"run",image,"원래값","--arg",value) == expected+" "+canonical
        assert run(exe,"run",reader,"수읽기::분수읽기","--arg",json.dumps(expected)) == f"성공(있음({canonical}))"
    # Same exact amount via two different reductions at the reader's digit limit.
    n = 10**2276 + 991797
    fraction = f"-{n}/{2**5 * 5**4095}"
    decimal = "-0." + str(n * 2**4090).zfill(4095)
    assert str(Fraction(decimal)) == fraction
    assert run(exe,"run",image,"십진","--arg",fraction) == decimal
    for spelling in (fraction, decimal):
        assert run(exe,"run",reader,"수읽기::분수읽기","--arg",json.dumps(spelling)) == f"성공(있음({fraction}))"
    print("큰 수 · 4,095자리 소수와 약분된 분수를 다시 읽어 같은 값 확인")
    for op in ("수에서","정확소수"):
        for arg in ['"7"', "논리.모름", "없음", "있음(5)", "signed<8>.of(7)", "0b10"]:
            source.write_text(f"1 함수 main\n1-1 출력 글자\n1-2 반환 글자.{op}({arg})\n",encoding="utf8")
            run(exe,"run",source,error="[1-2] E_TYPE")
    # Keep a valid digest while changing only the primitive's declared input or result.
    for code in (43,44):
        body, marker = raw[:-64], bytes([0x25,4,code,1])
        assert body.count(marker)==1
        for replacement in (bytes([0x25,4,code,3]),bytes([0x25,1,code,1])):
            bad = body.replace(marker,replacement)
            image.write_bytes(bad+sha256(bad).hexdigest().encode())
            for runner in (exe,seed):
                run(runner,"run",image,error="E_OBC")
    print("수 표기 · 정수와 분수의 한영 표기, 약분·재입력과 잘못된 자료형 거절")


def find_any(exe, seed, work, previous=None):
    from hashlib import sha256
    source, image, package = (work / ("하나찾기." + ext) for ext in ("omni", "obc", "ons"))
    # A source literal avoids the Windows command line limit for offsets over 16 bits.
    prefix = "가🙂" * 10000
    source.write_text(f"""1 함수 찾기
1-1 입력 원문 종류:글자
1-2 입력 find_any 종류:글자
1-3 출력 선택<정수>
1-4 반환 글자(text).하나찾기(find_any)(원문,find_any)
2 function main
2-1 output option<integer>
2-2 return text.find_any("가🙂끝","끝🙂")
3 함수 긴글
3-1 출력 선택<정수>
3-2 반환 글자.하나찾기("{prefix}끝","각😁끝")
""", encoding="utf8")
    run(exe, "pack", package, source)
    run(exe, "build", package, image)
    raw = image.read_bytes()
    operands, table = [], {}
    decode(raw, operands, table_trace=table)
    result, = table["rows"]
    assert (result["type"], result["family"], result["first"]) == (6, "option", 1)
    assert [o["inputs"] for o in operands if o["data"] == "find_any" and o["type"] == 6] == [[4, 4]] * 3
    profile = json.loads(run(exe, "profile", image, "--why"))
    assert profile["textRead"] and not profile["textBuild"]
    assert profile["reasons"]["textRead"]["operator"] == "find_any"
    if previous:
        # Comparison runners can predate find_any or already implement it.
        probe = subprocess.run([previous, "run", source], capture_output=True, timeout=60)
        if probe.returncode:
            assert probe.returncode == 2 and not probe.stdout and b"E_SYNTAX" in probe.stderr, probe
            run(previous, "run", image, error="E_OBC")
        else:
            assert probe.stdout.decode().strip() == run(previous, "run", image) == "있음(3)"
    for runner in (exe, seed):
        for doc in (source, package, image):
            assert run(runner, "run", doc) == "있음(3)"
        assert run(runner, "run", image, "긴글") == f"있음({len(prefix.encode())})"
    for text, choices in [("", "a"), ("abc", ""), ("각😁", "가🙂"), ("abc", "caa"),
                          ("가각", "각"), ("🙂😁", "😁"), ("\U0010ffff", "\U0010ffff"), ("é/e\u0301", "\u0301"),
                          ('한글\n"글"', '"\\\n'), ("ab"*1500 + "끝", "끝")]:
        pos = next((i for i, char in enumerate(text) if char in choices), None)
        expected = "없음" if pos is None else f"있음({len(text[:pos].encode())})"
        args = [part for value in (text, choices) for part in ("--arg", json.dumps(value, ensure_ascii=False))]
        assert run(exe, "run", image, "찾기", *args) == expected, (text, choices)
    for args in ['1,""', '"",1', '""', '"","",""']:
        source.write_text("1 function main\n1-1 output option<integer>\n"
                          f"1-2 return text.find_any({args})\n", encoding="utf8")
        run(exe, "run", source, error="[1-2] " + ("E_TYPE" if "1" in args else "E_SYNTAX"))
    body, marker = raw[:-64], bytes([0x26, 6, 45, 4, 4])
    assert body.count(marker) == 3
    for at in (1, 3, 4):  # Wrong result, first or second operand with a valid digest.
        bad = bytearray(body)
        bad[body.index(marker) + at] = 1
        image.write_bytes(bad + sha256(bad).hexdigest().encode())
        for runner in (exe, seed):
            run(runner, "run", image, error="E_OBC")
    print("글자 하나찾기 · 한영 혼용, 첫 글자의 UTF-8 바이트 위치, 긴 글과 잘못된 자료형 거절")


def take_until(exe, seed, work, previous=None):
    source, image, package = (work / ("구간." + ext) for ext in ("omni", "obc", "ons"))
    source.write_text("""1 함수 구간
1-1 입력 원문 종류:글자
1-2 입력 시작 종류:정수
1-3 입력 구분 종류:글자
1-4 출력 선택<글자>
1-5 반환 글자(text).구분전까지(take_until)(원문,시작,구분)
2 function main
2-1 output option<text>
2-2 return text.take_until("한둘🎧셋",3,"🎧")
3 function local
3-1 output option<text>
3-2 return text.take_until("a,b",1,",")
""", encoding="utf8")
    run(exe, "pack", package, source)
    run(exe, "build", package, image)
    raw = image.read_bytes()
    assert decode(raw)["counts"]["text.take_until"] == 3
    why = json.loads(run(exe, "profile", image, "--why"))
    assert why["textBuild"] and why["reasons"]["textBuild"]["operation"] == "text.take_until"
    if previous:
        run(previous, "run", image, error="E_OBC")
    for runner in (exe, seed):
        for doc in (source, package, image):
            assert run(runner, "run", doc) == '있음("둘")'
            assert run(runner, "run", doc, "local") == '있음("")'
    # Use code point boundaries from Python, never an OK prefix of an invalid offset.
    for text, stops in [("", ""), ("가🎧e\u0301!끝", "🎤!"), ("🙂가🙂", "🙂가"),
                        ("abc", ""), ("a한a", "한"), ("🐈🐈", "🐉"), ("é/e\u0301", "\u0301")]:
        boundaries = {len(text[:i].encode()): i for i in range(len(text)+1)}
        for start in [-1, *range(len(text.encode())+2), 10**32]:
            expected = "없음"
            if start in boundaries:
                tail = text[boundaries[start]:]
                end = next((i for i, c in enumerate(tail) if c in stops), len(tail))
                expected = f'있음("{tail[:end]}")'
            args = [part for v in (text, start, stops) for part in ("--arg", json.dumps(v, ensure_ascii=False))]
            assert run(exe, "run", image, "구간", *args) == expected, (text, start, stops)
    for operands in ['1,0,""', '"","0",""', '"",0,1', '"",0', '"",0,"",0']:
        source.write_text("1 function main\n1-1 output option<text>\n"
                          f"1-2 return text.take_until({operands})\n", encoding="utf8")
        code = "E_SYNTAX" if operands.count(",") != 2 else "E_TYPE"
        for runner in (exe, seed):
            run(runner, "run", source, error="[1-2] " + code)
    body = raw[:-64]
    marker = bytes([0x3f, 47 - 31, 6])
    assert body.count(marker) == 3
    for change in (bytes([0x3f, 47 - 31, 4]), bytes([0x3f, 46 - 31, 6])):
        reject_text_image(exe, seed, image, body, marker, change)
    # Keep both the operation and the result type. Only 3 becomes "3".
    reject_text_image(exe, seed, image, body, bytes([0x21, 1, 1])+b"3",
                      bytes([0x21, 4, 1])+b"3", stack=True)
    source.write_text("""1 function main
1-1 output integer
1-2 match text.take_until("abc",1,"c")
1-2-1 case pattern:some(v)
1-2-1-1 return 1
1-2-2 case pattern:none
1-2-2-1 return 0
""", encoding="utf8")
    for target in ("--rv64", "--rv64-virt"):
        out = work / "span.elf"
        run(exe, "build", source, out, target, "main", error="[1-2] E_RV_OP")
        assert not out.exists()
    print("글자 구간 · 한영 혼용, 유니코드 경계, 빈 구간, 저장 자료형과 기기 거절 위치")


def reordered_seed(zig, seed, work):
    """Recompile a private copy after permuting only the internal operation IDs."""
    import os
    import shutil
    from check_checkout import PROGRAMS

    src = work / "src"
    shutil.copytree(ROOT / "src", src)
    table = src / "ir/instructions.inc"
    lines = table.read_bytes().splitlines(keepends=True)
    slots = [k for k, line in enumerate(lines) if line.startswith((b"OM_CODE(", b"OM_LOCAL("))]
    assert len(slots) >= len(CURRENT_OPS) and b"IR_TICK," in lines[slots[0]]
    # Preserve zero initialization. No spelling, wire number or operand changes.
    reverse = [lines[k] for k in slots[:0:-1]]
    for k, line in zip(slots[1:], reverse, strict=True):
        lines[k] = line
    table.write_bytes(b"".join(lines))
    probe = work / "reordered.exe"
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/global"),
               ZIG_LOCAL_CACHE_DIR=str(ROOT / ".tools/zig-cache/local"))
    subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-mcpu=x86_64", "-std=c11",
                    "-Wall", "-Wextra", "-Werror", "-pedantic", "-O2", "-g0", "-s",
                    src / "seed/main.c", src / "seed/number.c", "-municode", "-lnormaliz", "-lbcrypt",
                    "-o", probe], env=env, check=True, timeout=240)
    raw = work / "probe.bin"
    raw.write_bytes(b"ab")
    cases = [(ROOT / "examples" / (name + ".omni"), args, expected) for name, expected, args in PROGRAMS]
    cases.append((BOUNDED, ("주함수", "--read-file", raw), "성공(성공(1))"))
    for n, (path, args, expected) in enumerate(cases):
        a, b = work / f"standard-{n}.obc", work / f"reordered-{n}.obc"
        run(seed, "build", path, a)
        run(probe, "build", path, b)
        assert a.read_bytes() == b.read_bytes(), path
        assert run(probe, "run", a, *args) == run(seed, "run", b, *args) == expected, path
    print(f"내부 번호 재배치 · {len(slots)-1}개 역순 배치, {len(cases)}개 명령 파일과 양방향 실행 일치")


def check(exe, base, work, previous=None):
    assert previous != exe, "choose a different comparison runner"
    runners = (exe, previous) if previous else (exe,)
    seed = base / "seed.exe"
    record_construction(exe, seed, work)
    text_calls(exe, base, work)
    replace_text(exe, seed, work)
    exact_text(exe, seed, work)
    find_any(exe, seed, work, previous)
    take_until(exe, seed, work, previous)
    src = base / "first/contracts.omni"
    path = work / "contracts.ons"
    run(seed, "pack", path, src)
    original = path.read_bytes()
    doc = read(path)
    rows = instructions(doc)
    assert len(rows) == len(CURRENT_OPS)
    data = work / "data.bin"
    data.write_bytes(b"ab")
    good = work / "control.obc"
    run(seed, "build", path, good)
    wire_numbers(seed, good)
    for source, args, expected in ((SIMPLE, (), "5"), (BOUNDED, ("주함수", "--read-file", data), "성공(성공(1))")):
        fresh = work / (source.stem + ".obc")
        run(exe, "build", source, fresh, "--checker", good)
        if source == BOUNDED:
            assert decode(fresh.read_bytes())["counts"]["file.read_chunk_max"] == 1
        for index, runner in enumerate(runners):
            baseline = work / f"control-{index}-{source.stem}.obc"
            run(runner, "build", source, baseline)
            assert fresh.read_bytes() == baseline.read_bytes()
            assert run(runner, "run", fresh, *args) == expected
    faults, accepted = Counter(), Counter()
    bad = work / "invalid.ons"
    for i, (kind, number) in enumerate(mutations(rows)):
        doc["revision"] = revision(doc)
        bad.write_bytes(canonical(doc))
        checker = work / f"invalid-{i}.obc"
        run(seed, "build", bad, checker)
        for index, runner in enumerate(runners):
            out = work / f"candidate-{i}-{index}.obc"
            r = subprocess.run([runner, "build", SIMPLE, out, "--checker", checker],
                               capture_output=True, timeout=60)
            error = r.stderr.decode()
            if runner == previous and not r.returncode:
                assert out.is_file() and not error
                accepted[kind] += 1
                continue
            assert r.returncode == 2 and not r.stdout and not out.exists(), (kind, number, r)
            assert not list(work.glob("*.omnis-*")), error
            if runner == previous:
                # Earlier builds sometimes caught the error only when writing the specific operation.
                assert any(code in error for code in ("E_INSTRUCTION", "E_LAYOUT", "E_OBC")), error
            else:
                assert "E_INSTRUCTION" in error, error
                assert "명령표" in error and SIMPLE.name not in error, error
                if number is not None:
                    assert f"{number}번" in error and CURRENT_OPS[number] in error, error
                faults[kind] += 1
    doc["revision"] = revision(doc)
    assert original == canonical(doc) == path.read_bytes()
    assert faults["count"] == len(CURRENT_OPS) and faults["order"] == 14
    assert faults["number"] == faults["missing"] == 1
    print(f"명령표 · 저장 번호 {len(rows)}개, 항목 수 {faults['count']}건, 순서 {faults['order']}건, "
          "같은 형식의 번호 교환과 누락 거절, 정상 검사기와 기본 실행 파일 일치")
    if previous:
        cross_run(exe, previous, work)
        print(f"이전판 비교 · 구판에 없는 명령을 포함한 현행 명령표 변형 {faults.total()}건 중 "
              f"빌드 허용 {accepted.total()} → 0, {dict(accepted)}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--zig", type=Path, help="compile a private seed with reordered instructions")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        check(args.exe.resolve(strict=True), args.base.resolve(strict=True), Path(tmp),
              args.previous and args.previous.resolve(strict=True))
        if args.zig:
            reordered_seed(args.zig.resolve(strict=True), args.base.resolve(strict=True) / "seed.exe", Path(tmp))
