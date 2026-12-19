"""Same verified image, explicit opt-in, independent result and allocation checks."""
import argparse
from copy import deepcopy
import json
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_refactor import ROOT, Suite, digest, run
from check_usage import AUDIO, WORLD, SOURCE, TYPED, command, expected
import refactor


def compare(exe, image, cases, reverse=False):
    key = digest(image)
    base = [exe, "run-many", image, "--expect", key, "--usage"]
    args = command(cases)
    results = {}
    for mode in ([True, False] if reverse else [False, True]):
        data = json.loads(run(*base, *(["--unbox-inputs"] if mode else []), *args))
        results[mode] = data
    ordinary, inline = results[False], results[True]
    a, b = ordinary.pop("usage"), inline.pop("usage")
    assert ordinary == inline and ordinary["imageSha256"] == key == digest(image)
    assert a["ticksPerSecond"] == b["ticksPerSecond"] > 0
    assert len(a["samples"]) == len(b["samples"]) == len(cases)
    for x, y in zip(a["samples"], b["samples"]):
        assert "unboxedInputs" not in x
        assert x["instructions"] == y["instructions"] >= y["unboxedInputs"] >= 0
        if not y["unboxedInputs"]:
            assert x["gcPeakBytes"] == y["gcPeakBytes"] and x["collections"] == y["collections"]
    return ordinary["results"], a, b


def boundaries(t):
    # A value bigger than a machine word is created inside the caller. The
    # callee must retain it through collections before reading it twice.
    source = t.home/"보존.omni"
    code = """1 묶음 거리
1-1 칸 내용 종류:정수
2 묶음 좌표
2-1 칸 가로 종류:정수
2-2 칸 세로 종류:정수
3 묶음 제목
3-1 칸 내용 종류:글자
4 함수 합치기
4-1 입력 앞 종류:거리
4-2 입력 뒤 종류:거리
4-3 입력 끝수 종류:정수
4-4 출력 정수
4-5 반환 앞.내용 * 100 + 뒤.내용 * 10 + 끝수
5 함수 보류
5-1 입력 표 종류:거리
5-2 입력 넘김 종류:정수
5-3 출력 거리
5-4 조건 값:넘김 > 0
5-4-1 참일때
5-4-1-1 반환 표
5-4-2 거짓일때
5-4-2-1 반환 거리(내용:표.내용)
6 함수 통째
6-1 입력 경로 종류:정수
6-2 출력 정수
6-3 반환 보류(표:거리(내용:41),넘김:경로).내용
7 함수 값읽기
7-1 입력 점 종류:좌표
7-2 입력 이름 종류:제목
7-3 출력 글자
7-4 조건 값:점.가로 > 0
7-4-1 참일때
7-4-1-1 반환 이름.내용
7-4-2 거짓일때
7-4-2-1 반환 "비었음"
8 함수 제외
8-1 출력 글자
8-2 반환 값읽기(점:좌표(가로:1,세로:2),이름:제목(내용:"유지"))
9 함수 오래
9-1 입력 원본 종류:거리
9-2 출력 정수
9-3 변수 번호 종류:정수 값:0
9-4 반복 방식:동안 조건값:(번호 < 35000)
9-4-1 상수 임시 값:거리(내용:번호 + 1)
9-4-2 바꾸기 대상:번호 값:임시.내용
9-5 반환 원본.내용 + 원본.내용 + 번호
10 함수 오래검사
10-1 입력 기초 종류:정수
10-2 출력 정수
10-3 반환 오래(원본:거리(내용:기초 * 기초 + 13))
11 함수 그대로
11-1 입력 자료 종류:거리
11-2 출력 거리
11-3 반환 묶음.복사(자료,내용:자료.내용 + 1)
12 함수 복사검사
12-1 출력 정수
12-2 반환 그대로(자료:거리(내용:6)).내용
13 함수 한쪽
13-1 입력 직접 종류:거리
13-2 입력 유지 종류:거리
13-3 출력 정수
13-4 반환 직접.내용 - 그대로(유지).내용
14 함수 앞쪽
14-1 출력 정수
14-2 반환 한쪽(직접:거리(내용:10),유지:거리(내용:3))
15 함수 뒤쪽
15-1 출력 정수
15-2 반환 한쪽(유지:거리(내용:3),직접:거리(내용:10))
16 함수 읽은제목
16-1 입력 이름 종류:제목
16-2 출력 글자
16-3 반환 이름.내용
17 함수 글자검사
17-1 출력 글자
17-2 반환 읽은제목(이름:제목(내용:"글자"))
"""
    cases = [["통째", "0"], ["통째", "1"], ["제외"], ["복사검사"], ["앞쪽"], ["뒤쪽"], ["글자검사"]]
    answers = [41, 41, "유지", 7, 6, 6, "글자"]
    # 제외 now elides the coordinate (two integers), never the text record.
    counts = [0, 0, 1, 0, 1, 1, 0]
    for i, order in enumerate(permutations(("앞:거리(내용:1)", "뒤:거리(내용:2)", "끝수:3")), 18):
        code += f"{i} 함수 순서{i}\n{i}-1 출력 정수\n{i}-2 반환 합치기({','.join(order)})\n"
        cases.append([f"순서{i}"])
        answers.append(123)
        counts.append(2)
    for n in (0, 2**130+9, -(2**257+7)):
        cases.append(["오래검사", str(n)])
        answers.append(2*(n*n+13)+35000)
        counts.append(1)
    source.write_bytes(code.encode())
    image = t.home/"보존.obc"
    run(t.exe, "build", source, image)
    rows, a, b = compare(t.exe, image, cases)
    assert [json.loads(r["value"]) for r in rows] == answers
    assert [r["unboxedInputs"] for r in b["samples"]] == counts
    assert all(s["collections"]>0 for u in (a, b) for s in u["samples"][-3:])
    cmd = [t.exe, "run-many", image, "--unbox-inputs"]
    assert json.loads(run(*cmd, *command(cases)))["results"] == rows
    run(*cmd, "--unbox-inputs", "--case", "제외", error="E_ARGUMENT")
    run(*cmd, "--case", "제외", "--case", "오래검사", error="E_ENTRY")
    run(*cmd[:-1], "--expect", "0"*64, "--unbox-inputs", "--case", "제외", error="E_EXPECT")
    return len(rows)


