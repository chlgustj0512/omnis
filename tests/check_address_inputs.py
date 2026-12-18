"""Exercise the address generator through real batches and final RV64 words."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from entry_budget import board_hash
from check_refactor import digest, run
from rv_offsets import decoded
from test_channels import fn


def calls(count):
    return (fn(1, "step", [("x", "integer")], "integer", ["return x + 1"]) +
            fn(2, "main", [], "integer", ["변수 n 종류:정수 값:0"] +
               ["바꾸기 대상:n 값:step(n)"] * count + ["return n"]))


def jumps(tool, source, image, count):
    # Decode the executable segment independently, without the optional
    # Unicorn or pyelftools packages used by the historical board tests.
    data = image.read_bytes()
    assert data[:6] == b"\x7fELF\x02\x01"
    start, headers = struct.unpack_from("<QQ", data, 24)
    size, n = struct.unpack_from("<HH", data, 54)
    segments = [struct.unpack_from("<IIQQQQ", data, headers + i*size) for i in range(n)]
    code, = [s for s in segments if s[0] == 1 and s[1] & 1]
    _, _, offset, base, _, length = code
    assert base == start and 0 < length <= len(data)-offset and length % 4 == 0
    words = [x for x, in struct.iter_unpack("<I", data[offset:offset+length])]
    moves = []
    targets = []
    for i, word in enumerate(words):
        delta = decoded(word)
        if delta is None:
            continue
        pc = base + 4*i
        target = pc + delta
        assert base <= target < base+length and delta % 4 == 0
        if word & 127 == 99:
            assert 4 < delta < 4096
        elif (word >> 7) & 31 == 1 and delta < 0:
            targets.append(target)
        moves.append((i, target))
    # Each backward call returns to a different statement but must resolve
    # to the same helper, even if it was queued in another fixup batch.
    assert len(targets) == count and len(set(targets)) == 1, targets
    pages = {}
    for j in (0, 126, 127, 128, 254, 255, 256, len(moves)-1):
        i, target = moves[j]
        page, slot = divmod(i, 32)
        if page not in pages:
            report = json.loads(run(tool, "explain-rv64", "--page", page+1, source, "main"))
            assert report["counts"]["J"] + report["counts"]["B"] == len(moves)
            pages[page] = report["instructions"]
        row = pages[page][slot]
        assert row["pc"] == base + 4*i and int(row["word"], 16) == words[i]
        assert row["target"] == target
    return len(moves)


def build(tool, home, key, text, expected):
    source, image = home/(key+".omni"), home/(key+".elf")
    source.write_bytes(text.encode())
    assert run(tool, "run", source, "main") == expected
    run(tool, "build", source, image, "--rv64", "main")
    assert run(tool, "run-rv64", image) == expected
    return source, image


def suite(tool, home, builder):
    files, totals = {}, []
    for count in (125, 126, 127):
        name = f"묶음{count}"
        src, image = build(tool, home, name, calls(count), str(count))
        totals.append(jumps(tool, src, image, count))
        files[name] = digest(image)
    # The current emitter fills three batches at 126 calls. Retune the
    # fixture if code generation changes, keeping both sides of a flush.
    assert totals[0] < 3*128 == totals[1] < totals[2], totals
    kind = "결과<관측<선택<정수>>,글자>"
    for name, value in (("없음", "성공(확인(없음))"), ("영점", "성공(확인(있음(0)))"),
                        ("모름", '성공(미확인("대기🦊"))'), ("실패", '실패("연결")')):
        program = fn(1, "main", [], kind, ["return "+value])
        _, image = build(tool, home, name, program, value)
        files[name] = board_hash(image, 3 if builder else 0)
    assert len(set(files.values())) == len(files)
    # Historical builders point at the function. The current compiler
    # points at its output declaration. Reject a regression in either role.
    type_site = ":1 [1]" if builder else ":2 [1-1]"
    for name, kind, expr, exact, marker in (
            ("범위", "정수", "9223372036854775808", "9223372036854775808", ":3 [1-2] E_RV_RANGE:"),
            ("분수", "분수", "1 / 3", "1/3", type_site + " E_RV_TYPE:")):
        src, image = home/(name+".omni"), home/(name+".elf")
        src.write_bytes(fn(1, "main", [], kind, ["return "+expr]).encode())
        before = digest(src)
        assert run(tool, "run", src, "main") == exact
        p = subprocess.run([tool, "build", src, image, "--rv64", "main"], capture_output=True, timeout=60)
        assert p.returncode == 2 and not p.stdout and not image.exists() and digest(src) == before
        assert (src.name + marker) in p.stderr.decode(), p.stderr
    return totals, files


def check(exe, peers, builders):
    with TemporaryDirectory() as folder:
        results = []
        compilers = [exe, *peers]
        for index, tool in enumerate([*compilers, *builders]):
            home = Path(folder)/str(index)
            home.mkdir()
            results.append(suite(tool, home, index >= len(compilers)))
            assert results[-1] == results[0], tool
        print(f"주소 계산 · 실행기 {len(results)}개, 이동 명령 {results[0][0]}, 상태 4종, 오류 위치 2종 대조")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--peer", action="append", default=[], type=Path)
    cli.add_argument("--builder", action="append", default=[], type=Path, help="historical bootstrap compiler")
    args = cli.parse_args()
    check(args.exe, args.peer, args.builder)
