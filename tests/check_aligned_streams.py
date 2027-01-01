"""Ordered read grants, checked edits and old ticket compatibility."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_binary_stream import APPS, LIB, OUTPUT_LOCK, WRITER
from check_driver_inputs import built, driver, providers
from check_fold_refactor import altered_files, reject
from check_refactor import ROOT, Suite, digest, group, refactor, run
from check_stream_bytes import ENTRIES, SWAP, program, swap
from check_stream_refactor import output


APP = APPS/"표본결합.omni"
FLAGS = ["--lock", OUTPUT_LOCK, "--library", LIB, "--library", WRITER]
SOUND = ["음향준비", "표본결합", "결합완료"]
MAP = ["지형준비", *SOUND[1:]]
PASS = ["begin", "transform", "finish"]
PROBE = ["표본계산", "진행(너비:2,음향:거짓,기준:0,첫꼬리:[],둘째꼬리:[])", 23, 2]
DELTA = "성공(" + str(list((2-23).to_bytes(3, "little", signed=True))) + ")"


def grants(paths):
    return [part for path in paths for part in ("--read-file", path)]


def checked(exe, image, entries, paths, dest, expected, args=(), *, limit=None, selected=False):
    cli = [exe] if limit is None else [exe, "--run-memory", limit]
    command = [image, *entries, *grants(paths)]
    originals = [p.read_bytes() for p in paths]
    raw = run(*cli, "plan-stream", *command, *args)
    reply = json.loads(raw)
    plan = reply["plan"]
    serialized = json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode()
    assert reply["action"] == "plan" and reply["ticket"] == sha256(serialized).hexdigest()
    assert plan["format"] == ("omnis-stream/3" if selected else "omnis-stream/2")
    assert plan["imageSha256"] == digest(image)
    # Windows full paths retain the supplied spelling. resolve() can recase it.
    inputs = [
        dict(sourcePathSha256=sha256(str(path.absolute()).encode()).hexdigest(),
             inputSha256=digest(path), inputBytes=len(original))
        for path, original in zip(paths, originals)
    ]
    counts = [max(1, (len(data)+511)//512) for data in originals]
    if selected:
        for row, count in zip(inputs, counts, strict=True):
            row["chunks"] = count
    assert plan["inputs"] == inputs
    assert plan["chunks"] == (sum(counts) if selected else counts[0])
    assert plan["outputBytes"] == len(expected) and plan["outputSha256"] == sha256(expected).hexdigest()
    preview = json.loads(run(*cli, "plan-stream", *command, "--review-stream", *args))
    assert preview == dict(format="omnis-stream-review/1", phase="finish", status="ok", plan=plan)
    assert not dest.exists()
    for action in ("save", "verify"):
        result = run(*cli, action+"-stream", *command, "--out", dest, "--expect", reply["ticket"], *args)
        assert json.loads(result) == dict(reply, action=action)
        assert dest.read_bytes() == expected and [p.read_bytes() for p in paths] == originals
    return reply["ticket"]


def samples(width, sound):
    # Generate values first. Encode inputs and expected output independently
    # of the runner, including samples straddling two successive chunk edges.
    def pack(numbers, n, signed):
        return b"".join(v.to_bytes(n, "little", signed=signed) for v in numbers)

    if sound:
        m = 1 << (8*width-1)
        first = [-m, m-1, -5, 13, 0, 22, -14]
        second = [0, 0, 24, -91, -1, -101, 9]
        answer = [a+b for a, b in zip(first, second)]
    else:
        m = (1 << (8*width))-1
        first = [m, 0, m, 7, 11, 1, 253]
        second = [0, m, m, 11, 7, 0, 3]
        answer = [b-a for a, b in zip(first, second)]
    return (pack(first*83, width, sound), pack(second*83, width, sound),
            pack(answer*83, width if sound else width+1, True))


def refusal(exe, command, error, dest, ticket="0"*64, args=()):
    before = group(dest.parent)
    run(exe, "save-stream", *command, "--out", dest, "--expect", ticket, *args, error=error)
    assert group(dest.parent) == before


def applications(exe, image, home):
    a, b = home/"왼쪽.raw", home/"오른쪽.raw"
    command = [image, *SOUND, *grants([a, b])]
    dest = home/"거절.raw"
    args = ["--arg", 3]
    for entries in (MAP, SOUND):
        for width in (range(1, 8) if entries == MAP else (2, 4, 3)):
            x, y, answer = samples(width, entries == SOUND)
            a.write_bytes(x)
            b.write_bytes(y)
            ticket = checked(exe, image, entries, [a, b], home/f"{entries[0]}{width}.raw",
                             answer, ["--arg", width])
            # The same ticket and bytes must survive reuse, including limits
            # that previously failed after a smaller allowance succeeded.
            if entries == MAP:
                limits = {1: (10752, 13*1024, 14*1024), 3: (113*1024, 114*1024, 118*1024),
                          4: (10048,), 5: (11296,), 7: (12432, 12544)}
                for limit in limits.get(width, ()):
                    assert checked(exe, image, entries, [a, b], home/f"{width}-{limit}.raw",
                                   answer, ["--arg", width], limit=limit) == ticket
            elif width == 2:
                for limit in ("76KiB", "77KiB"):
                    assert checked(exe, image, entries, [a, b], home/f"sound-{limit}.raw",
                                   answer, ["--arg", width], limit=limit) == ticket
    # Addition is commutative. Reversed grants still need a different ticket.
    refusal(exe, [image, *SOUND, *grants([b, a])], "E_STREAM_STALE", dest, ticket, args)
    twin = home/"복제.raw"
    twin.write_bytes(y)
    refusal(exe, [image, *SOUND, *grants([a, twin])], "E_STREAM_STALE", dest, ticket, args)
    before = group(home)
    run(exe, "--run-memory", 1, "save-stream", *command, "--out", dest, "--expect", ticket,
        *args, error="E_RESOURCE")
    assert group(home) == before
    for item in (a, b):
        refusal(exe, command, "E_STREAM_EXISTS", item, ticket, args)
        run(exe, "verify-stream", *command, "--out", item, "--expect", ticket, *args, error="E_STREAM_COPY")
    b.write_bytes(y[:-3]+bytes(3))
    refusal(exe, command, "E_STREAM_STALE", dest, ticket, args)
    for shorter in (True, False):
        b.write_bytes(y[:-1] if shorter else y+b"\0")
        refusal(exe, command, "E_STREAM_LENGTH", dest, ticket, args)
    for raw in (x[:-1], x[:-2]):
        a.write_bytes(raw)
        b.write_bytes(y[:len(raw)])
        refusal(exe, command, "E_PARTIAL_SAMPLE", dest, ticket, args)
    for high,extra in ((8388607,1),(-8388608,-1)):
        a.write_bytes(bytes(1026)+high.to_bytes(3, "little", signed=True))
        b.write_bytes(bytes(1026)+extra.to_bytes(3, "little", signed=True))
        refusal(exe, command, "E_BYTE_RANGE", dest, ticket, args)
    a.write_bytes(b"")
    b.write_bytes(b"")
    checked(exe, image, SOUND, [a, b], home/"empty.raw", b"", args)
    refusal(exe, command, "E_PCM_WIDTH", dest, args=["--arg", 1])
    refusal(exe, [image, *MAP, *grants([a, b])], "E_HEIGHT_WIDTH", dest, args=["--arg", 8])
    print("같은 위치 · 정수 음향 합과 지형 차이, 조각 경계, 순서·경로·내용 변경과 늦은 실패 시 미저장 확인")


def limits(exe, home):
    # Read all available arguments (state, 14 sources, final flag).
    n = 14
    src = home/"all.omni"
    text = program("file.chunk", f"chunk{n}", sources=n)
    src.write_bytes(text.encode())
    image = built(exe, src)
    paths = [home/f"{i}.dat" for i in range(n)]
    for driver_name in ("plan-stream", "save-stream", "verify-stream"):
        info = driver(exe, image, driver_name, PASS, "--stream-inputs", str(n))
        assert info["streamInputs"] == n
        assert providers(info) == [[], ["state", *(["chunk"]*n), "last"], ["state"]]
        driver(exe, image, driver_name, PASS, error=("signature", "E_STREAM_TYPE"))
    broken = home/"wrong.omni"
    broken.write_bytes(text.replace("chunk9 type:file.chunk", "chunk9 type:text").encode())
    wrong = built(exe, broken)
    driver(exe, wrong, "plan-stream", PASS, "--stream-inputs", str(n), error=("signature", "E_STREAM_TYPE"))
    driver(exe, image, "plan-stream", PASS, "--stream-inputs", "0", error=("arguments", "E_ARGUMENT"))
    driver(exe, image, "plan-stream", PASS, "--stream-inputs", "15", error=("signature", "E_ARGUMENT"))
    run(exe, "plan-stream", wrong, *PASS, *grants(paths), error="E_STREAM_TYPE")
    run(exe, "plan-stream", image, *PASS, *grants(paths[:-1]), error="E_STREAM_TYPE")
    run(exe, "plan-stream", image, *PASS, *grants(paths+paths[:1]), error="E_ARGUMENT")
    run(exe, "plan-stream", image, *PASS, *grants(paths), error="E_FILE_GRANT")
    for i, path in enumerate(paths):
        path.write_bytes(bytes([i])*513)
    ticket = checked(exe, image, PASS, paths, home/"pass.dat", paths[-1].read_bytes())
    # The output is byte-identical to the last input. A separate copy
    # passed above. A second name for the input cannot stand in for it.
    alias = home/"alias.dat"
    alias.hardlink_to(paths[-1])
    command = [image, *PASS, *grants(paths)]
    before = group(home)
    for target, code in [(alias, "E_STREAM_COPY"), (str(home/"pass.dat")+"::$DATA", "E_STREAM_PATH"),
                         (str(home/"pass.dat")+".", "E_STREAM_PATH")]:
        run(exe, "verify-stream", *command, "--out", target, "--expect", ticket, error=code)
    refusal(exe, command, "E_STREAM_EXISTS", alias, ticket)
    assert group(home) == before
    paths[9].write_bytes(bytes(513))  # unchanged output at equal size
    refusal(exe, [image, *PASS, *grants(paths)], "E_STREAM_STALE", home/"never.dat", ticket)
    run(exe, "--run-memory", "1MiB", "plan-stream", image, *PASS, *grants(paths))
    print("다중 변환 · 원본 14개와 마지막 입력 전달, 15개 거절, 자료를 열기 전 입력 수·자료형 확인")


def selected_inputs(exe, home):
    # Concatenate binary inputs. An empty file still supplies one final chunk.
    text = """1 record Step