def scalar_records(t):
    source, image = t.home/"여러칸.omni", t.home/"여러칸.obc"
    code = """1 묶음 표본
1-1 칸 왼쪽 종류:정수
1-2 칸 오른쪽 종류:정수
1-3 칸 사용 종류:판정
1-4 칸 신호 종류:논리
2 함수 판독
2-1 입력 표 종류:표본
2-2 출력 정수
2-3 조건 값:표.사용
2-3-1 참일때
2-3-1-1 조건 값:표.신호
2-3-1-1-1 모름일때
2-3-1-1-1-1 반환 표.왼쪽*100+표.오른쪽
2-3-1-1-2 참일때
2-3-1-1-2-1 반환 1
2-3-1-1-3 거짓일때
2-3-1-1-3-1 반환 2
2-3-2 거짓일때
2-3-2-1 반환 3
3 함수 조립
3-1 입력 첫째 종류:정수
3-2 입력 둘째 종류:정수
3-3 출력 정수
3-4 반환 판독(표:표본(신호:논리.모름,오른쪽:둘째,사용:참,왼쪽:첫째))
4 함수 그대로
4-1 입력 표 종류:표본
4-2 입력 복사 종류:판정
4-3 출력 표본
4-4 조건 값:복사
4-4-1 참일때
4-4-1-1 반환 표
4-4-2 거짓일때
4-4-2-1 반환 표본(오른쪽:0,왼쪽:표.오른쪽,신호:논리.모름,사용:참)
5 함수 갈림
5-1 입력 복사 종류:판정
5-2 출력 정수
5-3 반환 그대로(표:표본(왼쪽:7,오른쪽:9,사용:거짓,신호:논리.모름),복사:복사).왼쪽
6 묶음 넓음
6-1 칸 가 종류:정수
6-2 칸 나 종류:정수
6-3 칸 다 종류:정수
6-4 칸 라 종류:정수
6-5 칸 마 종류:정수
7 함수 마지막
7-1 입력 표 종류:넓음
7-2 출력 정수
7-3 반환 표.마
8 함수 큰묶음
8-1 출력 정수
8-2 반환 마지막(표:넓음(가:1,나:2,다:3,라:4,마:5))
9 함수 둘읽기
9-1 입력 가 종류:표본
9-2 입력 나 종류:표본
9-3 출력 정수
9-4 반환 가.오른쪽*10+나.왼쪽
10 함수 바꿔전달
10-1 출력 정수
10-2 반환 둘읽기(나:표본(왼쪽:8,오른쪽:2,신호:논리.모름,사용:참),가:표본(왼쪽:5,오른쪽:3,신호:논리.모름,사용:거짓))
"""
    cases, answers, counts = [], [], []
    for n in (0, -1, (1<<63)-1, -(1<<63), (1<<64)-1, -(1<<64)+1, 1<<64, -(1<<127), 3**111):
        cases.append(["조립", str(n), str(-n)])
        answers.append(99*n)
        counts.append(int(abs(n)<1<<64))
    # Only one operand is too wide. In the first call it is evaluated last.
    for a, b in ((-(1<<130), 7), (-8, 1<<64)):
        cases.append(["조립", str(a), str(b)])
        answers.append(100*a+b)
        counts.append(0)
    for args, answer, skipped in [(["갈림", "true"], 7, 0), (["갈림", "false"], 9, 0),
                                  (["큰묶음"], 5, 0), (["바꿔전달"], 38, 2)]:
        cases.append(args)
        answers.append(answer)
        counts.append(skipped)
    for i, order in enumerate(permutations(("왼쪽:7","오른쪽:3","사용:참","신호:논리.모름")), 11):
        code += f"{i} 함수 확인{i}\n{i}-1 출력 정수\n{i}-2 반환 판독(표:표본({','.join(order)}))\n"
        cases.append([f"확인{i}"])
        answers.append(703)
        counts.append(1)
    for i, (use, state, answer) in enumerate((("참", "참", 1), ("참", "거짓", 2),
                                              ("거짓", "논리.모름", 3)), 35):
        code += (f"{i} 함수 분기{i}\n{i}-1 출력 정수\n{i}-2 상수 신호값 종류:논리 값:{state}\n"
                 f"{i}-3 반환 판독(표:표본(왼쪽:7,오른쪽:3,사용:{use},신호:신호값))\n")
        cases.append([f"분기{i}"])
        answers.append(answer)
        counts.append(1)
    source.write_bytes(code.encode())
    run(t.exe, "build", source, image)
    rows, _, trial = compare(t.exe, image, cases, reverse=True)
    assert [int(r["value"]) for r in rows] == answers
    actual = [s["unboxedInputs"] for s in trial["samples"]]
    assert actual == counts, [(args, a, b) for args, a, b in zip(cases, actual, counts) if a != b]
    return len(cases)


