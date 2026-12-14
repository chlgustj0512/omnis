"""Exercise the preview protocol without requiring a running model or writable project."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_refactor import DATA, ROOT, SHOP, Suite, digest, run
from refactor_assist import Refusal, Session, requested_name, wire

REQUEST = "총합을 구하는 반복을 ‘집계’ 함수로 분리해줘."


def reply(pick, detail=""):
    return wire(dict(pick=pick, detail=detail))


def denies(reason, action):
    try:
        action()
    except Refusal as err:
        assert reason in str(err)
    else:
        raise AssertionError(reason)


def protocol():
    for text in ["‘집계’ 함수로", "집계 함수로", "“집계”로 분리", "「집계」라는 함수로",
                 "새 이름: 집계", "a function called '집계'", "function named 집계"]:
        assert requested_name(normalize("NFD", text)) == "집계"
    assert requested_name("별도 함수로 분리", "집계") == "집계"
    for text in ["새 함수로 옮겨", "‘가’ 함수로 만들고 ‘나’ 함수로 분리", "‘2부’ 함수로"]:
        denies("E_NAME", lambda: requested_name(text))
    denies("E_NAME", lambda: requested_name(REQUEST, "다른이름"))
    s = Session(REQUEST)

    def no_call(_):
        raise AssertionError("response must not reach the compiler")

    for raw in ['{"pick":"list","detail":"","pick":"ask"}', '{"pick":"ask","detail":7}',
                '{"pick":"list","detail":"","name":"다른이름"}', reply("read 합계"), reply("block 합계 2-6")]:
        result = s.accept(raw, no_call)
    assert result["status"] == "budget" and all(e["result"] == "rejected" for e in s.events)
    denies("E_CLOSED", lambda: s.accept(reply("list"), no_call))
    s = Session(REQUEST)
    assert s.accept(reply("ask", "어느 쪽 합계인가요?"), no_call)["status"] == "ask"
    denies("E_CLOSED", lambda: s.accept(reply("list"), no_call))


def transcript(cmd, commands):
    p = subprocess.run([*cmd, "--stdio"], input=("\n".join(commands)+"\n").encode(),
                       capture_output=True, timeout=120)
    assert p.returncode == 0 and not p.stderr, (p.stdout[-200:], p.stderr)
    lines = [json.loads(line) for line in p.stdout.splitlines()]
    assert len(lines) == len(commands)+1
    return [frame["schema"]["properties"]["pick"]["enum"] for frame in lines[:-1]], lines[-1]


def standalone(t):
    src = t.home/"작업.omni"
    src.write_bytes((DATA/"04-구간.omni").read_bytes())
    before = digest(src)
    args = [*t.tool, src, "assist", REQUEST]
    choices, result = transcript(args, [
        reply("list"), reply("block 합계 2-6"), reply("read 합계"),
        reply("manual 합계", "1-3"), reply("block 합계 2-6")])
    assert choices[0] == ["list", "ask"] and "read 합계" in choices[1]
    assert "block 합계 2-6" not in choices[1] and "block 합계 2-6" in choices[3]
    assert "manual 검사" not in choices[3] and "manual 합계" in choices[3]
    assert result["status"] == "candidate" and result["span"] == "2-6"
    lines = result["review"]["source"].splitlines()
    assert len(lines) == result["report"]["change"]["statements"] == 12
    assert lines[0].startswith("2-6 반복") and all(s.startswith("2-6-") for s in lines[1:])
    assert result["name"] == result["report"]["change"]["helper"] == "집계"
    assert [e["dispatched"] for e in result["events"]] == [1, 0, 1, 0, 1]
    assert digest(src) == before and set(t.home.iterdir()) == {src}
    run(*args, "--stdio", "--out", t.home/"금지", error="미리보기")
    run(*args, "--stdio", "--new-name", "다른이름", error="E_NAME")
    run(*args, "--stdio", "--then", "move", "A", "B", error="미리보기")
    run(*args, "--local-model", "https://example.invalid", error="invalid choice")
    assert not (t.home/"금지").exists()

    _, manual = transcript([*t.tool, src, "assist", "두 대입만 옮겨", "--new-name", "쌍계산"], [
        reply("list"), reply("read 합계"), reply("manual 합계", "2-6-2..2-6-5-1-1"),
        reply("manual 합계", "2-6-4..2-6-3"), reply("manual 합계", "2-6-3..2-6-4")])
    assert manual["span"] == "2-6-3..2-6-4" and manual["report"]["change"]["assigned"] == ["누적", "건수"]
    assert [e["result"] for e in manual["events"]].count("rejected") == 2
    assert [s.split(" ")[0] for s in manual["review"]["source"].splitlines()] == ["2-6-3", "2-6-4"]
    _, mismatch = transcript([*t.tool, src, "assist", "건수와 누적 계산을 ‘집계’ 함수로 분리해줘"], [
        reply("list"), reply("read 검사"), reply("block 검사 1-3")])
    assert mismatch["target"] == "검사"
    assert mismatch["review"]["mentionsElsewhere"] == [{"target": "합계", "names": ["건수", "누적"]}]
    assert set(t.home.iterdir()) == {src} and digest(src) == before

    block = [src, "block", result["target"], result["span"], result["name"]]
    expected = ["--expect", result["report"]["basis"]]
    t.edit("이름을바꿈", *block[:-1], "변경", *expected, error="E_STALE")
    t.edit("범위를바꿈", *block[:-2], "2-6..2-7", "집계", *expected, error="E_STALE")
    target, saved = t.edit("직접저장", *block, *expected)
    assert saved["results"] == result["report"]["results"] and (target/src.name).is_file()
    assert before == digest(src)

    def invoke(argv):
        from refactor_assist import invoke_checked
        return invoke_checked([*t.tool, src], argv)
    session = Session(REQUEST)
    session.accept(reply("list"), invoke)
    session.accept(reply("read 합계"), invoke)
    src.write_bytes(src.read_bytes()+b"\n")
    denies("E_STALE", lambda: session.accept(reply("block 합계 2-6"), invoke))
    assert session.closed
    t.edit("원본을바꿈", *block, *expected, error="E_STALE")


def linked(t):
    before = {p: digest(p) for p in DATA.rglob("*") if p.is_file()}
    args = [*t.tool, SHOP/"가게.omni", "assist", "가격 쪽 계산 전체를 “가격기초” 함수로 옮겨줘",
            "--workspace", DATA, "--app-case", "정산/가게.omni", "차액", "99", "9"]
    menus, result = transcript(args, [reply("list"), reply("read 가격::차감"),
                                     reply("manual 별도::차감", "1-4"), reply("block 가격::차감 2-4..2-5")])
    assert {"read 가격::차감", "read 별도::차감"} <= set(menus[1])
    assert "manual 별도::차감" not in menus[2] and "manual 가격::차감" in menus[2]
    assert result["status"] == "candidate" and result["target"] == "가격::차감"
    assert result["report"]["consumers"]["정산/가게.omni"][0]["value"] == "90"
    assert all(digest(p) == value for p, value in before.items())


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), parser.parse_args().exe.resolve())
        protocol()
        standalone(suite)
        linked(suite)
        print("분리 제안 검사 통과 · 지정 이름, 미열람 함수 거절, 직접 범위, 판본과 요청 고정, 연결 앱 검산")
