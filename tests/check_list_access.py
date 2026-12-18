"""Exercise logical list reads, shared prefixes and aliases on each storage path."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from entry_budget import obc_entry
from check_refactor import digest, run


SOURCE = """1 함수 번호
1-1 입력 개수 종류:정수
1-2 출력 목록<정수>
1-3 변수 값들 종류:목록<정수> 값:[]
1-4 변수 번호값 종류:정수 값:0
1-5 반복 방식:정해진횟수 횟수:개수
1-5-1 바꾸기 대상:값들 값:목록.추가(값들,번호값)
1-5-2 바꾸기 대상:번호값 값:번호값 + 1
1-6 반환 값들

2 함수 합산
2-1 출력 정수
2-2 변수 합계 종류:정수 값:0
2-3 반복 방식:각각 모음:번호(2049) 이름:원소
2-3-1 바꾸기 대상:합계 값:합계 + 원소
2-4 반환 합계

3 함수 저장
3-1 출력 결과<정수,글자>
3-2 반환 실패("가득 참")

4 함수 전달
4-1 입력 표들 종류:목록<작업<정수,글자>>
4-2 출력 정수
4-3 반환 목록.길이(표들)

5 함수 주함수
5-1 출력 결과<정수,작업.시작실패>
5-2 상수 표 값:전파(작업.시작(저장()))
5-3 변수 표들 종류:목록<작업<정수,글자>> 값:[]
5-4 반복 방식:정해진횟수 횟수:1025
5-4-1 바꾸기 대상:표들 값:목록.추가(표들,표)
5-5 반환 성공(전달(표들))

6 함수 넓힘
6-1 출력 목록<목록<정수>>
6-2 상수 원본 값:번호(2049)
6-3 상수 확장 값:목록.추가(원본,4294967297)
6-4 반환 [확장,목록.추가(원본,-2147483649),원본]

7 함수 유지
7-1 출력 정수
7-2 상수 보관 값:넓힘()
7-3 변수 누적 종류:정수 값:0
7-4 반복 방식:정해진횟수 횟수:24
7-4-1 바꾸기 대상:누적 값:누적 + 목록.길이(번호(1025))
7-5 반복 방식:각각 모음:보관 이름:행
7-5-1 반복 방식:각각 모음:행 이름:원소
7-5-1-1 바꾸기 대상:누적 값:누적 + 원소
7-6 반환 누적
"""


def check(root, exe, base, peers):
    source = root / "전달.omni"
    source.write_bytes(SOURCE.encode())
    seed = base / "seed.exe"
    runners = [seed, base / "omnis.exe", exe, *peers]
    image = root / "0.obc"
    for i, runner in enumerate(runners):
        target = root / f"{i}.obc"
        run(runner, "build", source, target)
        reference = obc_entry(image.read_bytes(), 21, 21 if i < 2 else 0)
        assert target.read_bytes() == reference, runner

    values = list(range(2049))
    extended = [values + [4294967297], values + [-2147483649], values]
    total = sum(map(sum, extended)) + 24 * 1025
    traces = []
    for runner in runners:
        for n in (255, 256, 257, 1023, 1024, 1025, 2048, 2049):
            assert json.loads(run(runner, "run", image, "번호", "--arg", n)) == values[:n], (runner, n)
        assert int(run(runner, "run", image, "합산")) == sum(values)
        assert json.loads(run(runner, "run", image, "넓힘")) == extended
        assert int(run(runner, "run", image, "유지")) == total

        trace = subprocess.run([runner, "audit-tasks", image, "--events", "--responsibility"],
                               check=True, capture_output=True, timeout=60)
        assert not trace.stderr
        traces.append(trace.stdout)
        assert traces[-1] == traces[0], runner
        strict = subprocess.run([runner, "audit-tasks", image, "--require-read"],
                                capture_output=True, timeout=60)
        assert strict.returncode == 3 and not strict.stderr, runner
        refusal = json.loads(strict.stdout)
        assert refusal["requireRead"] and not refusal["allTicketErrorsRead"]
        assert refusal["unreadRootByCause"]["failed"] == 1

    rows = [json.loads(line) for line in traces[0].splitlines() if line.strip()]
    assert rows[0]["artifactSha256"] == digest(image)
    passed = [r for r in rows if r["event"] == "pass"]
    assert [(r["kind"], r["ticket"], r["slot"], r["path"]) for r in passed] == [
        ("call", 1, 0, [i]) for i in range(1025)]
    end = rows[-1]
    assert end["passesComplete"] and end["passes"] == 1025 and end["value"] == "성공(1025)"
    assert end["unreadFailures"] == end["byCause"]["failed"] == end["started"] == 1

    # Only the standalone seed exposes these selectors. Compare to actual values,
    # including a narrow prefix that must survive widening both of its branches.
    tree = json.loads(run(seed, "result-tree", image, "넓힘"))["root"]
    for i, row in enumerate(extended, 1):
        assert tree["list"][i - 1]["list"] == [{"type": "integer", "value": str(x)} for x in row]
        item = json.loads(run(seed, "result-at", image, "넓힘", "--member", i, "--member", len(row)))
        assert item["type"] == "integer" and int(item["value"]) == row[-1]
    assert int(run(exe, "--run-memory", "1MiB", "run", image, "유지")) == total
    print(f"목록 접근 · 실행 경로 {len(runners)}개 · 작업표 1,025곳과 미확인 실패 1건 · 이력 {len(traces[0])}바이트 일치")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--peer", type=Path, action="append", default=[], help="additional local compiler to compare")
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        check(Path(folder), args.exe, args.base, args.peer)
