"""Cross-check source spans, state keys and word restoration through actual compilers."""
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from check_list_access import SOURCE
from entry_budget import obc_hash, rule_hash, rule_stage
from check_refactor import ROOT, digest, run

# Historical selector pinned by src/rom/구성검사.omni.
SELECTOR = "d0462dbb187b49681dc91bd820b3fdde9f0d7a9a3f4b767885ca443c208b4a85"

# Same-length outputs differ only in the last cell of the last input.
# Include the switch to narrow integer storage and a subsequent page boundary.
SIZES = [0, 254, 255, 256, 1022, 1023, 1024, 2047, 2048]
LISTS = SOURCE.split("2 함수 합산")[0] + """2 함수 같은값
2-1 입력 n 종류:정수
2-2 출력 목록<정수>
2-3 반환 번호(n + 1)

3 함수 덧붙임
3-1 입력 n 종류:정수
3-2 출력 목록<정수>
3-3 반환 목록.추가(번호(n),n)

4 함수 마지막
4-1 입력 n 종류:정수
4-2 출력 목록<정수>
4-3 조건 값:(n = 2048)
4-3-1 참일때
4-3-1-1 반환 목록.추가(번호(n),4294967297)
4-3-2 거짓일때
4-3-2-1 반환 덧붙임(n)
"""


