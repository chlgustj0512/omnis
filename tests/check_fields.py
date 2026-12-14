"""Check subsets by the identities and written order of arguments, not just arithmetic."""
import argparse
from itertools import combinations, permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, Suite, named, nodes, read, run, sub


NAMES = ("원가", "할인", "운송", "적립")
ORDERS = list(permutations(NAMES))


def all_orders(home, suite):
    src = home/"입력들.omni"
    lines = ["1 함수 계산", *(f"1-{i} 입력 {n} 종류:정수" for i, n in enumerate(NAMES, 1)),
             "1-5 출력 정수", "1-6 반환 원가 * 1000 + 할인 * 100 + 운송 * 10 + 적립"]
    cases = ["--case", "계산", 9, 8, 7, 6]
    expected = ["9876"]
    for i, order in enumerate(ORDERS, 2):
        values = {n: j for j, n in enumerate(order, 1)}
        expr = ",".join(f"{k}:{v}" for k, v in values.items())
        lines.extend([f"{i} 함수 사례{i}", f"{i}-1 출력 정수", f"{i}-2 반환 계산({expr})"])
        cases.extend(["--case", f"사례{i}"])
        expected.append("".join(str(values[k]) for k in NAMES))
    src.write_bytes(("\n".join(lines)+"\n").encode())
    package = home/"입력들.ons"
    run(suite.exe, "pack", package, src)
    initial = read(package)
    inputs = sub(initial, named(initial, "계산"))[:4]
    direct = forwarded = 0
    for size in range(2, 5):
        for selected in combinations(NAMES, size):
            # Choosing a set in a different order cannot reorder declarations or calls.
            dest, report = suite.edit("".join(selected), package, "bundle", "계산", "금액표",
                                      "--fields", *reversed(selected), *cases)
            doc = read(dest/package.name)
            index = nodes(doc)
            old, core = named(doc, "계산"), named(doc, "계산구현")
            assert sub(doc, old)[:4] == inputs and old["id"] == named(initial, "계산")["id"]
            assert nodes(initial).keys() <= index.keys()
            record, = (n for n in doc["nodes"] if n["kind"] == "record")
            assert [f["attributes"]["name"] for f in sub(doc, record)] == list(selected)
            assert report["change"]["separate"] == [n for n in NAMES if n not in selected]
            assert [r["value"] for r in report["results"]] == expected
            seen = saved = 0
            for i, order in enumerate(ORDERS, 2):
                site = sub(doc, named(doc, f"사례{i}"))[-1]
                call = site["attributes"]["value"]
                positions = sorted(order.index(n) for n in selected)
                contiguous = positions[-1] - positions[0] + 1 == size
                assert call[:2] == ["call", (core if contiguous else old)["id"]]
                assert (site["id"] in report["change"]["forwardedSites"]) != contiguous
                flat = []
                for key, value in call[2]:
                    if value[0] == "record":
                        assert value[1] == record["id"]
                        flat.extend(value[2])
                    else:
                        flat.append([key, value])
                assert [index[k]["attributes"]["name"] for k, _ in flat] == list(order)
                assert [int(v[1]) for _, v in flat] == [1, 2, 3, 4]
                seen += int(contiguous)
                saved += int(not contiguous)
            assert report["change"]["calls"] == seen and len(report["change"]["forwardedSites"]) == saved
            direct += seen
            forwarded += saved
    assert (direct, forwarded) == (144, 120)
    return direct, forwarded


def failures(home, suite):
    path = home/"순서.omni"
    path.write_bytes("""1 함수 합산
1-1 입력 처음 종류:정수
1-2 입력 중간 종류:정수
1-3 입력 끝값 종류:정수
1-4 출력 정수
1-5 반환 처음 + 중간 + 끝값

2 함수 거절
2-1 입력 이유 종류:글자
2-2 출력 결과<정수,글자>
2-3 반환 실패(이유)

3 함수 주함수
3-1 출력 결과<정수,글자>
3-2 반환 성공(합산(처음:1,중간:전파(거절("중간 실패")),끝값:전파(거절("끝 실패"))))

4 함수 거꾸로
4-1 출력 결과<정수,글자>
4-2 반환 성공(합산(중간:1,끝값:전파(거절("끝 실패")),처음:전파(거절("처음 실패"))))

5 함수 중첩
5-1 출력 정수
5-2 반환 합산(처음:합산(끝값:2,처음:1,중간:3),중간:4,끝값:5)
""".encode())
    args = [path, "bundle", "합산", "양끝", "--case", "주함수", "--case", "거꾸로", "--case", "중첩"]
    _, r = suite.edit("전파 순서", *args, "--fields", "처음", "끝값")
    assert [v["value"] for v in r["results"]] == ['실패("중간 실패")', '실패("끝 실패")', "15"]
    assert r["change"]["calls"] == len(r["change"]["forwardedSites"]) == 2
    for i, selected in enumerate([["중간"], ["처음", "처음"], ["끝값", "누락"]]):
        suite.edit(f"잘못된 입력{i}", *args, "--fields", *selected, error="E_FIELDS")
    suite.edit("검토 후 입력 변경", *args, "--fields", "중간", "끝값", "--expect", r["basis"], error="E_STALE")
    suite.edit("대상 혼동", *args, "--then", "bundle", "거절", "묶음값", "--fields", "처음", "중간",
               error="--fields")


def service(suite):
    app = ROOT/"examples/data/주문보상.omni"
    _, r = suite.edit("신청 양식", app, "extract", "신청", "나머지", "잔액계산",
                      "--then", "bundle", "신청", "신청양식", "--fields", "수량", "금액",
                      "--case", "주함수", "--case", "사례", 1, 3, "--case", "사례", 4, 3, "--case", "사례", 0, 3)
    assert [s["operation"] for s in r["steps"]] == ["extract", "bundle"]
    info = r["steps"][1]["change"]
    assert info["fields"] == ["금액", "수량"] and info["separate"] == ["번호", "한도"]
    assert info["calls"] == 1 and not info["forwardedSites"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="입력 선택 ") as tmp:
        home = Path(tmp)
        suite = Suite(home, parser.parse_args().exe.absolute())
        failures(home, suite)
        service(suite)
        direct, kept = all_orders(home, suite)
        print(f"일부 입력 묶기 통과 · 11가지 선택 × 24가지 순서, 바로 변경 {direct}곳, "
              f"기존 입구 경유 {kept}곳, 실행 전후 {suite.probes}쌍, 거절 {len(suite.denied)}건")


if __name__ == "__main__":
    main()