1-1 field state type:integer
1-2 field data type:file.chunk
1-3 field nextInput type:integer
2 function begin
2-1 input advance type:integer
2-2 output result<integer,text>
2-3 return ok(advance)
3 function transform
3-1 input advance type:integer
3-2 input a type:option<file.chunk>
3-3 input b type:option<file.chunk>
3-4 input last0 type:boolean
3-5 output result<Step,text>
3-6 match value:a
3-6-1 case pattern:some(x)
3-6-1-1 if value:last0
3-6-1-1-1 then
3-6-1-1-1-1 return ok(Step(state:advance,data:x,nextInput:advance))
3-6-1-1-2 else
3-6-1-1-2-1 return ok(Step(state:advance,data:x,nextInput:1))
3-6-2 case pattern:none
3-6-2-1 match value:b
3-6-2-1-1 case pattern:some(y)
3-6-2-1-1-1 if value:last0
3-6-2-1-1-1-1 then
3-6-2-1-1-1-1-1 return ok(Step(state:advance,data:y,nextInput:0))
3-6-2-1-1-1-2 else
3-6-2-1-1-1-2-1 return ok(Step(state:advance,data:y,nextInput:2))
3-6-2-1-2 case pattern:none
3-6-2-1-2-1 return err("missing input")
4 function finish
4-1 input state type:integer
4-2 output result<text,text>
4-3 return ok("joined")
"""
    source = home/"join.omni"
    source.write_bytes(text.encode())
    image = built(exe, source)
    opts = ["--stream-inputs", "2", "--arg", "2"]
    info = driver(exe, image, "plan-stream", PASS, *opts)
    assert info["streamOrder"] == "selected"
    assert providers(info)[1] == ["state", "selected-chunk", "selected-chunk", "last"]
    a, b = home/"one.bin", home/"two.bin"
    for j, (left, right) in enumerate([(b"", b""), (b"", bytes(513)), (bytes(512), b""),
                                        (bytes(range(256))*3, b"\xff\0"*514)]):
        a.write_bytes(left)
        b.write_bytes(right)
        checked(exe, image, PASS, [a, b], home/f"join{j}.dat", left+right, ["--arg", 2], selected=True)
    for invalid in (-1, 0, 1, 3, 2**90):
        refusal(exe, [image, *PASS, *grants([a, b])], "E_STREAM_NEXT", home/"rejected.bin",
                args=["--arg", invalid])
    mixed = home/"mixed.omni"
    mixed.write_bytes(text.replace("b type:option<file.chunk>", "b type:file.chunk")
                      .replace("match value:b", "match value:a").encode())
    driver(exe, built(exe, mixed), "plan-stream", PASS, *opts, error=("signature", "E_STREAM_TYPE"))
    print("원본 선택 · 서로 다른 길이와 빈 파일, 미완료 종료·끝난 원본·잘못된 번호와 혼합 선언 거절")


def local_edit(suite, a, b, answer, bad):
    originals = {p: digest(p) for p in (APP, LIB, WRITER, OUTPUT_LOCK, a, b)}
    lookup = [*suite.tool, APP, "explore"]
    listing = json.loads(run(*lookup, *FLAGS, "--app-file", APP.name, "--request", "표본계산"))
    assert any(f["target"] == "표본계산" for f in listing["functions"])
    view = json.loads(run(*lookup, "표본계산", *FLAGS, "--choices", "--callers"))
    assert [c["selector"] for c in view["choices"]] == ["합", "차이"]
    assert [c["caller"] for c in view["incoming"]] == ["표본결합"]
    scope = ["--app-file", APP.name, "--seen", view["seen"]]
    case = ["--multi-stream-case", *SOUND, 2, a, b, 3]
    probes = [*FLAGS, *case, "--multi-stream-case", *MAP, 2, a, b, 3,
              "--multi-stream-case", *SOUND, 2, *bad, 2]
    args = [APP, "extract", "표본계산", "합", "소리합", *probes]
    preview = json.loads(run(*suite.tool, *args, "--seen", view["seen"]))
    assert preview["changed"] == [APP.name] and preview["change"]["path"] == "5-5-1-1"
    dest, result = suite.edit("앱계산", *args, *scope, "--then", "extract", "표본계산", "차이", "지형차")
    first, second = result["steps"]
    assert first["after"] == preview["after"] and second["changed"] == [APP.name]
    assert first["change"]["inputKeys"]["after"] == second["change"]["inputKeys"]["before"]
    assert second["change"]["path"] == "5-5-2-1"
    assert first["results"] == second["results"] == preview["results"]
    sound, terrain, error = result["results"]
    output(sound, "finish", "ok", answer)
    # The same bytes represent unsigned elevations for the second entry.
    def heights(path):
        raw = path.read_bytes()
        return [int.from_bytes(raw[i:i+3], "little") for i in range(0, len(raw), 3)]
    deltas = b"".join((y-x).to_bytes(4, "little", signed=True) for x, y in zip(heights(a), heights(b)))
    output(terrain, "finish", "ok", deltas)
    assert output(error, "step", "err", b"")["summary"] == "E_BYTE_RANGE"
    for target in ("오타::표본계산", "::표본계산"):
        suite.edit("잘못된 별명", APP, "extract", target, "합", "소리합", *FLAGS, *case, error="E_ALIAS")
    suite.edit("앱밖", APP, "extract", "바이트::정수읽기", "앞길이", "이월길이",
               *FLAGS, *case, *scope, error="E_SCOPE")
    local_inputs(suite, probes, view["seen"], result["results"])
    assert all(digest(p) == stamp for p, stamp in originals.items())
    assert all(digest(dest/p.name) == originals[p] for p in (LIB, WRITER, OUTPUT_LOCK))
    print("한 원문 편집 · 합과 차이 분리, 음향·지형·범위 오류, 잠금과 두 패키지 보존, 별명 오타 거절")


def local_inputs(suite, probes, seen, expected):
    order = ["--order", "설정", "둘째값", "첫값"]
    suite.edit("외부 순서", APP, "reorder", "표본계산", *order, *probes, error="E_ENTRY")
    cmd = [APP, "signature", "표본계산", "내부계산", *order, *probes, "--seen", seen]
    dest, report = suite.edit("입력 교환", *cmd)
    info = report["change"]
    assert report["changed"] == [APP.name] and info["changedSources"] == [APP.name]
    assert info["entryContract"]["protectPosition"] and info["retainedEntry"]
    assert info["inputs"] == ["설정", "첫값", "둘째값"] and info["order"] == order[1:]
    assert info["callers"] == ["표본결합"] and info["locations"][0]["path"] == "7-10-6-2-1-2-1"
    assert report["results"] == expected
    for p in (LIB, WRITER, OUTPUT_LOCK):
        assert digest(dest/p.name) == digest(p)
    # Exercise the unchanged external position contract separately from
    # the migrated named call. A commutative sum would hide a swapped pair.
    for side, source in (("before", APP), ("after", dest/APP.name)):
        key = info["inputKeys"][side]
        assert key == f"v1.{digest(source)}.{digest(OUTPUT_LOCK)}"
        image = suite.home/(side+".obc")
        run(suite.exe, "build", source, image, *FLAGS, "--expect-inputs", key)
        def evaluate(name, sound, x, y):
            state = f"진행(너비:2,음향:{sound},기준:0,첫꼬리:[],둘째꼬리:[])"
            return run(suite.exe, "run", image, name, "--arg", state, "--arg", x, "--arg", y)

        assert evaluate("표본계산", "거짓", 23, 2) == DELTA
        assert evaluate("표본계산", "참", 32767, 1) == '실패("E_BYTE_RANGE")'
        if side == "after":
            assert evaluate("내부계산", "거짓", 2, 23) == DELTA
    suite.edit("다른 입력 요청", *cmd[:-2], "--expect", report["basis"], "--app-file", APP.name, error="E_STALE")
    print("잠근 한 원문 · 기존 입구와 새 입력 순서, 24비트 음향·지형, 16비트 범위 오류와 판본 대조")


def combined(suite, a, b, answer):
    edit = [APP, "signature", "표본계산", "내부계산", "--order", "설정", "둘째값", "첫값", *FLAGS]
    task = ["--task-case", *PROBE]
    stream = ["--multi-stream-case", *SOUND, 2, a, b, 3]
    mixed = [*edit, *task, *stream]
    budget = ["--usage", "--run-memory", "4MiB"]
    preview = json.loads(run(*suite.tool, *mixed, *budget))
    expected = ["--expect", preview["basis"]]
    dest, saved = suite.edit("함께", *mixed, *budget, *expected)
    assert saved["changed"] == [APP.name] and not list(dest.rglob("*.data"))
    assert all(digest(dest/p.name) == digest(p) for p in (LIB, WRITER, OUTPUT_LOCK))
    rows = saved["results"]
    assert rows == preview["results"] and len(rows) == 6
    assert [(r["quantum"], r["value"]) for r in rows[:4]] == [(q, DELTA) for q in (32, 32, 1, 1)]
    for r in rows[4:]:
        output(r, "finish", "ok", answer)
    assert [r.get("runLimitBytes") for r in rows] == [None, 4 << 20]*3
    for side in ("before", "after"):
        samples = saved["usage"][side][APP.name]["samples"]
        assert ["runPeakBytes" in s for s in samples] == [False, True]*3
    plain = suite.home/"일반 출력"
    message = run(*(arg for arg in suite.tool if arg != "--json"), *mixed, *budget, *expected, "--out", plain)
    assert group(plain) == saved["after"] and "새 사본" in message
    for n, source in enumerate((a, b), 1):
        size = source.stat().st_size
        assert message.count(f"원본 {n} {size}/{size}바이트 읽음") == 2
    with patch.object(refactor, "display_report", side_effect=refactor.Refusal("display failed")):
        reject(suite, refactor.Project, mixed, "display failed")
    # Swapping the files preserves a sum, but changes the reviewed request.
    suite.edit("반대 순서", *mixed[:-3], b, a, 3, *budget, *expected, error="E_STALE")
    suite.edit("다른 호출", *edit, *task[:-1], 3, *stream, *budget, *expected, error="E_STALE")
    suite.edit("입구 비용", *mixed, "--no-growth", error="E_GROWTH")

    def changed_image(old, new):
        class Changed(refactor.Project):
            def build(self, directory, image, app, lock):
                super().build(directory, image, app, lock)
                if directory == self.after:
                    source, other = self.work/APP.name, self.work/"other.obc"
                    raw = (directory/app).read_bytes()
                    assert raw.count(old.encode()) == 1
                    source.write_bytes(raw.replace(old.encode(), new.encode()))
                    run(self.exe, "build", source, other, *FLAGS)
                    other.replace(image)
        return Changed

    reject(suite, changed_image("첫값:첫값, 둘째값:둘째값", "첫값:둘째값, 둘째값:첫값"), mixed, "E_TASK_CHANGE", "value")
    reject(suite, changed_image("첫값:가,둘째값:나", "첫값:가,둘째값:가"), mixed, "E_BEHAVIOR", "result.phase")

    class Missing(refactor.Project):
        def check_files(self, image, app, measure):
            rows, stats = super().check_files(image, app, measure)
            return rows[:-1], stats  # Both sides would otherwise agree.

    class Switched(refactor.Project):
        def check_files(self, image, app, measure):
            # The task run has finished and the file run has not started.
            try:
                with image.open("r+b"):
                    raise AssertionError("writable between runs")
            except PermissionError:
                pass
            rows, stats = super().check_files(image, app, measure)
            return rows, dict(stats, imageSha256="0"*64)

    reject(suite, Missing, mixed, "E_COVERAGE")
    reject(suite, Switched, mixed, "E_STALE")
    # Same files and callbacks, two different start arguments. A failure
    # in the application is a valid case and must not be erased.
    for prefix in (edit, [*edit, *task]):
        for tail in ([*stream[:-3], b, a, 3], [*stream[:-1], 1]):
            pair = [*prefix, *stream, *tail]
            rows = json.loads(run(*suite.tool, *pair))["results"][-2:]
            assert len(rows) == 2 and rows[0]["result"] != rows[1]["result"]
            assert all("_checkedRun" not in row for row in rows)
            for fault in ("omit", "repeat", "reverse", "result"):
                reject(suite, altered_files(fault), pair, "E_COVERAGE")
    reject(suite, altered_files("limit"), [*edit, *stream, *budget], "E_COVERAGE")
    print("같은 앱 · 개별 호출과 두 파일 변환, 한쪽 오답·누락·실행 파일 교체와 판본 변경 거절")


def editor(suite):
    exe, home = suite.exe, suite.home
    a, b = home/"음향1.data", home/"음향2.data"
    x, y, answer = samples(3, True)
    a.write_bytes(x)
    b.write_bytes(y)
    bad = [home/f"범위{i}.data" for i in (1, 2)]
    for f in bad:
        f.write_bytes(b"\xff\x7f"+bytes(1024))
    local_edit(suite, a, b, answer, bad)
    combined(suite, a, b, answer)
    extract = ["extract", "바이트::정수읽기", "앞길이", "이월길이"]
    base = [APP, *extract, *FLAGS]
    case = ["--multi-stream-case", *SOUND, 2]
    good = [*base, *case, a, b, 3]
    args = [*good, *case, *bad, 2, *case, a, b, 1, "--run-memory", "1MiB", "--usage"]
    preview = json.loads(run(*suite.tool, *args))
    rows = preview["results"]
    assert len(rows) == 6 and b.name not in json.dumps(rows, ensure_ascii=False)
    for regular, bounded in zip(rows[::2], rows[1::2]):
        assert dict(regular, runLimitBytes=1 << 20) == bounded
    output(rows[0], "finish", "ok", answer)
    early = output(rows[2], "step", "err", b"")
    assert early["summary"] == "E_BYTE_RANGE" and early["chunks"] == 1
    for path, seen, full in zip(bad, early["inputs"], rows[2]["inputs"]):
        assert seen["inputBytes"] == 512 and seen["inputSha256"] == sha256(path.read_bytes()[:512]).hexdigest()
        assert full == dict(inputBytes=1026, inputSha256=digest(path))
    assert output(rows[4], "start", "err", b"")["chunks"] == 0
    expected = ["--expect", preview["basis"]]
    raw = bad[1].read_bytes()
    bad[1].write_bytes(raw[:-1]+b"\1")
    suite.edit("실패뒤변경", *args, *expected, error="E_STALE")
    bad[1].write_bytes(raw)
    suite.edit("누락", *base, *case, a, error="E_CASE")
    suite.edit("작업범위", *base, "--app-multi-stream-case", APP.name, *SOUND, 2, a, b, 3, error="--workspace")
    dest, report = suite.edit("두파일편집", *args, *expected)
    assert report["results"] == rows and not list(dest.rglob("*.data"))

    class LostSource(refactor.Project):
        def run(self, *params, **kwargs):
            raw = super().run(*params, **kwargs)
            if params[0] == "plan-stream":
                data = json.loads(raw)
                data["plan"]["inputs"].pop()
                return json.dumps(data)
            return raw

    class SwitchedSource(refactor.Project):
        def run(self, *params, **kwargs):
            raw = super().run(*params, **kwargs)
            if params[0] == "plan-stream":
                data = json.loads(raw)
                data["plan"]["inputs"][1]["inputSha256"] = digest(a)
                return json.dumps(data)
            return raw

    reject(suite, LostSource, good, "E_FOLD_RESULT")
    reject(suite, SwitchedSource, good, "E_FOLD_RESULT")

    # A single library change must also preserve the other app's ordered inputs.
    root = home/"연결"
    root.mkdir()
    for lib in (LIB, WRITER):
        (root/lib.name).write_bytes(lib.read_bytes())
    for name in ("소리", "지형"):
        (root/(name+".omni")).write_bytes(APP.read_bytes())
        (root/(name+".lock")).write_bytes(OUTPUT_LOCK.read_bytes())
    left, right, delta = samples(3, False)
    a.write_bytes(left)
    b.write_bytes(right)
    _, both = suite.edit("연결편집", root/"소리.omni", *extract, "--workspace", root,
                         *case, b, b, 3, "--app-multi-stream-case", "지형.omni", *MAP, 2, a, b, 3,
                         "--app-task-case", "지형.omni", *PROBE)
    assert set(both["changed"]) == {LIB.name, "소리.lock", "지형.lock"}
    doubled = b"".join((2*int.from_bytes(right[i:i+3], "little", signed=True)).to_bytes(3, "little", signed=True)
                       for i in range(0, len(right), 3))
    output(both["results"][0], "finish", "ok", doubled)
    first, second, conversion = both["consumers"]["지형.omni"]
    assert first["value"] == second["value"] == DELTA
    output(conversion, "finish", "ok", delta)
    print("다중 변환 편집 · 양쪽 입력 지문, 실패 뒤의 변경, 두 번째 증거 누락·변조 거절과 함수 분리 확인")


def compatibility(exe, previous, home):
    for name, app, entries, data, args, answer in (
        ("text", ROOT/"src/stream/줄표시.omni", ["준비", "줄표시", "완료"],
         b"A"*511+b"\r\n", [], b"CRLF\n"),
        ("bytes", SWAP, ENTRIES, bytes(range(255))*4, ["--arg", 3], swap(bytes(range(255))*4, 3)),
    ):
        source, copy = home/(name+".dat"), home/(name+".copy")
        source.write_bytes(data)
        image, prior = home/(name+".obc"), home/(name+"old.obc")
        run(exe, "build", app, image)
        run(previous, "build", app, prior)
        assert prior.read_bytes() == image.read_bytes()
        command = [image, *entries, "--read-file", source]
        reply = run(previous, "plan-stream", *command, *args)
        assert run(exe, "plan-stream", *command, *args) == reply
        tail = ["--out", copy, "--expect", json.loads(reply)["ticket"], *args]
        run(exe, "save-stream", *command, *tail)
        run(previous, "verify-stream", *command, *tail)
        assert copy.read_bytes() == answer
    print("직전판 호환 · 한 파일의 글자와 바이트 출력, 실행 명령·계획·확인표 일치와 교차 저장·대조 확인")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    options = parser.parse_args()
    runner = options.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="om-streams-") as tmp:
        folder = Path(tmp)
        binary = folder/"표본결합.obc"
        run(runner, "build", APP, binary, *FLAGS)
        applications(runner, binary, folder)
        limits(runner, folder)
        selected_inputs(runner, folder)
        editor(Suite(folder, runner))
        if options.previous:
            compatibility(runner, options.previous.resolve(strict=True), folder)
