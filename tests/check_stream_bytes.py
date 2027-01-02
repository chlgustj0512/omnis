"""Exercise typed byte output through the same preflight, ticket and publication as text."""
import argparse
import csv
from fractions import Fraction
from hashlib import sha256
from itertools import permutations
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, LIB, LOCK, maps
from check_driver_inputs import built, driver, providers
from check_refactor import digest, run

ROOT = Path(__file__).resolve().parents[1]
SWAP = ROOT/"examples/media/좌우교환.omni"
ENTRIES = ["준비", "좌우교환", "완료"]


def program(kind, expr, prefix="", *, sources=1):
    chunks = "".join(f"3-{i+1} input chunk{i} type:file.chunk\n" for i in range(2, sources+1))
    return f"""1 record Step
1-1 field state type:integer
1-2 field data type:{kind}
2 function begin
2-1 output result<integer,text>
2-2 return ok(0)
3 function transform
3-1 input seen type:integer
3-2 input chunk type:file.chunk
{chunks}3-{sources+2} input last type:boolean
3-{sources+3} output result<Step,text>
{prefix}3-{max(9, sources+4)} return ok(Step(state:seen+1,data:{expr}))
4 function finish
4-1 input count type:integer
4-2 output result<text,text>
4-3 return ok("done")
"""


def make(exe, home, name, *spec):
    path = home/(name+".omni")
    path.write_text(program(*spec), encoding="utf8")
    return built(exe, path)


def check(exe, image, source, out, expected, entries, args=(), *, limit=None, summary=None):
    cli = [exe] if limit is None else [exe, "--run-memory", limit]
    inputs = [image, *entries, "--read-file", source]
    original = source.read_bytes()
    table = entries[:1] in (["--csv"], ["--tsv"])
    tail = ["--out", out] if table else []
    ticket = plan = None
    for action in ("plan", "save", "verify"):
        reply = json.loads(run(*cli, action+"-stream", *inputs, *tail, *args))
        assert reply["action"] == action and source.read_bytes() == original
        if action == "plan":
            ticket, plan = reply["ticket"], reply["plan"]
            assert not out.exists()
            assert plan["imageSha256"] == digest(image)
            assert plan["inputBytes"] == len(original) and plan["inputSha256"] == digest(source)
            assert plan["outputBytes"] == len(expected) and plan["outputSha256"] == sha256(expected).hexdigest()
            if summary is not None:
                if table:
                    assert (plan["rows"], plan["summary"]) == summary
                else:
                    assert json.loads(plan["summary"]) == summary
            tail = ["--out", out, "--expect", ticket]
        else:
            assert (reply["ticket"], reply["plan"]) == (ticket, plan)
            assert out.read_bytes() == expected
    return ticket


def text_program(exe, image, *extra):
    lib = ROOT/"src/stdlib/text16"
    run(exe, "build", lib/"문자.omni", image, "--source", lib/"문자표.omni", "--source", lib/"이음표.omni",
        "--source", lib/"파일읽기.omni", "--source", ROOT/"src/stream/글자편집.omni", *extra)
    return image


def text_intervals(exe, home):
    image = text_program(exe, home/"글자편집.obc")
    extract = ["문자::발췌준비", "문자::발췌중", "문자::편집완료"]
    edit = ["문자::편집준비", "문자::편집중", "문자::편집완료"]
    source = home/"원문.omni"

    # Each middle item is one grapheme. Byte offsets come from the fixture.
    for i, (prefix, middle, suffix) in enumerate([
        ("a"*511, ["한", "e\u0301", "\r\n", "👩🏽‍💻"], "끝"),
        ("나"*170, ["가" + "\u0301"*520], "z"),
        ("한글입력"*256, [], ""),
        ("", [], ""),
    ]):
        span = "".join(middle)
        word = prefix + span + suffix
        source.write_bytes(word.encode())
        counts = dict(bytes=len(word.encode()), scalars=len(word), graphemes=len(prefix)+len(middle)+len(suffix))
        stats = home/f"counts{i}.json"
        run(exe, "--run-memory", 8192, "fold-files", image, "문자::준비", "문자::누적", "문자::완료",
            "--read-file", source, "--write-text", stats)
        assert json.loads(stats.read_bytes()) == counts
        args = ["--arg", len(prefix)+1, "--arg", len(middle)]
        want = dict(source=counts, startByte=len(prefix.encode()), endByte=len((prefix+span).encode()))
        check(exe, image, source, home/f"part{i}", span.encode(), extract, args, limit=16384, summary=want)
        check(exe, image, source, home/f"edit{i}", (prefix+"X"+suffix).encode(), edit,
              [*args, "--arg", '"X"'], limit=16384, summary=want)

    raw = (ROOT/"examples/01-혼용-더하기.omni").read_bytes()
    before, marker, after = raw.partition(b"a:2")
    assert marker and b"a:2" not in after
    source.write_bytes(raw)
    args = ["--arg", len(before.decode())+1, "--arg", 3]
    ticket = check(exe, image, source, home/"인자", marker, extract, args)
    changed = home/"변경.omni"
    check(exe, image, source, changed, before+b"a:7"+after, edit, [*args, "--arg", '"a:7"'])
    for path, value in [(source, "5"), (changed, "10")]:
        program = built(exe, path)
        assert run(exe, "run", program, "주함수") == value

    dest = home/"거절"
    # A different range with the same length still needs a new ticket.
    run(exe, "save-stream", image, *extract, "--read-file", source, "--out", dest,
        "--expect", ticket, "--arg", 1, "--arg", 3, error="E_STREAM_STALE")
    assert not dest.exists()
    for tail, error in [(b"\xf0\x9f", "E_UTF8"), (b"\xed\xa0\x80", "E_UTF8"), (b"\0", "E_TEXT_NUL"),
                        (b" ", "E_STREAM_STALE")]:
        # Let the requested output reach staging before the bad tail.
        data = raw + b" "*512 + tail
        source.write_bytes(data)
        run(exe, "save-stream", image, *extract, "--read-file", source, "--out", dest,
            "--expect", ticket, *args, error=error)
        assert source.read_bytes() == data and not dest.exists()
    run(exe, "plan-stream", image, *extract, "--read-file", source, "--arg", 1, "--arg", len(data)+1, error="E_RANGE")
    print("글자 경계 · 원문 세기·발췌·교체, 편집한 옴니스 재실행과 잘린 꼬리 거절")


