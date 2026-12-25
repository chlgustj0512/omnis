"""Read-only transformation cases through real builds and the checked editor."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check_fold_refactor import reject
from check_refactor import ROOT, SHOP, Suite, digest, named, read, refactor, run
from check_source_keys import snapshot
from check_stream_bytes import APPS, ENTRIES, LIB, LOCK, SWAP, built, program, swap


def output(row, phase, status, expected):
    record = row["result"]
    assert (record["phase"], record["status"]) == (phase, status)
    plan = record["plan"]
    assert plan["outputBytes"] == len(expected)
    assert plan["outputSha256"] == sha256(expected).hexdigest()
    return plan


def audio(suite):
    home, exe = suite.home, suite.exe
    raw = bytes(range(256))*2 + b"\x00\xff\x80\x01"
    data, empty = home/"원본 소리.pcm", home/"빈.pcm"
    data.write_bytes(raw)
    empty.write_bytes(b"")
    src = home/SWAP.name
    src.write_bytes(SWAP.read_bytes())
    image = built(exe, src)
    inputs = [image, *ENTRIES, "--read-file", data]
    ordinary = json.loads(run(exe, "plan-stream", *inputs, "--arg", 3))
    before = {path: digest(path) for path in home.iterdir()}
    observed = json.loads(run(exe, "plan-stream", *inputs, "--review-stream", "--arg", 3))
    assert observed["plan"] == ordinary["plan"] and "ticket" not in observed
    for action in ("save-stream", "verify-stream"):
        run(exe, action, *inputs, "--out", home/"금지", "--expect", ordinary["ticket"],
            "--review-stream", "--arg", 3, error="E_ARGUMENT")
    run(exe, "plan-stream", *inputs, "--arg", 4, error="E_PARTIAL_FRAME")
    base = [src, "extract", "좌우교환", "너비", "표본너비"]
    case = ["--stream-case", *ENTRIES]
    good = [*base, *case, data, 3]
    args = [*good, *case, data, 4, *case, data, 0, *case, empty, 3, "--run-memory", "4MiB", "--usage"]
    preview = json.loads(run(*suite.tool, *args))
    assert data.name not in json.dumps(preview, ensure_ascii=False)
    assert before == {path: digest(path) for path in home.iterdir()}
    rows = preview["results"]
    assert len(rows) == 8
    for a, b in zip(rows[::2], rows[1::2]):
        assert dict(a, runLimitBytes=4194304) == b
    assert output(rows[0], "finish", "ok", swap(raw, 3))["chunks"] == 2
    assert output(rows[2], "finish", "err", swap(raw[:512], 4))["summary"] == "E_PARTIAL_FRAME"
    assert output(rows[4], "start", "err", b"")["summary"] == "E_SAMPLE_WIDTH"
    assert output(rows[6], "finish", "ok", b"")["chunks"] == 1
    expected = ["--expect", preview["basis"]]
    data.write_bytes(raw[::-1])
    suite.edit("달라진 파일", *args, *expected, error="E_STALE")
    data.write_bytes(raw)
    suite.edit("달라진 조건", *args[:-4], 2, *args[-3:], *expected, error="E_STALE")
    suite.edit("비용 증가", *good, "--no-growth", error="E_GROWTH")
    suite.edit("한도 부족", *good, "--run-memory", 1, error="E_RESOURCE")
    suite.edit("혼합", *good, "--case", "준비", 3, error="E_CASE")
    suite.edit("다른 앱", *base, "--app-stream-case", src.name, *ENTRIES, data, 3, error="--workspace")
    dest, report = suite.edit("안전한 분리", *args, *expected)
    assert report["results"] == rows and (dest/src.name).read_bytes() != src.read_bytes()
    assert not list(dest.rglob("*.pcm")) and all(digest(path) == h for path, h in before.items())

    class WrongBytes(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                # Same size and summary, two-byte samples instead of three.
                (directory/app).write_bytes(src.read_bytes().replace("값:이전.표본길이".encode(), "값:2".encode()))
            super().build(directory, image, app, lock)

    assert swap(raw, 2) != swap(raw, 3)
    reject(suite, WrongBytes, good, "E_BEHAVIOR", "result.plan.outputSha256")
    for key in ("callSha256", "inputSha256", "imageSha256", "sourcePathSha256", "outputSha256", "chunks"):
        class BadEvidence(refactor.Project):
            def run(self, *params, **kwargs):
                raw = super().run(*params, **kwargs)
                if params[0] == "plan-stream":
                    reply = json.loads(raw)
                    reply["plan"][key] = "invalid" if key == "outputSha256" else "0"*64
                    return json.dumps(reply)
                return raw
        reject(suite, BadEvidence, good, "E_FOLD_RESULT")


def heights(suite):
    entries = ["내보내기준비", "높이내보내기", "내보내기완료"]
    source, reader = APPS/"높이내보내기.omni", APPS/"지형.omni"
    flags = ["--source", reader, "--lock", LOCK, "--library", LIB]
    before = {p: digest(p) for p in (source, reader, LOCK, LIB)}
    cases = []
    good = b"P5 2 1 65535 \x00\xff\x80\x01"
    bad = b"xx" + bytes(1024)
    for name, value in (("정상", good), ("오류", bad), ("잘림", good[:-1])):
        path = suite.home/(name+".pgm")
        path.write_bytes(value)
        cases += ["--stream-case", *entries, path]
    _, report = suite.edit("지형 분리", source, "extract", "누적", "길이", "조각길이계산",
                           *flags, "--app-file", reader.name, *cases)
    first, second, short = report["results"]
    output(first, "finish", "ok", b"\xff\x00\x01\x80")
    error = output(second, "step", "err", b"")
    assert error["summary"].startswith("E_PGM_MAGIC ") and error["inputBytes"] == 512
    assert error["inputSha256"] == sha256(bad[:512]).hexdigest()
    assert second["inputSha256"] == sha256(bad).hexdigest()
    assert output(short, "finish", "err", b"\xff\x00")["summary"].startswith("E_MAP_SHORT ")

    # Follow a checked call from the app to its locked package, then select
    # the actual package declaration without passing an answer ID up front.
    caller = json.loads(run(*suite.tool, source, "explore", "누적", *flags))
    target, = [name for name in caller["calls"] if "::" in name]
    view = json.loads(run(*suite.tool, source, "explore", target, *flags, "--choices", "--callers",
                          "--seen", caller["seen"]))
    assert target == view["target"] == "바이트::정수읽기" and not view["executed"]
    assert (view["incoming"][0]["file"], view["incoming"][0]["caller"]) == (reader.name, "누적")
    old = read(LIB)
    assert view["id"] == named(old, "정수읽기")["id"] and view["revision"] == old["revision"]
    site, = [r for r in view["choices"] if r["captured"] == ["앞"] and r["kind"] == "const"]
    args = [source, "extract", target, site["selector"], "조각앞길이", *flags, *cases, "--seen", view["seen"]]
    preview = json.loads(run(*suite.tool, *args))
    dest, saved = suite.edit("연결 분리", *args, "--expect", preview["basis"])
    assert saved["results"] == preview["results"] == report["results"]
    assert set(saved["changed"]) == {LIB.name, LOCK.name} and saved["change"]["site"] == site["id"]
    new = read(dest/LIB.name)
    prior, after = ({n["id"]: n for n in d["nodes"]} for d in (old, new))
    assert prior.keys() < after.keys()
    assert [k for k in prior if prior[k] != after[k]] == [site["id"]]
    helper = named(new, "조각앞길이")
    assert helper["attributes"]["visibility"] == "package"
    assert after[site["id"]]["attributes"]["value"][:2] == ["call", helper["id"]]
    assert new["packageId"] == old["packageId"] and new["revision"] != old["revision"]
    assert saved["change"]["afterRevision"] == read(dest/LOCK.name)["imports"][0]["revision"] == new["revision"]
    assert all(digest(p) == h for p, h in before.items())
    assert all(digest(dest/p.name) == before[p] for p in (source, reader))
    keys = saved["change"]["inputKeys"]
    # The app documents are identical. Only the lock component of the key changes.
    documents, _ = snapshot([source, reader])
    assert keys == dict(before=f"v2.{documents}.{digest(LOCK)}", after=f"v2.{documents}.{digest(dest/LOCK.name)}")
    build = [suite.exe, "build", dest/source.name, suite.home/"판본.obc",
             *(dest/p.name if isinstance(p, Path) else p for p in flags), "--expect-inputs"]
    run(*build, keys["before"], error="E_INPUT_LOCK")
    assert not build[3].exists()
    run(*build, keys["after"])
    print("여러 원문 패키지 분리 · 지형 호출에서 선언까지 조회, 고정 ID와 두 원문 유지, 출력·변환 실패·마무리 실패 대조")


def table_stream(suite):
    # The table transformation emits a header first and customer groups only
    # at finish. A bad amount must keep the former and never emit the latter.
    app = ROOT/"선별고객.omapp"
    table, bad = suite.home/"승인.csv", suite.home/"오타.tsv"
    text = "고객,결제,금액\r\n9,승인,125\r\n3,승인,\r\n9,대기,\r\n9,승인,-17\r\n"
    table.write_bytes(text.encode())
    prefix = ("\ufeff" + text.replace(",", "\t") + '9\t"대기"\t"\r\n"\r\n'*320 + "9\t승인\t오타\r\n").encode()
    bad.write_bytes(prefix + b'"\xff')  # An unread, malformed tail in the final buffer.
    assert len(prefix) > 4096
    before = {p: digest(p) for p in (app, table, bad)}
    paid = '[검색::일치(열:"결제",내용:"승인")]'
    case = ["--table-stream-case", "선별시작", "선별처리", "선별완료"]
    edit = [app, "extract", "고객합산", "총액", "합산액"]
    args = [*edit, *case, "csv", table, paid, *case, "csv", table, "[]",
            *case, "tsv", bad, paid, "--run-memory", "64KiB", "--usage"]
    original = set(suite.home.iterdir())
    preview = json.loads(run(*suite.tool, *args))
    assert set(suite.home.iterdir()) == original
    header = "고객,합계,결제모름수,주문수,결제수,금액수\r\n".encode()
    expected = header + b"3,,0,1,1,0\r\n9,108,0,2,2,2\r\n"
    rows = preview["results"]
    assert [r.get("runLimitBytes") for r in rows] == [None, 65536]*3
    for i in (0, 1):
        done = output(rows[i], "finish", "ok", expected)
        assert done["separator"] == "csv" and done["summary"] == "2" and done["rows"] == 4
        empty = output(rows[2+i], "start", "err", b"")
        assert empty["summary"] == "E_QUERY_EMPTY" and empty["failure"]["record"] == 1
        partial = output(rows[4+i], "step", "err", header)
        assert partial["separator"] == "tsv" and partial["summary"] == "E_NUM_SYNTAX"
        assert partial["failure"] == dict(file="선별고객.omni", line=25, path="504-5", record=326)
        assert partial["inputBytes"] == len(prefix) and partial["inputSha256"] == sha256(prefix).hexdigest()
        assert rows[4+i]["inputSha256"] == before[bad]
    approved = ["--expect", preview["basis"]]
    bad.write_bytes(prefix + b'"\xfe')
    suite.edit("표 뒤쪽 변경", *args, *approved, error="E_STALE")
    bad.write_bytes(prefix + b'"\xff')
    suite.edit("표 구분자 변경", *edit, *case, "tsv", *args[len(edit)+len(case)+1:], *approved, error="E_STALE")
    dest = suite.home/"선별 사본"
    saved = json.loads(run(*suite.tool, *args, *approved, "--out", dest))
    assert saved["results"] == rows and saved["changed"] == ["examples/data/고객표.omni"]
    assert set(suite.home.iterdir()) == original | {dest} and not list(dest.rglob("*.csv"))
    assert all(digest(path) == h for path, h in before.items())
    print("표 변환 분리 · CSV 합계와 빈 조건, TSV 중간 실패 위치·미리 읽은 뒷부분·출력 지문, 64 KiB와 원본 보존")


def direct_table(suite):
    src, table = suite.home/"종료.omni", suite.home/"표.csv"
    # Keep physical line breaks and leave unrelated, unpinned statements alone.
    original = b"\xef\xbb\xbf" + """1 record Step