def edits(t):
    cases = ["--case", *AUDIO, "--case", *WORLD, "--case", "위치합", "32000", "2"]
    args = [SOURCE, *TYPED, *cases, "--unbox-inputs"]
    preview = json.loads(run(*t.tool, *args))
    dest, report = t.edit("포장 실험", *args, "--expect", preview["basis"])
    expected(report["results"])
    t.edit("조건 누락", *args[:-1], "--usage", "--expect", preview["basis"], error="E_STALE")
    t.edit("명령 증가", *args, "--no-growth", error="E_GROWTH")
    post = report["usage"]["after"][SOURCE.name]
    assert [r["unboxedInputs"] for r in post["samples"]] == [64, 1000, 32000]
    for old, x, y in zip(report["usage"]["before"][SOURCE.name]["samples"],
                         post["standard"]["samples"], post["samples"]):
        assert x["gcPeakBytes"] > y["gcPeakBytes"] == old["gcPeakBytes"]
        assert x["instructions"] == y["instructions"] > old["instructions"]
    assert post["standard"]["samples"][-1]["collections"] > post["samples"][-1]["collections"] == 0
    # The opt-in comparison must not hide increased costs in normal execution.
    modified = deepcopy(report)
    modified["usage"]["after"] = deepcopy(modified["usage"]["before"])
    modified["usage"]["after"][SOURCE.name]["standard"]["samples"][0]["gcPeakBytes"] += 1
    try:
        refactor.compare_usage(modified, strict=True)
    except refactor.Refusal as error:
        assert "E_GROWTH" in str(error) and "기본 실행 관리 메모리" in str(error)
    else:
        raise AssertionError("ordinary-path regression hidden by trial mode")
    image = t.home/"변경.obc"
    run(t.exe, "build", dest/SOURCE.name, image)
    assert digest(image) == post["imageSha256"]
    return image


def corrupt(t):
    # An optimized result with the same printed number but a different state
    # must not be accepted as a safe candidate.
    normal = refactor.Project.run
    def tampered(self, *args):
        data = normal(self, *args)
        if args[0] == "run-many" and "--unbox-inputs" in args and Path(args[1]).name == "after.obc":
            batch = json.loads(data)
            batch["results"][0]["state"] = "other"
            return json.dumps(batch).encode()
        return data
    out = t.home/"금지"
    argv = ["refactor", str(SOURCE), "value", "이동후", "속도=빠르기", "--unbox-inputs",
            "--out", str(out), "--exe", str(t.exe)]
    with patch("sys.argv", argv), patch.object(refactor.Project, "run", tampered):
        try:
            refactor.main(refactor.cli())
        except refactor.Refusal as error:
            assert "E_UNBOX" in str(error) and not out.exists()
        else:
            raise AssertionError("changed state accepted")


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="포장 생략 ") as folder:
        suite = Suite(Path(folder), parser.parse_args().exe.absolute())
        count = boundaries(suite) + scalar_records(suite)
        image = edits(suite)
        # Exercise the standalone Windows measuring path in a clean checkout.
        from profile_usage import stress_processes
        rows, _, _ = compare(suite.exe, image, [["위치합", "32000", "2"]])
        assert len(stress_processes(suite, image, rows, pairs=2)) == 4
        corrupt(suite)
        print(f"묶음 입력 전달 검사 통과 · {count}개 호출, 두 단계 편집과 상태 변조 차단")