def point(text):
    tail = text.split("\n")[-1]
    return dict(line=text.count("\n")+1, column=len(tail)+1, utf16=len(tail.encode("utf-16-le"))//2)


def spans(tool, home):
    # One match straddles a 2048-byte block. Exercise the next 128-hit page too.
    query = "🦊한"
    text = "가"*681+"ab"+query+"\r\n" + (query+"e\u0301")*129
    source = home/"경계.txt"
    source.write_bytes(b"\xef\xbb\xbf"+text.encode())
    before = digest(source)
    offsets = [i for i in range(len(text)) if text.startswith(query, i)]
    assert len(offsets) == 130
    hits, cursor = [], []
    for length in (128, 2):
        row = json.loads(run(tool, "spans", source, "--find", query, "--limit", "128",
                             "--context", "0", "--expect-sha256", before, *cursor))
        assert row["fileSha256"] == before and len(row["results"]) == length
        hits.extend(row["results"])
        if len(hits) < len(offsets):
            position = 3+len(text[:offsets[len(hits)]].encode())
            assert row["next"] == dict(state="more", byte=position)
            cursor = ["--from", position]
        else:
            assert row["next"] == dict(state="none")
    for hit, index in zip(hits, offsets, strict=True):
        left = text[:index]
        a = 3+len(left.encode())
        assert hit["byteRange"] == [a, a+len(query.encode())] and hit["text"] == query
        assert hit["start"] == point(left) and hit["end"] == point(left+query)
    run(tool, "spans", source, "--find", query, "--from", "4", "--expect-sha256", before, error="E_BOUNDARY")
    run(tool, "spans", source, "--find", query, "--expect-sha256", "0"*64, error="E_REVISION")
    assert digest(source) == before


def compare(tool, image, names, cases, values, chosen, unresolved, debit, selector):
    args = ["--expect", digest(image)]
    fn = [s for name in names for s in ("--fn", name)]
    rows = [s for value in cases for s in ("--case", "--arg", value)]
    doc = json.loads(run(tool, "contrast", image, *args, *fn, *rows))
    assert doc["selected"] == chosen and doc["unresolved"] == unresolved
    assert doc["entries"] == names and doc["imageSha256"] == digest(image)
    assert doc["selectorSha256"] == selector
    calls = [s for value in cases for name in names for s in ("--case", name, "--arg", value)]
    batch = json.loads(run(tool, "run-many", image, *args, *calls))["results"]
    assert len(batch) == len(cases)*len(names)
    seen, reverse = {}, {}
    for i, (row, expected) in enumerate(zip(doc["rows"], values, strict=True)):
        assert row["args"] == [str(cases[i])]
        for j, (cell, want) in enumerate(zip(row["results"], expected, strict=True)):
            result = batch[i*len(names)+j]
            key = cell["state"]
            assert result["entry"] == names[j] and result["args"] == row["args"]
            assert result["value"] == cell["value"] == want
            assert result["state"] == key and cell["class"] == expected.index(want)+1
            assert seen.setdefault(key, want) == want and reverse.setdefault(want, key) == key
    # Both reported digests were checked against their own generation above.
    return {**doc, "imageSha256": obc_hash(image, debit), "selectorSha256": SELECTOR}


def exercise(tool, home, bootstrap):
    spans(tool, home)
    stage, precharged = rule_stage(tool, "contrast.obc")
    selector = rule_hash(stage / "contrast.obc", precharged, 18, SELECTOR)
    debit = 3 if bootstrap else 0
    source = home/"끝값.omni"
    source.write_bytes(LISTS.encode())
    img = home/"끝값.obc"
    run(tool, "build", source, img)
    lists = []
    for n in SIZES:
        a = list(range(n+1))
        lists.append([str(a), str(a), str(a if n != 2048 else a[:-1]+[4294967297])])
    result = compare(tool, img, ["같은값", "덧붙임", "마지막"], SIZES, lists, [9], [[1, 2]], debit, selector)
    states = home/"상태.obc"
    run(tool, "build", ROOT/"src/tools/상태구별.omni", states)
    names = ["확인표::"+name for name in ("비어있음", "대기", "연결오류", "영점")]
    empty = "성공(확인(없음))"
    values = [[empty]*4, [empty, '성공(미확인("대기"))', '실패("연결")', "성공(확인(있음(0)))"]]
    status = compare(tool, states, names, ["참", "거짓"], values, [2], [], debit, selector)
    return result, status


def rejected(tool, source, image, code):
    p = subprocess.run([tool, "build", source, image], capture_output=True, timeout=30)
    assert p.returncode and not image.exists(), p.stdout[:180]
    assert b":3 [1-2] " + code + b":" in p.stderr, p.stderr[:180]


def words(tool, home, bootstrap):
    hashes = []
    source = home/"낱말.omni"
    image = home/"낱말.obc"
    for n in (255, 256, 257, 1025, 2049):
        text = ("한🦊ab"*513)[:n]
        source.write_bytes(f'1 함수 주함수\n1-1 출력 글자\n1-2 반환 "{text}"\n'.encode())
        run(tool, "build", source, image)
        hashes.append(digest(image))
        for path in (source, image):
            assert run(tool, "run", path) == text
        image.unlink()
    source.write_bytes(source.read_bytes().replace("출력 글자".encode(), "출력 정수".encode()))
    rejected(tool, source, image, b"E_TYPE")

    # A long token list is a separate path from one long text literal.
    # Put the type annotation beyond the first two 1024-token boundaries.
    nums = list(range(1025))
    program = ("1 함수 주함수\n1-1 출력 목록<정수>\n1-2 반환 [" + ",".join(map(str, nums)) +
               ",정수.넓히기(부호정수<13>.만들기(-4096))]\n")
    source.write_bytes(program.encode())
    run(tool, "build", source, image)
    hashes.append(obc_hash(image, 2 if bootstrap else 0))
    for path in (source, image):
        assert json.loads(run(tool, "run", path)) == nums+[-4096]
    image.unlink()
    source.write_bytes(program.replace("-4096", "-4097").encode())
    rejected(tool, source, image, b"E_RANGE")
    return hashes


def check(exe, base, peers):
    reports = []
    with TemporaryDirectory() as folder:
        for i, tool in enumerate([exe, base/"omnis.exe", *peers]):
            home = Path(folder)/str(i)
            home.mkdir()
            reports.append((exercise(tool, home, i == 1), words(tool, home, i == 1)))
            assert reports[-1] == reports[0], tool
        seed_home = Path(folder)/"seed"
        seed_home.mkdir()
        assert words(base/"seed.exe", seed_home, True) == reports[0][1]
    print(f"구간과 검산 · 실행기 {len(reports)}개, 한영 구간 130곳, 목록 27건, 상태 8건, 씨앗 포함 낱말 5종·긴 식과 오류 위치 대조")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--peer", type=Path, action="append", default=[])
    args = parser.parse_args()
    check(args.exe, args.base, args.peer)