def source_lines(exe, home, image):
    entries = ["문자::줄준비", "문자::줄발췌", "문자::줄완료"]
    source = home/"줄 [선택].omni"
    # A bare CR belongs to the line. Split CRLF and a Hangul scalar
    # across two different chunk boundaries.
    before = b"x"*511 + b"\r\n"
    selected = b"\n" + b"y"*509 + "한\r뒤\r\n".encode()
    last = "마지막".encode()
    raw = before + selected + last
    source.write_bytes(raw)
    args = ["--arg", 2, "--arg", 2]
    ticket = check(exe, image, source, home/"두줄", selected, entries, args, limit=16384)
    check(exe, image, source, home/"끝줄", last, entries, ["--arg", 4, "--arg", 1])
    check(exe, image, source, home/"빈줄", b"\n", entries, ["--arg", 2, "--arg", 1])
    target = home/"줄거절"
    for data, error in [(raw+b"\xf0\x9f", "E_UTF8"), (raw+b"\x00", "E_TEXT_NUL"), (raw+b" ", "E_STREAM_STALE"),
                        (before, "E_LINE_RANGE"), (b"", "E_LINE_RANGE")]:
        source.write_bytes(data)
        run(exe, "save-stream", image, *entries, "--read-file", source, "--out", target,
            "--expect", ticket, *args, error=error)
        assert source.read_bytes() == data and not target.exists()
    source.write_bytes(before)
    for first, count in [(0, 1), (1, 0), (1, 2), (2, 1)]:
        run(exe, "plan-stream", image, *entries, "--read-file", source,
            "--arg", first, "--arg", count, error="E_LINE_RANGE")

    def view(path, *params, runner=exe):
        cmd = ["pwsh", "-NoProfile", "-NonInteractive", "-File", ROOT/"원문줄.ps1", path, *params, "-Exe", runner]
        return subprocess.run(cmd, capture_output=True, timeout=90)

    demo = ROOT/"examples/05-오류-위치.omni"
    # The code and line number are fixed independently of both the CLI and the extractor.
    source.write_bytes(before.replace(b"x", b" ") + b"\r" + demo.read_bytes().replace(b"\n", b"\r\n").rstrip())
    for path, n in [(demo, 3), (source, 4)]:
        p = view(path, "-Run")
        assert p.returncode == 2 and not p.stdout, (p.returncode, p.stderr[:500])
        err = p.stderr.decode().splitlines()
        assert err[0].startswith(f"{path.name}:{n} [1-2] E_ZERO_DIVIDE:") and err[-1] == f"  {n} | 1-2 반환 값:(1 / 0)", err
    p = view(source, "-첫줄", "4")
    assert p.returncode == 0 and not p.stderr and p.stdout == "1-2 반환 값:(1 / 0)".encode()
    p = view(source, "-Run", "-Entry", "없는함수")
    assert p.returncode == 2 and b"[-] E_NAME:" in p.stderr and b" | " not in p.stderr
    source.write_bytes(demo.read_bytes().replace(b"1 / 0", b"1 @ 2"))
    p = view(source, "-Run")
    assert p.returncode == 2 and b"[1-2] E_SYNTAX:" in p.stderr
    assert p.stderr.decode().splitlines()[-1] == "  3 | 1-2 반환 값:(1 @ 2)"
    p = view(ROOT/"examples/01-혼용-더하기.omni", "-실행")
    assert p.returncode == 0 and not p.stderr and p.stdout.strip() == b"5"
    print("진단 원문 · 줄 번호와 실행 오류 연결, 나뉜 줄바꿈·자모와 끝줄 보존, 없는 줄과 잘린 입력 거절")

    # Not valid programs. A match crosses byte 512 and a second occurrence
    # on the same line must not cause a duplicate. Overlapping prefixes matter.
    other = home/"다른 원문.omni"
    needle = '가가나."'
    source.write_bytes(b"x"*511 + ('가' + needle*2 + "\r\n가가\n나.\"\n" + needle).encode())
    other.write_bytes(before + needle.encode())
    flags = ["-찾기", needle, "-추가원문", other]
    p = view(source, *flags)
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr)
    # Windows can give Python an 8.3 temp path and PowerShell its long form.
    # Require the same files, order, count and exact line numbers in both.
    expected = [(source, "1"), (source, "4"), (other, "2")]
    for row, (path, number) in zip(p.stdout.decode().splitlines(), expected, strict=True):
        name, line = row.rsplit(":", 1)
        assert Path(name).is_absolute() and Path(name).samefile(path) and line == number, (row, path, number)
    # Search only the named sources. Neither a buildable program nor installed
    # dependencies are required to find text in a work in progress.
    manifest = home/"원문 목록.omapp"
    manifest.write_bytes(f"omnis-inputs/1\r\n원문 {source.name}\r\nsource {other.name}\r\n"
                         "잠금 아직.lock\r\nlibrary 아직.ons\r\n".encode("utf-8-sig"))
    listed = view(manifest, "-찾기", needle)
    assert listed.returncode == 0 and not listed.stderr and listed.stdout == p.stdout, listed
    contents = ["x"*511 + "가" + needle*2, needle, needle]
    rows = [f"{label} | {line}" for label, line in zip(p.stdout.decode().splitlines(), contents, strict=True)]
    for args in [(source, *flags, "-내용"), (manifest, "-Find", needle, "-ShowLine")]:
        matched = view(*args)
        assert not matched.returncode and not matched.stderr and matched.stdout.decode().splitlines() == rows, matched
    conflict = view(manifest, "-Find", needle, "-AdditionalSource", other)
    assert conflict.returncode == 2 and not conflict.stdout and "추가 원문" in conflict.stderr.decode()
    other.write_bytes(other.read_bytes() + b"\xf0\x9f")
    for args in [(source, *flags), (manifest, "-Find", needle), (manifest, "-Find", needle, "-ShowLine")]:
        p = view(*args)
        assert p.returncode == 2 and not p.stdout and b"E_UTF8" in p.stderr
    manifest.write_bytes(f"omnis-inputs/1\nsource {source.name}\n원문 ../다른.omni\n".encode())
    p = view(manifest, "-찾기", needle)
    assert p.returncode == 2 and not p.stdout and b"E_INPUT_PATH" in p.stderr
    print("앱 원문 검색 · 작성 중인 한영 원문과 직접 지정 결과 일치, 경로 이탈·추가 원문·잘린 입력 거절")
    p = view(source, "-Find", "없는 문구")
    assert p.returncode == 0 and not p.stdout and not p.stderr
    print("원문 검색 · 반복 접두어·같은 줄·파일 경계 구별, 뒤 파일 오류 시 부분 출력 없음")

    # CR and LF straddle a read. Preserve spaces, bare CR and the last
    # unterminated line without letting control characters fake more hits.
    source.write_bytes(b" "*510 + b"X\r\n\nX\r\t\x1b" + "\u2028\u202eX\r".encode())
    p = view(source, "-Find", "X", "-ShowLine")
    shown = [row.rsplit(":", 1)[-1] for row in p.stdout.decode().splitlines()]
    assert not p.returncode and not p.stderr and shown == [
        "1 | " + " "*510 + "X", "3 | X\\u000d\t\\u001b\\u2028\\u202eX\\u000d"], p

    search = text_program(exe, home/"검색.obc", "--source", ROOT/"src/stream/문구찾기.omni")
    source.write_bytes("옴니스\n".encode() * 4096)
    expected_lines = "".join(f"{i}\n" for i in range(1, 4097))
    for entry, limit in [("줄검색", "4MiB"), ("묶어검색", "128KiB")]:
        result = run(exe, "--run-memory", limit, "plan-stream", search, "문자::검색준비",
                     "문자::" + entry, "문자::검색완료", "--read-file", source, "--arg", '"옴니스"')
        plan = json.loads(result)["plan"]
        assert plan["inputSha256"] == digest(source) and plan["summary"] == expected_lines
    print("원문 검색 · 4,096줄 전부 일치, 조각별 집계로 128KiB에서 순서와 줄 번호 보존")

    ranges = run(exe, "--run-memory", "512KiB", "plan-stream", search, "문자::범위준비", "문자::범위검색",
                 "문자::범위완료", "--read-file", source, "--arg", '"옴니스"')
    plan = json.loads(ranges)["plan"]
    assert plan["inputSha256"] == digest(source) and plan["outputBytes"] == 0
    assert plan["summary"] == "".join(f"{i+1} {10*i} {10*(i+1)}\n" for i in range(4096))
    print("검색 내용 · 일치 줄만 한 번씩 표시, 제어문자 구분과 4,096개 바이트 구간 대조")

    # No temporary build is possible in this subprocess. A current companion
    # must still work. Exercise only copies when simulating stale installations.
    if not (exe.parent/"lines.obc").is_file():
        return
    with TemporaryDirectory(prefix="준비한 도구 ") as directory:
        tool = Path(directory)
        for name in ("omnis.exe", "lines.obc", "rebuild.json"):
            shutil.copyfile(exe.parent/name, tool/name)
        env = dict(os.environ, RUNNER=str(tool/"omnis.exe"), DEMO=str(demo), VIEW=str(ROOT/"원문줄.ps1"))
        cmd = ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
               "$env:TEMP=$env:TMP=$env:DEMO; & $env:VIEW $env:DEMO -Line 3 -Exe $env:RUNNER; exit $LASTEXITCODE"]
        text = demo.read_bytes().splitlines(keepends=True)[2]

        def no_temp():
            return subprocess.run(cmd, env=env, capture_output=True, timeout=90)

        p = no_temp()
        assert p.returncode == 0 and not p.stderr and p.stdout == text, p
        original = cmd[-1]
        cmd[-1] = original.replace("-Line 3", "-Find '반환' -ShowLine")
        p = no_temp()
        assert not p.returncode and not p.stderr and p.stdout.decode().rstrip().endswith(":3 | 1-2 반환 값:(1 / 0)"), p
        cmd[-1] = original
        record = tool/"rebuild.json"
        for change in ("compiler", "revision"):
            data = json.loads((exe.parent/"rebuild.json").read_bytes())
            if change == "compiler":
                data["compiler"][0] = "0"*64
            else:
                data["lineProgram"]["revision"] += "!"
            record.write_text(json.dumps(data), encoding="utf8")
            p = no_temp()
            assert p.returncode == 2 and not p.stdout, p
        shutil.copyfile(exe.parent/record.name, record)
        (tool/"lines.obc").write_bytes(b"wrong")
        # With normal temp access a damaged program is ignored and left intact.
        p = view(demo, "-Line", "3", runner=tool/"omnis.exe")
        assert not p.returncode and not p.stderr and p.stdout == text, p
        assert (tool/"lines.obc").read_bytes() == b"wrong"
        print("원문 도구 · 임시 파일 없는 발췌, 다른 실행기·원문 판본 거절과 손상 시 재제작 확인")