1-1 field state type:integer
1-2 field data type:text
2 function begin
2-1 input header type:list<text>
2-2 output result<Step,text>
2-3 return ok(Step(state:0,data:"H"))
3 function transform
3-1 input state type:integer
3-2 input row type:list<text>
3-3 output result<Step,text>
3-4 const next value:state+1
3-5 return ok(Step(state:next,data:"R"))
4 function finish
4-1 input state type:integer
4-2 output result<text,text>
4-3 return err("END")""".replace("\n", "\r\n").encode()
    src.write_bytes(original)
    table.write_bytes(b"x\r\n1\r\n2\r\n")
    args = [src, "extract", "transform", "next", "advance",
            "--table-stream-case", "begin", "transform", "finish", "csv", table]
    seen = json.loads(run(*suite.tool, src, "explore", "transform"))["seen"]
    dest, report = suite.edit("단독 변환", *args, "--seen", seen)
    assert list(dest.iterdir()) == [dest/src.name] and src.read_bytes() == original
    edited = (dest/src.name).read_bytes()
    before, after = original.split(b"state+1")
    assert edited.startswith(before + b"advance(state:state)" + after + b"\r\n")
    assert b"@id" not in edited and b"\n" not in edited.replace(b"\r\n", b"")
    row, = report["results"]
    failure = output(row, "finish", "err", b"HRR")
    assert failure["summary"] == "END"
    assert failure["failure"] == dict(file=src.name, path="4-3", line=17)

    class Moved(refactor.Project):
        def build(self, directory, image, app, lock):
            super().build(directory, image, app, lock)
            if directory == self.after:
                # Recompile an otherwise identical copy with the same basename.
                shifted = self.work/app
                shifted.write_bytes((directory/app).read_bytes().replace(b"4-3 return", b"\r\n4-3 return"))
                self.run("build", shifted, self.work/"moved.obc")
                (self.work/"moved.obc").replace(image)

    reject(suite, Moved, args, "E_BEHAVIOR", "종료.omni:17 [4-3]", "종료.omni:18 [4-3]")
    print("단독 표 변환 · 원문 보존, 마무리 실패와 출력 유지, 같은 오류가 다른 줄로 옮겨진 사본 거절")


def consumer(suite):
    work, other = suite.home/"연결", "변환.omni"
    shutil.copytree(SHOP, work)
    shutil.copyfile(work/"가게.lock", work/"변환.lock")
    source = program("list<unsigned<8>>", "[0,128,255]").replace("ok(0)", "ok(가격::차감(원가:10,할인:4))")
    (work/other).write_bytes(source.encode())
    data = suite.home/"두 조각.bin"
    data.write_bytes(bytes(513))
    _, report = suite.edit("공용 분리", work/"가게.omni", "extract", "가격::차감", "중간", "계산한값",
                           "--siblings", "--app-stream-case", other, "begin", "transform", "finish", data)
    output(report["consumers"][other][0], "finish", "ok", b"\0\x80\xff"*2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), parser.parse_args().exe.resolve(strict=True))
        audio(suite)
        heights(suite)
        consumer(suite)
        table_stream(suite)
        direct_table(suite)
        print("변환 구조 편집 · 소리·지형·연결 앱 출력 대조, 세 단계 실패 보존, 같은 길이·요약의 다른 바이트 거절")
