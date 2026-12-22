"""Read-only editor examples. Use real compiler results, including wrong candidates."""
import argparse
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_binary_stream import APPS, ENTRIES, LIB, audio, library_pair, maps, unpack_field
from check_refactor import CLI, SHOP, Refusal, Suite, digest, read, refactor, run
from check_refactor_guide import choose, save
from check_workspace import tree
from refactor_ops import index, ordinary, serialize
from test_fold_file import GENERIC, LINE, LINES, SIMPLE, report


def media(suite):
    home, exe = suite.home, suite.exe
    work = home/"두 앱"
    player = work/"녹음.omni"
    other = "그림/지형.omni"
    (work/other).parent.mkdir(parents=True)
    for p in (player, work/other):
        shutil.copyfile(APPS/p.name, p)
    a, b = library_pair(exe, home, read(LIB))
    left, right = work/"공유.ons", work/"도착.ons"
    left.write_bytes(serialize(a))
    right.write_bytes(serialize(b))
    run(exe, "lock", work/"녹음.lock", left, "바이트", "바이트", right, "도착", "도착")
    run(exe, "lock", work/"그림/지형.lock", left, "바이트", "바이트")
    before = tree(work)

    def inputs(items, prefix, options):
        args, expected = [], []
        for i, (raw, value) in enumerate(items):
            path = home/f"검사 전용 {prefix} {i}.bin"
            path.write_bytes(raw)
            args.extend([*options, *ENTRIES, path])
            expected.append((path, value))
        return args, expected

    wav = next(pair for pair in audio() if isinstance(pair[1], dict) and pair[1]["프레임수"] == 802)
    height = next(pair for pair in maps() if pair[0].startswith(b"P5\n#") and len(pair[0]) == 511+2*1028)
    # A 16-bit sample across a chunk boundary, a failure before EOF and a short final value.
    main, records = inputs([wav, (b"xxxx"+bytes(512), ("E_WAV_RIFF", 0, "step")),
                            (b"", ("E_WAV_SHORT", 0, "finish"))], "녹음", ["--fold-case"])
    extra, images = inputs([height, (b"P2", ("E_PGM_MAGIC", 1, "step")),
                            (b"P5 1 1 256 \1", ("E_MAP_SHORT", 12, "finish"))], "지도", ["--app-fold-case", other])
    args = [*suite.tool, player, "guide", "앞길이와 길이 계산을 「길이계산」 함수로 분리해줘.",
            "--workspace", work, "--move-to", "도착", "--usage", *main, *extra]
    one, = choose(args)
    assert one["target"] == "바이트::정수읽기" and one["outputs"] == ["앞길이", "길이"]
    # A change in a secondary input invalidates the menu before editing.
    path, _ = images[1]
    raw = path.read_bytes()
    path.write_bytes(b"P9")
    run(*args, "--pick", one["pick"], error="E_STALE")
    path.write_bytes(raw)
    dest = home/"옮긴 뒤"
    result = save(args, one, dest)
    assert [s["operation"] for s in result["steps"]] == ["block", "move"]
    assert result["before"] == before == tree(work)
    assert set(result["changed"]) == {"공유.ons", "도착.ons", "녹음.lock", "그림/지형.lock"}
    assert result["consumerLocks"] == {other: "그림/지형.lock"}
    assert "검사 전용" not in json.dumps(result, ensure_ascii=False)
    assert set(tree(dest)) == set(before)
    origin, target = read(dest/left.name), read(dest/right.name)
    assert {n["id"] for n in a["nodes"]+b["nodes"]} <= index(origin).keys() | index(target).keys()
    assert index(read(LIB)).keys() <= index(target).keys()
    assert index(origin).keys().isdisjoint(index(target).keys())
    for app, expected, rows in [(player.name, records, result["results"]), (other, images, result["consumers"][other])]:
        assert len(rows) == len(expected)
        assert result["steps"][0]["consumers" if app == other else "results"] == (
            result["consumers"] if app == other else result["results"])
        lock = (dest/app).with_suffix(".lock")
        assert all(r["revision"] == target["revision"] for r in read(lock)["imports"])
        compiled = home/(Path(app).stem+".obc")
        run(exe, "build", dest/app, compiled, "--lock", lock, "--library", dest/right.name)
        for row, (path, value) in zip(rows, expected):
            data = row["result"]
            assert row["inputBytes"] == path.stat().st_size and row["inputSha256"] == digest(path)
            assert row["callbacks"] == ENTRIES and data == report(exe, compiled, ENTRIES, path)
            payload = data["root"]["payload"]
            fields = {name: unpack_field(v) for name, v in payload["fields"].items()}
            if isinstance(value, tuple):
                assert data["root"]["tag"] == "err" and (fields["코드"], fields["위치"], data["phase"]) == value
            else:
                assert data["root"]["tag"] == "ok" and value == fields
        for phase in ("before", "after"):
            measurements = result["usage"][phase][app]["samples"]
            assert len(measurements) == 3 and all(m["instructions"] > 0 for m in measurements)
            assert measurements[1]["finishTicks"] is None and measurements[2]["finishTicks"] is not None
    assert records[1][0].stat().st_size > result["results"][1]["result"]["bytesRead"] == 512

    # Change only the error position in a second app. Success, error code, phase,
    # number of bytes consumed and all the primary app's results stay identical.
    class WrongOffset(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after and app == other:
                p = directory/app
                token = '코드:"E_PGM_MAGIC",위치:위치'
                assert p.read_text(encoding="utf8").count(token) == 1
                p.write_bytes(p.read_bytes().replace(token.encode(), (token+"+1").encode()))
            super().build(directory, image, app, lock)

    op = [player, "move", "바이트", "도착", "--workspace", work, *main, *extra]
    reject(suite, WrongOffset, op, "E_BEHAVIOR", other, "2번째", "fields.위치.value")
    assert tree(work) == before


def reject(suite, changed, args, *messages):
    dest = suite.home/"거절"
    command = [CLI, "--exe", suite.exe, *args, "--out", dest]
    with patch.object(sys, "argv", list(map(str, command))), patch.object(refactor, "Project", changed):
        try:
            refactor.main(refactor.cli())
        except Refusal as err:
            assert all(text in str(err) for text in messages), err
        else:
            raise AssertionError("unexpected publication")
    assert not dest.exists()


def altered_files(fault):
    """Corrupt the assembled records after real execution on each side."""
    class Altered(refactor.Project):
        def check_files(self, image, app, measure):
            rows, stats = super().check_files(image, app, measure)
            assert len(rows) == 2
            if fault == "omit":
                rows.pop()
            elif fault == "repeat":
                rows[1] = rows[0].copy()
            elif fault == "reverse":
                rows.reverse()
            elif fault == "limit":
                rows[1]["runLimitBytes"] += 1
            else:
                assert fault == "result" and rows[0]["result"] != rows[1]["result"]
                # Keep the slot and the input metadata intact. Only
                # evidence from the actual runner can expose the swap.
                rows[1]["result"] = rows[0]["result"]
            return rows, stats
    return Altered


def files(suite):
    home = suite.home
    data = home/"입력 파일.txt"
    data.write_bytes(b"A"*511 + b"\n" + b"b"*512 + b"\n")
    original = data.read_bytes()
    src = home/"줄바꿈.omni"
    shutil.copyfile(LINES, src)
    entry = [src, "extract", "완료", "반환", "결과만들기"]
    examples = ["--fold-case", *LINE, data]
    args = [*entry, *examples]
    suite.edit("일괄 실행", *entry, "--case", "시작", error="E_EFFECT")
    suite.edit("기존 예시", *args, "--case", "시작", error="E_CASE")
    suite.edit("없는 앱", *args, "--app-fold-case", "없음.omni", *LINE, data, error="--workspace")
    suite.edit("잘못된 실행", *entry, "--fold-case", "시작", "완료", "완료", data, error="E_FOLD_TYPE")
    suite.edit("성장", *args, "--no-growth", error="E_GROWTH")
    for path in [home, home/"없음.txt", home/"NUL", str(data)+":hidden"]:
        suite.edit("일반 파일 아님", *entry, "--fold-case", *LINE, path, error="E_FOLD_INPUT")
    with data.open("r+b"):
        suite.edit("쓰기 중", *args, error="E_FOLD_INPUT")
    preview = json.loads(run(*suite.tool, *args))
    row, = preview["results"]
    assert row["result"]["root"]["payload"]["value"] == "2"
    assert row["result"]["chunks"] == 3 and row["inputSha256"] == digest(data)
    expected = ["--expect", preview["basis"]]
    # The output of the example would still be two. The size is unchanged too.
    data.write_bytes(b"B" + original[1:])
    suite.edit("같은 크기", *args, *expected, error="E_STALE")
    data.write_bytes(original)
    suite.edit("다른 함수", *entry, "--fold-case", "시작", "조각세기", "시작", data,
               *expected, error="E_STALE")
    other = home/"복제.txt"
    other.write_bytes(original)
    for path in (data, other):
        repeated = [*args, "--fold-case", *LINE, path]
        rows = json.loads(run(*suite.tool, *repeated))["results"]
        assert rows == [row, row] and "_checkedRun" not in row
        reject(suite, altered_files("repeat"), repeated, "E_COVERAGE")
    suite.edit("다른 경로", *entry, "--fold-case", *LINE, other, *expected, error="E_STALE")
    other.replace(data)
    suite.edit("다른 파일", *args, *expected, error="E_STALE")
    # Try writing/replacing after the original run and again before publication.
    other.write_bytes(b"replacement")
    attempts = []

    def try_write():
        for op in (lambda: data.open("r+b"), lambda: other.replace(data)):
            try:
                op()
            except PermissionError:
                attempts.append(1)
            else:
                raise AssertionError("unlocked during edit")

    class CheckLock(refactor.Project):
        def edit_function(self, previous=None):
            try_write()
            return super().edit_function(previous)

        def publish(self, result):
            try_write()
            src.write_bytes(src.read_bytes() + b"\n")
            return super().publish(result)

    reject(suite, CheckLock, args, "E_STALE")
    assert len(attempts) == 4 and data.read_bytes() == original
    with data.open("r+b"):
        pass

    class WrongCount(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory/app).write_bytes(LINES.read_bytes().replace(b"=10", b"=13"))
            super().build(directory, image, app, lock)

    reject(suite, WrongCount, args, "E_BEHAVIOR", "payload.value")
    assert data.read_bytes() == original


def mixed(suite):
    # A pure main app and a file consumer share the changed package.
    w, other = suite.home/"연결", "다른 앱.omni"
    shutil.copytree(SHOP, w)
    shutil.copyfile(w/"가게.lock", w/"다른 앱.lock")
    source = SIMPLE.replace("return 0", "return 가격::차감(원가:10,할인:4)").replace(
        "result<text,text>", "result<integer,text>").replace('ok("done")', 'ok(prev)')
    (w/other).write_bytes(source.encode())
    data = suite.home/"두 조각.bin"
    data.write_bytes(bytes(1024))
    args = [w/"가게.omni", "extract", "가격::차감", "중간", "계산한값",
            "--siblings", "--app-fold-case", other, *GENERIC, data, "--usage"]
    suite.edit("중복 예시", *args, "--app-case", other, "start", error="E_CASE")
    suite.edit("대상 밖", *args, "--app-fold-case", "없는앱.omni", *GENERIC, data, error="E_CASE")
    _, saved = suite.edit("서로 다른 예시", *args)
    assert saved["results"][0]["value"] == "[24, 6, 6]"
    assert saved["consumers"][other][0]["result"]["root"]["payload"]["value"] == "1030"
    assert set(saved["usage"]["after"]) == {other, "가게.omni"}


def chunks(suite):
    # The helper uses a chunk already received. Two full chunks and a single
    # trailing byte contribute different values. No file handle is passed.
    src, data = suite.home/"조각.omni", suite.home/"세 조각.bin"
    source = SIMPLE.replace("2-4 return ok(prev+file.chunk_length(part))", """2-4 const head value:file.chunk_at(part,0)
2-5 match value:head
2-5-1 case pattern:some(n)
2-5-1-1 return ok(prev+n)
2-5-2 case pattern:none
2-5-2-1 return err("empty")""").replace("result<text,text>", "result<integer,text>").replace('ok("done")', 'ok(prev)')
    src.write_bytes(source.encode())
    data.write_bytes(b"\1"+bytes(511)+b"\x80"+bytes(511)+b"\xff")
    dest, result = suite.edit("첫값 분리", src, "extract", "add", "head", "firstByte",
                              "--fold-case", *GENERIC, data)
    assert result["change"]["captured"] == ["part"]
    assert report(suite.exe, dest/src.name, GENERIC, data)["root"]["payload"]["value"] == "384"
    for op in ("file.open_read", "file.byte_at", "file.read_chunk", "file.move_read", "task.start", "channel.send"):
        try:
            ordinary([op])
        except Refusal as exc:
            assert "E_EFFECT" in str(exc)
        else:
            raise AssertionError(op)


def errors(suite):
    home = suite.home
    src, data = home/"단계.omni", home/"한 조각.bin"
    data.write_bytes(b"xy")
    first = SIMPLE.replace("ok(prev+file.chunk_length(part))", 'err("stop")')
    last = SIMPLE.replace('ok("done")', 'err("stop")')
    src.write_bytes(first.encode())
    args = [src, "extract", "done", "반환", "helper", "--fold-case", *GENERIC, data]

    class WrongPhase(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory/app).write_bytes(last.encode())
            super().build(directory, image, app, lock)

    # Two real failures. The tag, payload, bytes read and chunk count are identical.
    old = report(suite.exe, src, GENERIC, data)
    alt = home/"완료실패.omni"
    alt.write_bytes(last.encode())
    new = report(suite.exe, alt, GENERIC, data)
    assert old["phase"] == "step" and dict(old, phase="finish") == new
    reject(suite, WrongPhase, args, "E_BEHAVIOR", "result.phase")
    # If the engine failed, there is no application result to compare.
    body = SIMPLE.replace("2-4 return ok(prev+file.chunk_length(part))",
                          "2-4 loop mode:times count:2000000\n2-4-1 const n value:1\n2-5 return ok(prev)")
    src.write_bytes(body.encode())
    suite.edit("자원 부족", *args, error="E_RESOURCE")


def main(exe):
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), exe)
        files(suite)
        chunks(suite)
        errors(suite)
        mixed(suite)
        media(suite)
        print("파일 구조 편집 · 두 앱의 입력 6건, 함수 분리와 모듈 이동, 오류 위치·단계·출력 차이와 변경 중 쓰기 거절")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