def check_types(exe, home):
    entries = ["begin", "transform", "finish"]
    data = home/"경계.bin"
    raw = bytes(range(256))*4 + b"\x00\xff\x80"
    data.write_bytes(raw)
    literal = b"\0\x80\xff"
    cases = [
        ("chunk", ("file.chunk", "chunk"), raw),
        ("empty", ("list<unsigned<8>>", "[]"), b""),
        ("literal", ("list<unsigned<8>>", "[0,128,255]"), literal*3),
        ("array", ("array<unsigned<8>,3>", "array<unsigned<8>,3>.of(0,128,255)"), literal*3),
        ("paged", ("list<unsigned<8>>", "many",
                   "3-5 var many type:list<unsigned<8>> value:[]\n3-6 loop mode:times count:1025\n"
                   "3-6-1 set target:many value:list.append(many,unsigned<8>.of(255))\n"), b"\xff"*(1025*3)),
    ]
    for name, spec, expected in cases:
        image = make(exe, home, name, *spec)
        for action in ("plan", "save", "verify"):
            info = driver(exe, image, action+"-stream", entries)
            assert info["streamOutput"] == spec[0]
            assert providers(info) == [[], ["state", "chunk", "last"], ["state"]]
        check(exe, image, data, home/(name+".bin"), expected, entries)

    for i, kind in enumerate(["list<integer>", "list<signed<8>>", "list<unsigned<16>>", "list<bits<8>>",
                              "array<unsigned<16>,2>"]):
        expr = "array<unsigned<16>,2>.of(0,1)" if kind.startswith("array") else "[]"
        image = make(exe, home, "invalid"+str(i), kind, expr)
        for action in ("plan", "save", "verify"):
            driver(exe, image, action+"-stream", entries, error=("signature", "E_STREAM_TYPE"))
        run(exe, "plan-stream", image, *entries, "--read-file", home/"missing", error="E_STREAM_TYPE")
    print("바이트 출력 · 원본 조각, 빈 목록, 0·128·255 목록과 배열, 1,025칸 목록, 잘못된 출력 자료형 5종 거절")


def swap(data, width):
    frame = width*2
    assert not len(data) % frame
    return b"".join(data[k+width:k+frame] + data[k:k+width] for k in range(0, len(data), frame))


