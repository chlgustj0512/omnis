"""Exercise checked edits against the two real task runtimes."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check_refactor import ROOT, SHOP, Refusal, Suite, digest, refactor, run
from check_fold_refactor import reject
from check_task_turns import EXPECTED, program, transfer
from check_workspace import tree
from source_fixture import pin
from test_channels import TX, call, fn, match
from test_tasks import COMBINED
from refactor_tasks import review
from refactor_trace import capture


def two_senders(mode="direct", left=37, right=37, first="left", second="right", target="senderA"):
    def sender(index, name, number):
        return fn(index, name, [("outbox", TX)], "result<boolean,channel.error>", [
            f"return channel.send(outbox,unsigned<8>.of({number}))"])
    def spawn(name, dest, handle, rest):
        return match(f"task.start({name}(outbox:channel.sender({dest})))", ["return ok(-1)"], rest, handle)
    end = ["const x value:propagate(channel.receive(left))",
           "const y value:propagate(channel.receive(right))",
           "return ok(base+integer.widen(x)+integer.widen(y))"]
    return (sender(1, "senderA", left) + sender(2, "senderB", right)
            + fn(3, "main", [("start", "integer")], "result<integer,channel.error>", [
                "const base value:start+1",
                f"const left value:propagate(channel.{mode}<unsigned<8>>())",
                f"const right value:propagate(channel.{mode}<unsigned<8>>())",
                spawn(target, first, "a", [spawn("senderB", second, "b", end)])])
            + fn(4, "relayA", [("outbox", TX)], "result<boolean,channel.error>", [
                "return senderA(outbox:outbox)"]))


def chain(size):
    helpers = []
    for k in range(1, size+1):
        body = "ok(41)" if k == size else f"stage{k+1}()"
        helpers.append(fn(k, f"stage{k}", [], "result<integer,text>", [f"return {body}"]))
    return "".join(helpers) + fn(size+1, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
        "const h value:propagate(task.start(stage1()))", "return ok(task.wait(h))"])


def audit(exe, image, *args):
    return [json.loads(s) for s in run(exe, "audit-tasks", image, "--review", *args).splitlines() if s]


def frames(suite):
    exe, home = suite.exe, suite.home
    stopped = "성공(실패(작업중단(자원중단)))"
    for n in (1, 2, 7, 63, 64, 65):
        src, pkg, image = program(exe, home, "깊이"+str(n), chain(n))
        rows = audit(exe, image, "main")
        assert [r["frameLimit"] for r in rows if r["event"] == "admit"] == [min(n, 64)]
        expected = "성공(성공(41))" if n <= 64 else stopped
        assert rows[-1]["value"] == expected
        for source in (src, pkg, image):
            assert run(exe, "run", source, "main", "--task-quantum", "1") == expected

    # Each deferred cleanup, nested task and recursive call has its own
    # descriptor budget. Do not follow IR_START as a synchronous call.
    for index, body in enumerate((
        fn(1, "recur", [], "result<integer,text>", ["return recur()"]),
        fn(1, "recur", [], "result<integer,text>", ["return next0()"])
        + fn(2, "next0", [], "result<integer,text>", ["return recur()"]))):
        body += fn(3, "main", [], COMBINED, [
            "const h value:propagate(task.start(recur()))", "return ok(task.wait(h))"])
        _, _, image = program(exe, home, "재귀"+str(index), body)
        rows = audit(exe, image, "main")
        assert next(r["frameLimit"] for r in rows if r["event"] == "admit") == 64
        assert rows[-1]["value"] == stopped

    branch = fn(1, "outer0", [("flag", "boolean")], "result<integer,text>", [
        "조건 값:flag\n@-1 참일때\n@-1-1 return inner0()\n@-2 거짓일때",
        "return ok(11)"])
    branch += fn(2, "inner0", [], "result<integer,text>", ["return ok(12)"])
    branch += fn(3, "main", [("flag", "boolean")], COMBINED, [
        "const h value:propagate(task.start(outer0(flag:flag)))", "return ok(task.wait(h))"])
    _, _, image = program(exe, home, "서로다른깊이", branch)
    for flag, number in [("false", 11), ("true", 12)]:
        rows = audit(exe, image, "main", "--arg", flag)
        assert next(r["frameLimit"] for r in rows if r["event"] == "admit") == 2
        assert rows[-1]["value"] == f"성공(성공({number}))"


def demos(suite):
    for title, app, name, target, helper, value, task_count, deliveries in [
        ("요리", "tasks/저녁준비", "요리", "부대찌개", "마무리", "성공(성공(13))", 2, 0),
        ("게임", "tasks/게임입력전달", "입력보내기", "시작점", "초기위치",
         "성공(입력표본(위치: 좌표(가로: -12, 세로: 34), 누름: 모름, 압력: 없음))", 1, 1),
        ("음향", "systems/스테레오전달", "내보내기", "변경", "오른쪽수정", "성공(참)", 1, 2)]:
        src = ROOT/("examples/"+app+".omni")
        original = digest(src)
        params = [src, "extract", name, target, helper, "--task-case", "주함수", "--usage"]
        dest, saved = suite.edit(title, *params)
        assert original == digest(src)
        assert [r["quantum"] for r in saved["results"]] == [32, 1]
        for result in saved["results"]:
            trace = result["tasks"]
            assert result["value"] == value and trace["workers"] == task_count
            assert trace["sent"] == trace["delivered"] == deliveries
        image = suite.home/(title+".obc")
        run(suite.exe, "build", dest/src.name, image)
        rows = audit(suite.exe, image, "주함수")
        assert all(r.get("id") for r in rows if r["event"] == "site")
        admissions = [r for r in rows if r["event"] == "admit"]
        assert [r["frameLimit"] for r in admissions] == ([1, 1] if title == "요리" else [2])
        assert rows[-1]["value"] == run(suite.exe, "run", image, "주함수") == value
        before, after = [saved["usage"][stage][src.name]["samples"] for stage in ("before", "after")]
        assert all(0 < b["instructions"] < a["instructions"] and
                   0 < b["gcPeakBytes"] <= a["gcPeakBytes"] for b, a in zip(before, after))
        if title == "게임":
            output = run(*(part for part in suite.tool if part != "--json"), *params)
            assert output.count("작업 기록 일치") == 2 and "수신과 회수 1건" in output
            suite.edit("성장", *params, "--no-growth", error="E_GROWTH")
            suite.edit("효과", src, "extract", name, "반환", "보내기", "--task-case", "주함수", error="E_EFFECT")
            _, denied = suite.edit("한도", *params, "--channel-bytes", "0")
            assert all(r["tasks"]["workers"] == 0 and "no_space" in r["value"] for r in denied["results"])


def guided(suite):
    src = ROOT/"examples/tasks/저녁준비.omni"
    original = digest(src)
    args = [*suite.tool, src, "guide", "부대찌개를 「마무리」 함수로 분리해줘.", "--task-case", "주함수"]
    menu = json.loads(run(*args))
    choice, = menu["choices"]
    assert choice["target"] == "요리" and choice["outputs"] == ["부대찌개"]
    args += ["--pick", choice["pick"]]
    run(*args, "--task-quantum", "7", error="E_STALE")
    candidate = json.loads(run(*args))
    assert candidate["status"] == "candidate"
    dest = suite.home/"저녁 안내"
    saved = json.loads(run(*args, "--expect", candidate["report"]["basis"], "--out", dest))
    assert saved["status"] == "saved" and digest(src) == original
    assert saved["report"]["change"]["captured"] == ["라면"]
    assert [r["value"] for r in saved["report"]["results"]] == ["성공(성공(13))"]*2
    assert run(suite.exe, "run", dest/src.name) == "성공(성공(13))"
    game = ROOT/"examples/tasks/게임입력전달.omni"
    _, pair = suite.edit("연속 계산", game, "block", "입력보내기", "3-3..3-4", "준비", "--task-case", "주함수")
    assert pair["change"]["statements"] == 2 and pair["change"]["outputs"] == ["표본"]
    assert [r["tasks"]["delivered"] for r in pair["results"]] == [1, 1]
    suite.edit("직접 대기", src, "block", "요리", "라면", "대기", "--task-case", "주함수", error="E_EFFECT")

    # The same value, but the helper would perform another wait via a call.
    indirect = suite.home/"숨은대기.omni"
    body = src.read_text("utf8").replace("라면 + 1", "again(ticket0:라면표)")
    body += fn(4, "again", [("ticket0", "task<integer,text>")], "integer", [
        match("task.wait(ticket0)", ["return -1"], ["return v+1"])])
    indirect.write_bytes(body.encode())
    assert run(suite.exe, "run", indirect) == "성공(성공(13))"
    hidden = [*suite.tool, indirect, "guide", "부대찌개를 「마무리」 함수로 분리해줘.", "--task-case", "주함수"]
    selected, = json.loads(run(*hidden))["choices"]
    run(*hidden, "--pick", selected["pick"], error="E_EFFECT")
    for action in ("block", "extract"):
        suite.edit(action+" 대기", indirect, action, "요리", "부대찌개", "다시", "--task-case", "주함수",
                   error="E_EFFECT")


def adversarial(suite):
    # All candidates retain the exact same node IDs and the same success
    # value 80. No ID mismatch or failed compilation can explain a refusal.
    home, exe = suite.home, suite.exe
    op = ["extract", "main", "base", "adjust", "--task-case", "main", "5"]
    for mode in ("direct", "open"):
        def source(**options):
            return pin(two_senders(mode, **options), "review/"+mode, 0, True).encode()
        src = home/(mode+".omni")
        src.write_bytes(source())
        normal = home/(mode+".obc")
        run(exe, "build", src, normal)
        assert run(exe, "run", normal, "main", "--arg", "5") == "성공(80)"
        original = audit(exe, normal, "main", "--arg", "5")
        sent = [r for r in original if r.get("operation") == "send"]
        assert len(sent) == 2 and all(r["sent"]["type"] == "unsigned<8>" for r in sent)
        if mode == "direct":
            assert all(r["sent"] == r["received"] and "receiveSite" in r for r in sent)
        else:
            assert len([r for r in original if r.get("operation") == "receive"]) == 2
        for number, (opts, field) in enumerate([
            (dict(first="right", second="left"), "messagesSha256"),
            (dict(left=38, right=36), "messagesSha256"),
            (dict(target="relayA"), "historySha256")]):
            wrong = home/f"{mode}{number}.omni"
            wrong.write_bytes(source(**opts))
            candidate = wrong.with_suffix(".obc")
            run(exe, "build", wrong, candidate)
            assert run(exe, "run", candidate, "main", "--arg", "5") == "성공(80)"

            class Wrong(refactor.Project):
                def build(self, directory, image, app, lock):
                    if directory == self.after:
                        (directory/app).write_bytes(wrong.read_bytes())
                    super().build(directory, image, app, lock)

            reject(suite, Wrong, [src, *op], "E_TASK_CHANGE", field, "32명령")
            assert src.read_bytes() == source()

        preview = json.loads(run(*suite.tool, src, *op))
        expected = ["--expect", preview["basis"]]
        suite.edit("인자", src, *op[:-1], "7", *expected, error="E_STALE")
        suite.edit("간격", src, *op, "--task-quantum", "7", *expected, error="E_STALE")
        suite.edit("공간", src, *op, "--channel-bytes", "5", *expected, error="E_STALE")
        suite.edit("혼용", src, *op, "--case", "main", "5", error="E_CASE")
        suite.edit("간격범위", src, *op, "--task-quantum", "0", error="E_CASE")

        def parse(rows):
            encoded = b"\n".join(json.dumps(r).encode() for r in rows)
            return review(encoded, digest(normal), "main", ["5"], 32, 134217728, False)[1]

        assert preview["results"][0]["tasks"] == parse(original)
        # Remove steps, forge the image binding or falsify one delivered value.
        for kind in ("connection", "capture", "received", "finish", "site"):
            rows = json.loads(json.dumps(original))
            if kind == "received":
                next(r for r in rows if "received" in r)["received"]["dataSha256"] = "0"*64
            elif kind == "capture":
                rows[0]["artifactSha256"] = "0"*64
            else:
                rows.remove(next(r for r in rows if r["event"] == kind))
            try:
                parse(rows)
            except Refusal as exc:
                assert "E_TASK_RESULT" in str(exc), exc
            else:
                raise AssertionError(kind)


def mixed(suite):
    w = suite.home/"연결"
    shutil.copytree(SHOP, w)
    shutil.copyfile(w/"가게.lock", w/"저녁.lock")
    body = (ROOT/"examples/tasks/저녁준비.omni").read_text("utf8").replace(
        "라면 + 1", "가격::차감(원가:라면,할인:1)")
    (w/"저녁.omni").write_bytes(body.encode())
    before = tree(w)
    args = [*suite.tool, w/"가게.omni", "extract", "가격::차감", "중간", "기초",
            "--workspace", w, "--app-task-case", "저녁.omni", "주함수", "--usage"]
    run(*args, "--app-case", "저녁.omni", "주함수", error="E_CASE")
    dest = suite.home/"연결사본"
    result = json.loads(run(*args, "--out", dest))
    assert result["results"][0]["value"] == "[24, 6, 6]"
    assert [r["value"] for r in result["consumers"]["저녁.omni"]] == ["성공(성공(11))"]*2
    assert tree(w) == before and tree(dest) == result["after"]
    guide = [*suite.tool, w/"가게.omni", "guide", "중간을 「기초」 함수로 분리해줘.", "--workspace", w,
             "--app-task-case", "저녁.omni", "주함수"]
    menu = json.loads(run(*guide))
    row = next(r for r in menu["choices"] if r["target"] == "가격::차감")
    checked = json.loads(run(*guide, "--pick", row["pick"]))
    assert [r["value"] for r in checked["report"]["consumers"]["저녁.omni"]] == ["성공(성공(11))"]*2
    assert tree(w) == before


def cancellation(suite):
    for direct in (True, False):
        name = "직접" if direct else "보관"
        _, pkg, image = program(suite.exe, suite.home, name, transfer(direct))
        _, saved = suite.edit(name+"사본", pkg, "extract", "count0", "total", "초기합",
                              "--then", "extract", "count0", "k", "첫순번",
                              "--task-case", "main", "--task-quantum", "7", "--task-quantum", "1", "--usage")
        assert len(saved["steps"]) == 2
        results = saved["results"]
        assert [r["quantum"] for r in results] == [32, 7, 1]
        for r in results:
            trace = r["tasks"]
            assert r["value"] == EXPECTED and trace["sent"] == trace["delivered"] == 2
            assert trace["outcomes"]["cancelled"] == 1
        assert any(r.get("operation") == ("send" if direct else "recover")
                   for r in audit(suite.exe, image, "main"))
        for flags in (["--review", "main", "--read-file", pkg], ["--usage", "--review", "main"],
                      ["--review", "main", "--task-quantum", "0"], ["--review", "main", "--chunk-bytes", "4"]):
            run(suite.exe, "audit-tasks", image, *flags, error="E_ARGUMENT")


def siblings():
    leaf = fn(1, "small", [], "result<integer,text>", ["return ok(6)"])
    parent = fn(2, "nested", [], "result<integer,text>", [
        match("task.start(small())", ['return err("fail")'], [
            match("task.wait(h0)", ['return err("wait")'], ["return ok(v)"])], "h0")])
    main = fn(3, "main", [], "result<integer,task.start_error>", [
        "const a value:propagate(task.start(nested()))",
        "const delay0 value:2+3",
        "const b value:propagate(task.start(small()))",
        match("task.wait(a)", ["return ok(-1)"], [
            match("task.wait(b)", ["return ok(-2)"], ["return ok(x+y+delay0)"], "y")], "x")])
    return leaf + parent + main


def ordering(suite):
    src, _, image = program(suite.exe, suite.home, "겹침", siblings())
    records = []
    for quantum, order in ((1, [0, 1, 0]), (32, [0, 0, 1])):
        rows = audit(suite.exe, image, "main", "--task-quantum", str(quantum))
        assert [r["actor"] for r in rows if r["event"] == "admit"] == order
        assert [r["frameLimit"] for r in rows if r["event"] == "admit"] == [1]*3
        encoded = b"\n".join(json.dumps(r).encode() for r in rows)
        records.append(review(encoded, digest(image), "main", [], quantum, 134217728, False)[1])
    assert records[0] == records[1]
    _, saved = suite.edit("겹침 사본", src, "extract", "main", "delay0", "calc", "--task-case", "main")
    assert all(row["tasks"] == records[0] and row["value"] == "성공(17)" for row in saved["results"])


def lifetimes(suite):
    for name, workers, expected in (
        ("tasks/정리순서", 3, '성공(있음([정리문제(3, 실행실패("나중에 받은 자원")), 정리문제(2, 실행실패("먼저 받은 자원"))]))'),
        ("systems/작업표공유", 3, "성공(성공(2502500))"),
        ("systems/문제기록재사용", 1200, "성공(600)"),
        ("systems/목록응답", 1, "성공([255, 0, 3, 8])"),
        ("systems/작업재사용", 256, "성공(62570)")):
        source = (ROOT/("examples/"+name+".omni")).read_text("utf8")
        _, _, image = program(suite.exe, suite.home, Path(name).name, source)
        raw = run(suite.exe, "audit-tasks", image, "--review", "주함수")
        end, trace = review(raw.encode(), digest(image), "주함수", [], 32, 134217728, False)
        assert trace["workers"] == workers and end["value"] == run(suite.exe, "run", image, "주함수") == expected
    # Bound the entire report, including implicit links. A cut-off review
    # must never be accepted as a successful comparison.
    src = fn(1, "main", [], "result<integer,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        "loop mode:times count:18000\n@-1 const sender0 value:channel.sender(rx)",
        "return ok(0)"])
    _, _, image = program(suite.exe, suite.home, "기록한도", src)
    assert run(suite.exe, "run", image, "main") == "성공(0)"
    partial = call(suite.exe, "audit-tasks", image, "--review", "main", error="E_TASK_REVIEW")
    assert b'"event":"result"' not in partial
    # Explicit streaming also covers channel-only programs with many implicit links.
    stream = capture([suite.exe, "audit-tasks", image, "--review", "--stream", "main"])
    end, trace = review(stream, digest(image), "main", [], 32, 134217728, False)
    assert end["reviewEvents"] > 32768 and end["value"] == "성공(0)" and trace["channels"] == 1


def main(exe):
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), exe)
        frames(suite)
        demos(suite)
        guided(suite)
        adversarial(suite)
        cancellation(suite)
        mixed(suite)
        ordering(suite)
        lifetimes(suite)
        print("작업 구조 편집 · 직접·보관 전달 오답 6건 차단, 게임·음향·요리·취소·연결 앱, 호출 예약 1~64단계와 재귀 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
