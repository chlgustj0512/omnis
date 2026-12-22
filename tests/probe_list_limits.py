"""Reproduce non-monotone run limits independently of the default build checks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_aligned_streams import APP, FLAGS, MAP, SOUND, grants, samples
from check_output_budget import budget_run
from check_refactor import run


# Keep the first list live while growing a second one. An earlier collection
# can make the first list claim space that the second one needs.
TWO_LISTS = """1 함수 검사
1-1 입력 하나 종류:정수
1-2 입력 둘 종류:정수
1-3 출력 결과<정수,글자>
1-4 변수 앞 종류:목록<무부호정수<8>> 값:[]
1-5 반복 방식:정해진횟수 횟수:하나
1-5-1 바꾸기 대상:앞 값:목록.추가(앞,전파(무부호정수<8>.담기(7)))
1-6 변수 뒤 종류:목록<무부호정수<8>> 값:[]
1-7 반복 방식:정해진횟수 횟수:둘
1-7-1 바꾸기 대상:뒤 값:목록.추가(뒤,전파(무부호정수<8>.담기(9)))
1-8 반환 성공(목록.길이(앞)*10000+목록.길이(뒤))
"""


def sweep(exe, label, command, correct, known):
    # known is a successful budget on b82f27d, not a presumed minimum.
    # Reject both a later failure and a candidate that only fails earlier cases.
    previous, first, lost = False, None, []
    for kib in range(8, known + 21):
        result = budget_run(exe, kib * 1024, *command)
        if result is not None:
            assert correct(result), (label, kib, result)
            if first is None:
                first = kib
        elif previous:
            lost.append((kib - 1, kib))
        previous = result is not None
    print(f"{label} · 기준 성공 {known}KiB · 구간 첫 성공 {first} · 성공→중단 {lost}", flush=True)
    return first is not None and first <= known and not lost


def probe(exe, home):
    image = home/"표본결합.obc"
    run(exe, "build", APP, image, *FLAGS)
    sources = [home/"a.bin", home/"b.bin"]
    ok = True
    # Same widths as check_aligned_streams.applications, in increasing order.
    for entries, start, budgets in [(SOUND, 2, (76, 94, 77)),
                                   (MAP, 1, (153, 115, 109, 105, 102, 102, 102))]:
        for width, known in enumerate(budgets, start):
            a, b, expected = samples(width, entries == SOUND)
            for path, data in zip(sources, [a, b], strict=True):
                path.write_bytes(data)
            cmd = ["plan-stream", image, *entries, *grants(sources), "--arg", width]
            digest = sha256(expected).hexdigest()

            def matches(raw):
                plan = json.loads(raw)["plan"]
                return plan["outputBytes"] == len(expected) and plan["outputSha256"] == digest

            ok &= sweep(exe, f"{entries[0]} {width}바이트", cmd, matches, known)
            assert [p.read_bytes() for p in sources] == [a, b]

    source, image = home/"목록.omni", home/"목록.obc"
    source.write_bytes(TWO_LISTS.encode())
    run(exe, "build", source, image)
    for a, b, known in [(257, 0, 46), (300, 160, 59), (513, 257, 112)]:
        cmd = ["run", image, "검사", "--arg", a, "--arg", b]
        ok &= sweep(exe, f"목록 {a}+{b}", cmd, lambda s: s == f"성공({a*10000+b})", known)
    return ok


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        if not probe(args.exe.resolve(strict=True), Path(tmp)):
            raise SystemExit("E_LIST_LIMIT 한도 증가 뒤 중단되거나 기존 성공을 잃었습니다.")