def audio(exe, home, large):
    image = built(exe, home/"좌우교환.omni")
    data = home/"좌우.pcm"
    # Each chunk is different. An identical 512-byte test pattern would
    # not detect a replayed or reordered block.
    raw = bytes((i + 17*(i//251)) % 256 for i in range(1536))
    assert len(set(raw)) == 256 and len({raw[i:i+512] for i in range(0, len(raw), 512)}) == 3
    for width in (1, 2, 3, 4):
        args = ["--arg", str(width)]
        data.write_bytes(raw)
        out = home/f"swap-{width}.pcm"
        wanted = swap(raw, width)
        assert raw != wanted
        check(exe, image, data, out, wanted, ENTRIES, args)
        check(exe, image, out, home/f"restore-{width}.pcm", raw, ENTRIES, args)
    data.write_bytes(b"")
    check(exe, image, data, home/"empty.pcm", b"", ENTRIES, ["--arg", 3])
    for width in (0, 5):
        run(exe, "plan-stream", image, *ENTRIES, "--read-file", data, "--arg", width, error="E_SAMPLE_WIDTH")

    # Nothing staged may be published until finish and the ticket both agree.
    args = ["--arg", "3"]
    assert driver(exe, image, "plan-stream", ENTRIES, *args)["streamOutput"] == "list<unsigned<8>>"
    data.write_bytes(raw)
    copy = home/"reviewed.pcm"
    ticket = check(exe, image, data, copy, swap(raw, 3), ENTRIES, args)
    dest = home/"rejected.pcm"
    start = [image, *ENTRIES, "--read-file", data, "--out"]

    def reject(path, error, expect=ticket):
        snapshot = {p.name: digest(p) for p in home.iterdir()}
        run(exe, "save-stream", *start, path, "--expect", expect, *args, error=error)
        assert {p.name: digest(p) for p in home.iterdir()} == snapshot

    reject(data, "E_STREAM_EXISTS")
    reject(copy, "<사본 준비>:1 [-] E_STREAM_EXISTS")
    reject(dest, "<파일 저장>:1 [-] E_STREAM_STALE", "0"*64)
    data.write_bytes(raw[::-1])
    reject(dest, "E_STREAM_STALE")
    for extra in range(1, 6):
        data.write_bytes(raw+b"\0"*extra)
        reject(dest, "E_PARTIAL_FRAME")
    data.write_bytes(raw)
    altered = bytearray(copy.read_bytes())
    altered[512] ^= 1
    copy.write_bytes(altered)
    run(exe, "verify-stream", *start, copy, "--expect", ticket, *args, error="E_STREAM_MISMATCH")
    if large:
        raw = bytes((i + 17*(i//251) + 11*(i//65537)) % 256 for i in range(3*1024*1024))
        data.write_bytes(raw)
        check(exe, image, data, home/"large.pcm", swap(raw, 3), ENTRIES, args)
        print("24비트 두 채널 · 3MiB 입력 6,144조각 전체 대조")
    print("좌우 교환 · 1~4바이트 표본, 512바이트 경계와 빈 입력, 불완전한 5개 꼬리, 오래된 확인표·덮어쓰기·한 바이트 변경 거절")


def heightmaps(exe, home):
    # Reuse the actual reader, including its package lock and validation
    # of partial samples. Independently convert expected file bytes here.
    entries = ["내보내기준비", "높이내보내기", "내보내기완료"]
    image = home/"height.obc"
    run(exe, "build", ROOT/"examples/media/높이내보내기.omni", image, "--source", APPS/"지형.omni",
        "--lock", LOCK, "--library", LIB)
    source = home/"height.pgm"
    good = bad = 0
    for raw, expected in maps():
        source.write_bytes(raw)
        if not isinstance(expected, dict):
            code, _, phase = expected
            problem = subprocess.run([exe, "plan-stream", image, *entries, "--read-file", source],
                                     timeout=30, capture_output=True)
            assert problem.returncode and not problem.stdout
            message = problem.stderr.decode("utf8")
            assert "E_STREAM_RESULT" in message and code in message and phase in message, message
            bad += 1
            continue
        count = expected["가로"]*expected["세로"]
        width = 2 if expected["상한"] > 255 else 1
        values = raw[-count*width:]
        wanted = b"".join(int.from_bytes(values[k:k+width], "big").to_bytes(2, "little")
                          for k in range(0, len(values), width))
        check(exe, image, source, home/f"height-{good}.raw", wanted, entries)
        good += 1
    # A full 512-byte chunk of eight-bit samples emits two output blocks.
    values = bytes(range(256))*3
    source.write_bytes(b"P5\n384 2\n255\n" + values)
    check(exe, image, source, home/"wide.raw", b"".join(bytes((x, 0)) for x in values), entries)
    print(f"높이 저장 · 기존 자료 {good}건과 8비트 확장 1건 대조, 잘못된 자료 {bad}건의 실패 단계와 코드 확인")


def table_output(exe, home):
    src, table = home/"table.omni", home/"input.tsv"
    src.write_text("""1 record Step
1-1 field state type:list<text>
1-2 field data type:list<unsigned<8>>
2 function begin
2-1 input header type:list<text>
2-2 input prefix type:list<unsigned<8>>
2-3 output result<Step,text>
2-4 return ok(Step(state:header,data:prefix))
3 function transform
3-1 input previous type:list<text>
3-2 input cells type:list<text>
3-3 output result<Step,text>
3-4 return ok(Step(state:cells,data:[128]))
4 function finish
4-1 input row type:list<text>
4-2 output result<text,text>
4-3 return ok(글자.합치기(row))
5 record Footer
5-1 field summary type:text
5-2 field data type:list<unsigned<8>>
6 function footer
6-1 input row type:list<text>
6-2 output result<Footer,text>
6-3 return ok(Footer(summary:글자.합치기(row),data:[0,254]))
7 function broken
7-1 input row type:list<text>
7-2 output result<Footer,text>
7-3 return err("E_FINAL")
8 function badSummary
8-1 input row type:list<text>
8-2 output result<Step,text>
8-3 return err("E_BAD")
9 record Wrong
9-1 field summary type:text
9-2 field data type:list<integer>
10 function badOutput
10-1 input row type:list<text>
10-2 output result<Wrong,text>
10-3 return err("E_BAD")
""", encoding="utf8")
    image = built(exe, src)
    entries, args = ["--tsv", "begin", "transform", "finish"], ["--arg", "[255,0]"]
    info = driver(exe, image, "plan-stream", entries, *args)
    assert providers(info) == [["header", "argument"], ["state", "row"], ["state"]]
    driver(exe, image, "plan-stream", entries, error=("signature", "E_STREAM_TYPE"))
    for count in (0, 1000):
        table.write_bytes(('\ufeff1\t2\r\n' + '"1\n"\t"2"\n'*count).encode())
        check(exe, image, table, home/f"out{count}.bin", b"\xff\x00"+b"\x80"*count,
              entries, args, limit="64KiB", summary=(count, "1\n2" if count else "12"))
        final = [*entries[:3], "footer"]
        driver(exe, image, "save-stream", final, *args)
        check(exe, image, table, home/f"end{count}.bin", b"\xff\x00"+b"\x80"*count+b"\x00\xfe",
              final, args, limit="64KiB", summary=(count, "1\n2" if count else "12"))
        inputs = [image, *final, "--read-file", table]
        review = json.loads(run(exe, "plan-stream", *inputs, "--review-stream", "--usage", *args))
        assert "ticket" not in review and "outputPathSha256" not in review["plan"]
        assert review["phase"] == "finish" and review["status"] == "ok"
        assert review["plan"]["outputSha256"] == digest(home/f"end{count}.bin")
        assert review["plan"]["inputSha256"] == digest(table) and review["usage"]["finishTicks"] >= 0
    out = home/"refused.bin"
    for fn in ("badSummary", "badOutput"):
        bad = [*entries[:3], fn]
        driver(exe, image, "plan-stream", bad, *args, error=("signature", "E_STREAM_TYPE"))
        run(exe, "plan-stream", image, *bad, "--read-file", home/"missing.tsv", "--out", out,
            *args, error="E_STREAM_TYPE")
    before = set(home.iterdir())
    run(exe, "save-stream", image, *entries[:3], "broken", "--read-file", table, "--out", out,
        "--expect", "0"*64, *args, error="E_STREAM_RESULT: 표 처리 완료. E_FINAL")
    failed = json.loads(run(exe, "plan-stream", image, *entries[:3], "broken", "--read-file", table,
                            "--review-stream", *args))
    assert failed["phase"] == "finish" and failed["status"] == "err" and failed["plan"]["summary"] == "E_FINAL"
    assert failed["plan"]["failure"] == dict(file=src.name, path="7-3", line=28)
    for action in ("save-stream", "verify-stream"):
        run(exe, action, *inputs, "--review-stream", *args, error="E_ARGUMENT")
    table.write_bytes(b'1\t2\n"unfinished')
    run(exe, "plan-stream", *inputs, "--review-stream", *args, error="E_ROWS_QUOTE")
    assert set(home.iterdir()) == before


def quoted_rows(exe, home):
    image = home/"표쓰기.obc"
    run(exe, "build", ROOT/"src/stdlib/rows/표쓰기.omni", image)
    output = home/"행.csv"
    for sep, names in [(",", ("쉼표행", "csv_row")), ("\t", ("탭행", "tsv_row"))]:
        for name in names:
            args = ["plan-stream", image, "--result", "표쓰기::"+name, "--out", output, "--arg"]
            run(exe, *args, "[]", error="E_ROWS_COLUMNS")
            for fields in [[""], ["\ufeff앞", "", '1,2\t3', '"', 'a\rb\nc\r\nd', "한", ""]]:
                plan = json.loads(run(exe, *args, json.dumps(fields, ensure_ascii=False)))["plan"]
                expected = io.StringIO(newline="")
                csv.writer(expected, delimiter=sep, quoting=csv.QUOTE_ALL).writerow(fields)
                assert plan["preview"] == expected.getvalue() and not output.exists()
    # A single field can be embedded in a fixed row. It has no record terminator.
    for name in ("인용칸", "quoted_field"):
        for field in ("", '  "차",\t컵\r\n잔🙂  '):
            expected = io.StringIO(newline="")
            csv.writer(expected, quoting=csv.QUOTE_ALL).writerow([field])
            answer = run(exe, "plan-stream", image, "--result", "표쓰기::"+name, "--out", output,
                         "--arg", json.dumps(field, ensure_ascii=False))
            assert json.loads(answer)["plan"]["preview"] == expected.getvalue().removesuffix("\r\n")
            assert not output.exists()
    print("표쓰기 · 한영 CSV·TSV와 개별 칸, 빈 칸과 열 없음, 따옴표·탭·줄바꿈 보존")


def quote_report(exe, home):
    image, source = home/"견적표.obc", home/"상품.csv"
    run(exe, "build", "--inputs", ROOT/"견적표.omapp", image)
    header = ["상품", "수량", "단가", "메모"]
    callbacks = ["견적시작", "견적처리", "견적완료"]
    precise = ["분수견적시작", "분수견적처리", "분수견적완료"]
    # Keep the old 512-byte boundaries and exercise entire long fields too.
    small = [['케이블, 2m', '02', '3500', '오전 "우선"\r\n배송'], ['한글', '1', '0', ''],
             ['"거치대"', '3', '12345678901234567890', '\t🔧\r\n받침'],
             ['가', '1', '12', 'a'*511+'한🙂'], ['나', '2', '9', 'b'*510+'🔧'],
             ['다', '1', '8', 'c'*511+'"'+'끝']]
    def publish(rows, cap="64KiB", sep=",", *, fractions=False):
        functions, price = (precise, Fraction) if fractions else (callbacks, int)
        out = home/f"{functions[0]}-{len(rows)}.csv"
        entries = ["--csv" if sep == "," else "--tsv", *functions]
        raw = io.StringIO(newline="")
        csv.writer(raw, delimiter=sep).writerows([header, *rows])
        source.write_bytes(raw.getvalue().removesuffix("\r\n").encode())
        amounts = [int(row[1])*price(row[2]) for row in rows]
        result = [header+["금액"], *(r+[str(n)] for r, n in zip(rows, amounts))]
        expected = io.StringIO(newline="")
        csv.writer(expected, quoting=csv.QUOTE_ALL).writerows(result)
        check(exe, image, source, out, expected.getvalue().encode(), entries,
              limit=cap, summary=(len(rows), str(sum(amounts))))
        with out.open(encoding="utf8", newline="") as file:
            assert list(csv.reader(file, strict=True)) == result

    publish([])
    publish(small, sep="\t")
    publish([small[0]]*4096)
    publish([["긴 글", "1", "7", "z"*32767+'"']], "256KiB")
    publish([["긴 글", "1", "7", "z"*65536], ["인용", "2", "8", '"'*65536]], "1MiB")
    publish([], fractions=True)
    publish([['이름, "원문"', "03", "1/3", "두\r\n줄"], ["소수", "3", "0.750", ""],
             ["지수", "2", "1e-25", "탭\t뒤"], ["영", "1", "-0.0", ""],
             ["큰 수", "7", "12345678901234567890123456789/7", ""]], sep="\t", fractions=True)
    publish([["반복", "2", "1/3", ""]]*4096, fractions=True)
    # The product of the two denominators would exceed the numeric budget.
    publish([["갑", "1", "1e-2048", ""], ["을", "1", "1e-2049", ""]], "1MiB", fractions=True)
    long_price = "0." + str((10**2276 + 991797) * 2**4090).zfill(4095)
    publish([["재입력", "1", long_price, ""]], "1MiB", fractions=True)
    units = 10**3000
    publish([["큰 수량", str(units), f"{units+1}/{units}", ""],
             ["추가", "1", "1/3", ""], ["마감", "2", "1/3", ""]], "2MiB", fractions=True)

    decimal = ["분수견적시작", "십진견적처리", "십진견적완료"]
    rows = [["차", "3", "0.750", "두\n줄"], ["물", "1", "1/3", ""], ["잔", "1", "2/3", ""]]
    fields = io.StringIO(newline="")
    csv.writer(fields, delimiter="\t").writerows([header, *rows])
    source.write_bytes(fields.getvalue().encode())
    result = [header+["금액"]]+[row+[price] for row, price in zip(rows, ["2.25","1/3","2/3"])]
    expected = io.StringIO(newline="")
    csv.writer(expected, quoting=csv.QUOTE_ALL).writerows(result)
    check(exe, image, source, home/"소수.csv", expected.getvalue().encode(),
          ["--tsv", *decimal], limit="64KiB", summary=(3, "3.25"))

    out = home/"미완성.csv"
    prefix = '상품,수량,단가,메모\r\n"A\nB",3,40,\r\n'
    source.write_bytes((prefix+"부품,1,1,").encode())
    args = [image, "--csv", *callbacks, "--read-file", source, "--out", out]
    exact = [image, "--csv", *precise, "--read-file", source, "--out", out]
    plain = json.loads(run(exe, "plan-stream", *args))
    plan = json.loads(run(exe, "plan-stream", *exact))
    ticket = plain["ticket"]
    assert plan["plan"]["outputSha256"] == plain["plan"]["outputSha256"]
    before = set(home.iterdir())
    run(exe, "save-stream", *exact, "--expect", ticket, error="E_STREAM_STALE")
    # Same integer outputs, different selected operation.
    run(exe, "save-stream", image, "--csv", *decimal, "--read-file", source, "--out", out,
        "--expect", plan["ticket"], error="E_STREAM_STALE")
    assert set(home.iterdir()) == before
    for last, error in [(",1,1,", "E_ITEM"), ("부품,0,1,", "E_QUANTITY"), ("부품,1,-1,", "E_PRICE"),
                        ("부품,1,,", "E_NUM_EMPTY"), ("부품,1,x,", "E_NUM_SYNTAX"),
                        ("부품,1,1/3,", "E_NUM_SYNTAX"), ("부품,1,0.75,", "E_NUM_SYNTAX")]:
        bad = (prefix+last).encode()
        source.write_bytes(bad)
        run(exe, "save-stream", *args, "--expect", ticket, error="E_STREAM_RESULT: 표의 3번째 기록. "+error)
        assert source.read_bytes() == bad and set(home.iterdir()) == before
    print("견적표 · 상품·메모와 정수 금액 대조, 4,096건 저장, 32·64KiB 칸과 뒤늦은 오류 확인")
    for last, error in [("부품,1,1/0,", "E_ZERO_DIVIDE · 단가"), ("부품,1,-1/3,", "E_PRICE · 단가"),
                        ("부품,1,,", "E_NUM_EMPTY · 단가"), ("부품,1,1.2/3,", "E_NUM_SYNTAX · 단가"),
                        ("부품,1,1e-4096,", "E_NUM_LIMIT · 단가"), ("부품,0,1/3,", "E_QUANTITY"),
                        ("부품,1/3,1/3,", "E_NUM_SYNTAX")]:
        bad = (prefix+last).encode()
        source.write_bytes(bad)
        run(exe, "save-stream", *exact, "--expect", plan["ticket"],
            error="E_STREAM_RESULT: 표의 3번째 기록. "+error)
        assert source.read_bytes() == bad and set(home.iterdir()) == before
    # Keep the same calculation site while moving the offending input.
    # A newline inside a quoted field must not advance the record number.
    for record, extra in ((3, ""), (4098, '상품,1,1/3,"가\r\n나"\r\n'*4095)):
        too_large = (prefix+extra+"부품,10,1e4095,").encode()
        source.write_bytes(too_large)
        failure = subprocess.run([exe, "save-stream", *exact, "--expect", plan["ticket"]],
                                 capture_output=True, timeout=120)
        message = failure.stderr.decode()
        assert failure.returncode == 3 and not failure.stdout, message
        assert "[10-5-2-1] E_RESOURCE" in message and message.strip().endswith(f"[표의 {record}번째 기록]"), message
        assert source.read_bytes() == too_large and set(home.iterdir()) == before
    # Retrieve the actual record from the last failed quote by its reported number.
    lookup = home/"표기록.obc"
    run(exe, "build", ROOT/"src/tools/표기록.omni", lookup)
    pick = [exe, "--run-memory", "64KiB", "fold-rows", lookup, "시작", "갱신", "완료",
            "--read-file", source, "--arg"]
    for number, cells in [(1, header), (2, ["A\nB", "3", "40", ""]), (4098, ["부품", "10", "1e4095", ""])]:
        found = json.loads(run(*pick, number))["root"]["payload"]
        assert found["tag"] == "some" and [v["value"] for v in found["payload"]["list"]] == cells
    assert json.loads(run(*pick, 4099))["root"]["payload"]["tag"] == "none"
    assert json.loads(run(*pick, 0))["root"]["payload"]["value"] == "E_RECORD_NUMBER"
    assert source.read_bytes() == too_large
    print("분수 견적 · 소수·분수·지수와 원래 칸 보존, 4,096건 합계, 잘못된 단가와 다른 확인표 거절")
    return image


def named_quote(exe, home, fixed_image):
    image, source = home/"열견적표.obc", home/"열주문.csv"
    run(exe, "build", "--inputs", ROOT/"열견적표.omapp", image)
    # A repeated requested column cannot conceal a missing one.
    assert run(exe, "run", image, "모으기::열배치", "--arg", '["B","A"]',
               "--arg", '["A","A"]') == '실패("E_SCHEMA")'
    run(exe, "run", image, "모으기::열맞추기", "--arg", '["B","A"]', "--arg", "[2,1]", error="E_TYPE")
    # A caller can also construct the public record directly. Never lose a column silently.
    assert run(exe, "run", image, "모으기::열맞추기", "--arg", '["B","A"]',
               "--arg", "모으기::열순서(위치들:[1,1],목적지들:[1,2])") == '실패("E_COLUMN")'
    header = ["상품", "수량", "단가", "메모"]
    rows = [['장갑, "소"', "03", "1.25", "첫 줄\r\n둘째\t줄"], ["나사", "2", "1/3", ""],
            ["추가", "1", "1/3", ""]]
    steps = ["열견적처리", "열견적완료"]
    # Compute from the original fields. Permute only the physical input
    # and expected output, without using a lookup from the app.
    for i, order in enumerate(permutations(range(4))):
        decimal = i % 2
        tab = (i // 2) % 2
        table = [[row[k] for k in order] for row in [header, *rows]]
        raw, expected = io.StringIO(newline=""), io.StringIO(newline="")
        csv.writer(raw, delimiter="\t" if tab else ",").writerows(table)
        source.write_bytes(raw.getvalue().removesuffix("\r\n").encode())
        amounts = ["금액", "3.75" if decimal else "15/4", "2/3", "1/3"]
        csv.writer(expected, quoting=csv.QUOTE_ALL).writerows(r+[a] for r, a in zip(table, amounts))
        entries = ["--tsv" if tab else "--csv", "십진열견적시작" if decimal else "열견적시작", *steps]
        check(exe, image, source, home/f"열{i}.csv", expected.getvalue().encode(), entries,
              limit="64KiB", summary=(3, "4.75" if decimal else "19/4"))

    out = home/"거절.csv"
    fields = "단가,메모,수량,상품\r\n"
    first = '1,"두\r\n줄",3,장갑\r\n'
    source.write_bytes((fields+first).encode())
    tail = ["--read-file", source, "--out", out]
    args = [image, "--csv", "열견적시작", *steps, *tail]
    ticket = json.loads(run(exe, "plan-stream", *args))["ticket"]
    before = set(home.iterdir())
    run(exe, "plan-stream", fixed_image, "--csv", "분수견적시작", "분수견적처리", "분수견적완료",
        *tail, error="E_SCHEMA")
    # A different start function cannot reuse the ticket even for integer amounts.
    run(exe, "save-stream", image, "--csv", "십진열견적시작", *steps, *tail, "--expect", ticket,
        error="E_STREAM_STALE")
    assert source.read_bytes() == (fields+first).encode() and set(home.iterdir()) == before
    for bad, error in [("단가,수량,상품", "E_SCHEMA"), ("단가,메모,수량,수량", "E_SCHEMA"),
                       ("단가,메무,수량,상품", "E_SCHEMA"),
                       ("단가,,수량,상품", "E_SCHEMA"), ("단가,메모,수량,상품,금액", "E_SCHEMA"),
                       (fields+first+"1/0,,3,신발", "표의 3번째 기록. E_ZERO_DIVIDE · 단가"),
                       (fields+first+"1,,0,신발", "표의 3번째 기록. E_QUANTITY"),
                       (fields+first+"1,,3,", "표의 3번째 기록. E_ITEM"),
                       (fields+first+"1,,3", "E_ROWS_WIDTH")]:
        source.write_bytes(bad.encode())
        run(exe, "save-stream", *args, "--expect", ticket, error=error)
        assert source.read_bytes() == bad.encode() and set(home.iterdir()) == before
    # A projection has a full source width, even when it returns just one cell.
    part = "모으기::열순서(위치들:[2],목적지들:[0,1])"
    for entry, row, binding, result in [
        ("열고르기", '["a","b"]', part, '성공(["b"])'),
        ("열맞추기", '["a","b"]', part, '실패("E_ROWS_WIDTH")'),
        ("열고르기", '["a"]', part, '실패("E_ROWS_WIDTH")'),
        ("열고르기", '["a","b"]', part.replace("[0,1]", "[1,0]"), '실패("E_COLUMN")'),
        ("열고르기", '["a","b"]', part.replace("[2]", "[2,2]"), '실패("E_COLUMN")'),
    ]:
        assert run(exe, "run", image, "모으기::" + entry, "--arg", row, "--arg", binding) == result

    # Calculation reads four named cells. Publication retains the entire original row.
    labels = ["주문ID", "단가", "고객", "메모", "수량", "상품"]
    sale = ["0001", "1.25", '한, "별"', "줄\n바꿈", "03", "컵"]
    for i, (start, amount) in enumerate([("확장견적시작", "15/4"), ("십진확장견적시작", "3.75")]):
        raw, expected = io.StringIO(newline=""), io.StringIO(newline="")
        csv.writer(raw, delimiter="\t").writerows([labels, sale])
        csv.writer(expected, quoting=csv.QUOTE_ALL).writerows([labels + ["금액"], sale + [amount]])
        source.write_bytes(raw.getvalue().encode())
        run(exe, "plan-stream", image, "--tsv", "열견적시작", *steps, *tail, error="E_SCHEMA")
        check(exe, image, source, home/f"확장{i}.csv", expected.getvalue().encode(),
              ["--tsv", start, *steps], limit="1MiB", summary=(1, amount))
    before = set(home.iterdir())
    for bad in [labels + ["금액"], labels + [""], labels + ["주문ID"], labels[:-1]]:
        source.write_bytes(",".join(bad).encode())
        run(exe, "plan-stream", image, "--csv", "확장견적시작", *steps, *tail, error="E_SCHEMA")
        assert set(home.iterdir()) == before and source.read_bytes() == ",".join(bad).encode()
    print("열 견적 · 네 열의 24가지 순서, 원래 칸과 합계 보존, 열·값 오류와 다른 확인표 거절")


def ordered_table(exe, home):
    image, customer = home/"열정리.obc", home/"기존고객.obc"
    run(exe, "build", "--inputs", ROOT/"열정리.omapp", image)
    run(exe, "build", "--inputs", ROOT/"고객표.omapp", customer)
    source, dest = home/"다른순서.tsv", home/"정리.csv"
    original = "금액\t고객\t결제\r\n\t1\t대기\r\n0\t2\t승인\r\n13\t3\t승인\r\n9\t3\t취소\r\n-8\t3\t승인\r\n"
    source.write_bytes(original.encode())
    entries = ["--tsv", "정리시작", "행정리", "정리완료"]
    order = ["--arg", '["고객","결제","금액"]']
    request = [image, *entries, "--read-file", source, "--out", dest]
    ticket = json.loads(run(exe, "plan-stream", *request, *order))["ticket"]
    run(exe, "save-stream", *request, "--expect", ticket, "--arg", '["결제","고객","금액"]',
        error="E_STREAM_STALE")
    assert not dest.exists() and source.read_bytes() == original.encode()
    expected = ('"고객","결제","금액"\r\n"1","대기",""\r\n"2","승인","0"\r\n'
                '"3","승인","13"\r\n"3","취소","9"\r\n"3","승인","-8"\r\n')
    check(exe, image, source, dest, expected.encode(), entries, order, limit="64KiB", summary=(5, "5"))
    report = "고객,합계,결제모름수,주문수,결제수,금액수\r\n1,,1,1,0,0\r\n2,0,0,1,1,1\r\n3,5,0,3,2,2\r\n"
    check(exe, customer, dest, home/"정리집계.csv", report.encode(), ["--csv", "고객시작", "고객처리", "고객완료"],
          limit="64KiB", summary=(5, "3"))
    # Rotate a wide table. Reversal alone cannot distinguish a permutation from its inverse.
    columns = [f"c{i}" for i in range(512)]
    values = [f"{i:04d}" for i in range(len(columns))]
    source.write_bytes(("\t".join(columns) + "\n" + "\t".join(values) + "\n").encode())
    target = home / "wide.csv"
    indexed = ["--tsv", "색인정리시작", "행정리", "정리완료"]
    result = io.StringIO(newline="")
    order = columns[1:] + columns[:1]
    csv.writer(result, quoting=csv.QUOTE_ALL).writerows((order, values[1:] + values[:1]))
    check(exe, image, source, target, result.getvalue().encode(), indexed,
          ["--arg", json.dumps(order)], limit="1MiB", summary=(1, "1"))
    for invalid in ("", "unknown", columns[0]):
        bad = columns[:-1] + [invalid]
        run(exe, "plan-stream", image, *indexed, "--read-file", source, "--out", home/"bad-order.csv",
            "--arg", json.dumps(bad), error="E_SCHEMA")

    # Selection is explicit. Neither full reorder entry may silently discard columns.
    selected = ["--tsv", "선택시작", "선택처리", "선택완료"]
    check(exe, image, source, home/"끝과처음.csv", b'"c511","c0"\r\n"0511","0000"\r\n',
          selected, ["--arg", '["c511","c0"]'], limit="1MiB", summary=(1, "1"))
    order = ["--arg", '["고객","금액"]']
    original = ('금액\t메모\t상태\t고객\r\n001.20\t비공개\t승인\t"한, ""별"""\r\n'
                '\t"숨김\r\n정보"\t취소\t보류\r\n0\t비공개\t승인\t세모')
    source.write_bytes(original.encode())
    dest = home/"일부.csv"
    for full in (entries, indexed):
        run(exe, "plan-stream", image, *full, "--read-file", source, "--out", dest, *order, error="E_SCHEMA")
    header = '"고객","금액"\r\n'
    first = '"한, ""별""","001.20"\r\n'
    last = '"세모","0"\r\n'
    check(exe, image, source, dest, (header + first + '"보류",""\r\n' + last).encode(),
          selected, order, limit="1MiB", summary=(3, "3"))

    # Neither filter column is exported. A second condition must narrow the same rows.
    source = home/"원본선택.csv"
    original = ('금액,메모,상태,고객\r\n001.20,내부,승인,"한, ""별"""\r\n'
                ',내부,취소,보류\r\n0,외부,승인,세모')
    source.write_bytes(original.encode())
    filtered = ["--csv", "조건선택시작", *selected[2:]]
    approved = '검색::일치(열:"상태",내용:"승인")'
    for i, (conditions, body, count) in enumerate([
        (approved, first + last, "2"),
        (approved + ',검색::일치(열:"메모",내용:"내부")', first, "1"),
        ('검색::일치(열:"상태",내용:"대기")', "", "0"),
    ]):
        check(exe, image, source, home/f"선택{i}.csv", (header + body).encode(), filtered,
              [*order, "--arg", f"[{conditions}]"], limit="1MiB", summary=(3, count))

    # Different predicates yielding identical bytes must still have different tickets.
    dest = home/"거절선택.csv"
    request = [image, *filtered, "--read-file", source, "--out", dest]
    args = [*order, "--arg", f'[{approved},검색::일치(열:"메모",내용:"외부")]']
    before = set(home.iterdir())
    equivalent = [*order, "--arg", f'[{approved},검색::일치(열:"고객",내용:"세모")]']
    preview = json.loads(run(exe, "plan-stream", *request, *args))
    other = json.loads(run(exe, "plan-stream", *request, *equivalent))
    ticket = preview["ticket"]
    expected = sha256((header + last).encode()).hexdigest()
    assert preview["plan"]["outputSha256"] == other["plan"]["outputSha256"] == expected
    assert ticket != other["ticket"]
    for alternative in (["--arg", '["금액","고객"]', *args[2:]], equivalent):
        run(exe, "save-stream", *request, "--expect", ticket, *alternative, error="E_STREAM_STALE")
    for bad in ("[]", '[""]', '["고객","고객"]', '["고객","누락"]'):
        run(exe, "save-stream", *request, "--expect", ticket, "--arg", bad, *args[2:], error="E_SCHEMA")
    for bad, error in (("[]", "E_QUERY_EMPTY"), (f"[{approved},{approved}]", "E_QUERY_REPEAT"),
                       ('[검색::일치(열:"누락",내용:"승인")]', "E_QUERY_COLUMN")):
        run(exe, "save-stream", *request, "--expect", ticket, *order, "--arg", bad, error=error)
    assert source.read_bytes() == original.encode() and set(home.iterdir()) == before
    for bad, error in ((original.replace("메모", ""), "E_SCHEMA"),
                       (original.replace("메모", "상태"), "E_SCHEMA"),
                       (original + "\r\n9,비공개,취소", "E_ROWS_WIDTH")):
        source.write_bytes(bad.encode())
        run(exe, "save-stream", *request, "--expect", ticket, *args, error=error)
        assert source.read_bytes() == bad.encode() and set(home.iterdir()) == before
    print("열 정리 · 기존 고객표 연동, 지정 열 선택과 비공개 열 조건, 미선택 값 제외와 확인표 교체 거절")


def replay_rows(exe, home):
    image, source = home/"입력복원.obc", home/"도착순.txt"
    run(exe, "build", "--inputs", ROOT/"입력복원.omapp", image)
    steps = ["복원시작", "복원처리", "복원완료"]
    header = ["입력", "시각", "메모"]
    key = ["--arg", '"시각"', "--arg"]

    def publish(name, rows, capacity, sep=","):
        raw, expected = io.StringIO(newline=""), io.StringIO(newline="")
        csv.writer(raw, delimiter=sep).writerows([header, *rows])
        source.write_bytes(raw.getvalue().removesuffix("\r\n").encode())
        # Independent stable sort of the complete input, preserving the original cells.
        ordered = sorted(rows, key=lambda row: Fraction(row[1]))
        csv.writer(expected, quoting=csv.QUOTE_ALL).writerows([header, *ordered])
        check(exe, image, source, home/name, expected.getvalue().encode(),
              ["--csv" if sep == "," else "--tsv", *steps], [*key, capacity],
              limit="256KiB", summary=(len(rows), str(len(rows))))

    publish("머리만.csv", [], 2)
    big = 10**40
    publish("정확한시각.csv", [("갑", "1/2", '왼쪽, "앞"\r\n뒤'), ("을", "0.5", ""),
                             ("병", "-1/4", "탭\t값🙂"), ("정", str(big+1), "001"),
                             ("무", "5e-1", "끝"), ("기", str(big), "")], 2, "\t")
    publish("연속복원.csv", [(str(i), str(i ^ 1), "") for i in range(4096)], 1)

    # Cross a complete tree level. Values tie across block boundaries.
    for size in (63, 64, 65):
        order = [base + offset for base in range(0, 4 * size, size) for offset in reversed(range(size))]
        publish(f"여러층{size}.csv", [(str(i), str(i // 3), "같음") for i in order], size-1)

    # The third arrival may precede the first two with two slots, but not one.
    dest = home/"복원거절.csv"
    request = [image, "--csv", *steps, "--read-file", source, "--out", dest]
    reversed_three = "입력,시각\n갑,3\n을,2\n병,1"
    source.write_bytes(reversed_three.encode())
    ticket = json.loads(run(exe, "plan-stream", *request, *key, 2))["ticket"]
    before = set(home.iterdir())
    for data, capacity, error in [(reversed_three, 1, "E_LATE"), (reversed_three, 0, "E_CAPACITY"),
                                  ("입력,시간\n갑,1", 1, "E_SCHEMA"), ("시각,시각\n1,2", 1, "E_SCHEMA"),
                                  ("입력,시각\n갑,1/0", 1, "E_ZERO_DIVIDE"),
                                  ("입력,시각\n갑,x", 1, "E_NUM_SYNTAX"),
                                  ("입력,시각\n갑", 1, "E_ROWS_WIDTH"),
                                  ("입력,시각\n갑,1\n을,2\n병,", 1, "E_TIME")]:
        source.write_bytes(data.encode())
        run(exe, "save-stream", *request, "--expect", ticket, *key, capacity, error=error)
        assert source.read_bytes() == data.encode() and not dest.exists() and set(home.iterdir()) == before
    print("입력 복원 · 정확한 시각·동률 순서, 4,096행 재사용, 늦은 입력·잘못된 표 거절과 원본 보존")


def computed_output(exe, home):
    source = home/"생성.omni"
    source.write_text("""1 function report
1-1 input n type:integer
1-2 output text
1-3 return "same"
2 function other
2-1 input n type:integer
2-2 output result<text,text>
2-3 return ok(report(n))
3 function empty
3-1 output text
3-2 return ""
4 function broken
4-1 output result<text,text>
4-2 return err("E_REPORT")
5 function binary
5-1 output result<array<unsigned<8>,3>,text>
5-2 return ok(array<unsigned<8>,3>.of(0,128,255))
6 function wrong
6-1 output list<integer>
6-2 return [0,1]
7 function divide
7-1 output text
7-2 const q value:1/0
7-3 return "done"
8 function openChannel
8-1 output text
8-2 const rx value:channel.open<boolean>()
8-3 match value:rx
8-3-1 case pattern:err(why)
8-3-1-1 return "bad"
8-3-2 case pattern:ok(handle)
8-3-2-1 return "ok"
9 function nested
9-1 output text
9-2 return openChannel()
10 function many
10-1 output list<unsigned<8>>
10-2 var bytes type:list<unsigned<8>> value:[]
10-3 loop mode:times count:1025
10-3-1 set target:bytes value:list.append(bytes,unsigned<8>.of(255))
10-4 return bytes
""", encoding="utf8")
    image = built(exe, source)
    # A different program revision with identical output for report(1).
    changed = home/"새판.omni"
    changed.write_text(source.read_text(encoding="utf8").replace("E_REPORT", "E_NEW"), encoding="utf8")
    revision = built(exe, changed)
    def round_trip(entry, args, data, kind):
        dest = home/(entry+" 결과.bin")
        names = ["--result", entry]
        target = [image, *names, "--out", dest]
        for action in ("plan", "save", "verify"):
            cmd = action+"-stream"
            info = driver(exe, image, cmd, names, *args)
            assert info["streamInputs"] == 0 and info["streamOutput"] == kind
            assert providers(info) == ([["argument"]] if args else [[]])
            if action == "plan":
                reply = json.loads(run(exe, cmd, *target, *args))
                plan = reply["plan"]
                assert not dest.exists() and plan["format"] == "omnis-output/1"
                assert plan["imageSha256"] == digest(image)
                assert plan["outputPathSha256"] == sha256(str(dest.absolute()).encode()).hexdigest()
                assert plan["outputBytes"] == len(data) and plan["outputSha256"] == sha256(data).hexdigest()
                assert plan.get("preview") == (data.decode() if kind == "text" else None)
                ticket = ["--expect", reply["ticket"]]
            else:
                assert json.loads(run(exe, cmd, *target, *ticket, *args)) == dict(reply, action=action)
                assert dest.read_bytes() == data
        return dest, target, ticket

    round_trip("empty", [], b"", "text")
    round_trip("binary", [], b"\x00\x80\xff", "array<unsigned<8>,3>")
    round_trip("many", [], b"\xff"*1025, "list<unsigned<8>>")
    entry, args = "report", ["--arg", "1"]
    names = ["--result", entry]
    dest, target, ticket = round_trip(entry, args, b"same", "text")
    before = {f.name: digest(f) for f in home.iterdir() if f.is_file()}
    run(exe, "save-stream", *target, *ticket, *args, error="<결과 저장>:1 [-] E_STREAM_EXISTS")
    # Same bytes in every case. Content comparison alone cannot authorize a save.
    new = home/"다른 이름.txt"
    fresh = json.loads(run(exe, "plan-stream", image, *names, "--out", new, *args))
    other = ["--expect", fresh["ticket"]]
    # Win32 silently strips trailing dots/spaces. Check the original request
    # before normalizing, even when an existing ticket matches the short name.
    for suffix in (".", " ", "..", ":extra"):
        wrong = [image, *names, "--out", str(new)+suffix]
        run(exe, "plan-stream", *wrong, *args, error="E_STREAM_PATH")
        run(exe, "save-stream", *wrong, *other, *args, error="E_STREAM_PATH")
        run(exe, "verify-stream", image, *names, "--out", str(dest)+suffix, *ticket, *args, error="E_STREAM_PATH")
        assert not new.exists() and dest.read_bytes() == b"same"
    normal = str(home)+"\\.\\"+new.name
    assert json.loads(run(exe, "plan-stream", image, *names, "--out", normal, *args)) == fresh
    for app, fn, pin, value in [(image, entry, ticket, 1), (revision, entry, other, 1),
                                 (image, "other", other, 1), (image, entry, other, 2)]:
        run(exe, "save-stream", app, "--result", fn, "--out", new, *pin, "--arg", value, error="E_STREAM_STALE")
    for fn, error in [("broken", "E_REPORT"), ("divide", "E_ZERO_DIVIDE"),
                      ("wrong", "E_STREAM_TYPE"), ("nested", "E_FOLD_EFFECT")]:
        run(exe, "save-stream", image, "--result", fn, "--out", new, *other, error=error)
    driver(exe, image, "save-stream", ["--result", "wrong"], error=("signature", "E_STREAM_TYPE"))
    driver(exe, image, "save-stream", ["--result", "nested"], error=("effects", "E_FOLD_EFFECT"))
    run(exe, "plan-stream", image, *names, "--read-file", dest, "--out", new, *args, error="E_ARGUMENT")
    run(exe, "plan-stream", image, *names, *args, error="E_ARGUMENT")
    driver(exe, image, "plan-stream", ["report"]*3, "--stream-inputs", "0", error=("arguments", "E_ARGUMENT"))
    run(exe, "--run-memory", "1", "save-stream", image, *names, "--out", new, *other, *args, error="E_RESOURCE")
    assert before == {f.name: digest(f) for f in home.iterdir() if f.is_file()}
    for wrong in (b"Same", b"same!"):
        dest.write_bytes(wrong)
        run(exe, "verify-stream", *target, *ticket, *args, error="<결과 저장>:1 [-] E_STREAM_MISMATCH")
        assert dest.read_bytes() == wrong
    print("함수 결과 저장 · 빈 글자와 바이트 배열·목록, 같은 출력의 다른 경로·판본·함수·인자 거절, 실패 시 파일 보존")


def compatibility(exe, previous, home):
    # Keep the program, path, settings and raw input fixed. The old runner
    # still needs to understand a text ticket after a new runner saves it.
    source = ROOT/"src/stream/줄표시.omni"
    data = home/"newline.dat"
    data.write_bytes(b"A"*511 + b"\r\n" + "한글".encode() + b"\r")
    image = home/"lines.obc"
    older = home/"old-text.obc"
    run(exe, "build", source, image)
    run(previous, "build", source, older)
    assert image.read_bytes() == older.read_bytes()
    entry = ["준비", "줄표시", "완료"]
    assert driver(exe, image, "plan-stream", entry)["streamOutput"] == "text"
    args = [image, *entry, "--read-file", data]
    plan = json.loads(run(previous, "plan-stream", *args))
    assert json.loads(run(exe, "plan-stream", *args)) == plan
    saved = home/"lines.txt"
    tail = ["--out", saved, "--expect", plan["ticket"]]
    run(exe, "save-stream", *args, *tail)
    run(previous, "verify-stream", *args, *tail)
    assert saved.read_bytes() == b"CRLF\nCR\n"
    before = home/"old-audio.obc"
    run(previous, "build", SWAP, before)
    assert before.read_bytes() == (home/"좌우교환.obc").read_bytes()
    driver(previous, before, "plan-stream", ENTRIES, "--arg", "3", error=("signature", "E_STREAM_TYPE"))
    print("글자 출력 · 이전 판과 명령 파일·확인표 일치, 새 판에서 저장 후 이전 판에서 대조, 같은 음향 프로그램의 기존 거절 확인")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--previous", type=Path, help="runner before byte stream output")
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="om-bytes-") as folder:
        home = Path(folder)
        (home/SWAP.name).write_bytes(SWAP.read_bytes())
        check_types(exe, home)
        text_intervals(exe, home)
        source_lines(exe, home, text_program(exe, home/"원문줄.obc", "--source", ROOT/"src/stream/원문줄.omni"))
        audio(exe, home, args.large)
        heightmaps(exe, home)
        table_output(exe, home)
        quoted_rows(exe, home)
        fixed_image = quote_report(exe, home)
        named_quote(exe, home, fixed_image)
        ordered_table(exe, home)
        replay_rows(exe, home)
        with TemporaryDirectory(dir=home) as outputs:
            computed_output(exe, Path(outputs))
        if args.previous:
            compatibility(exe, args.previous.resolve(strict=True), home)


if __name__ == "__main__":
    main()
