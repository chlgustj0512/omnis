"""Function identity, calls, verification and relocation beyond one VM batch."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, guest, ok
from check_document_scale import low_budget
from check_linked_units import libraries
from check_refactor import digest, run
from check_target import inspect
from decode_instructions import decode
from probe_language_limits import function_source
from source_fixture import fixed_id, pin
from test_channels import fn


def verify_image(exe, image, count):
    data = image.read_bytes()
    table = {}
    decode(data, function_trace=table)
    assert len(table["rows"]) == count
    assert json.loads(run(exe, "profile", image, "--functions"))["functionTable"] == table
    # Stored roots can move. Verify identity independently of physical order.
    names = {r["name"]: r["id"] for r in table["rows"]}
    assert names == {("main" if i == count else f"f{i}"): fixed_id(f"many/0/{i}")
                     for i in range(1, count + 1)}
    result = json.loads(run(exe, "run-many", image, "--expect", digest(image),
                            "--unbox-inputs", "--case", "main"))
    assert result["results"][0]["value"] == str(count)

    # A valid checksum is not proof of a well-formed function table.
    start = table["offset"]
    assert data[start:start+2] == bytes((128 + count % 128, count // 128))
    corrupt = image.with_name("bad.obc")
    # Rename the last function to another name with equal byte length.
    row = table["rows"][-1]
    length = len(row["name"])
    existing = next(r["name"] for r in table["rows"][:-1] if len(r["name"]) == length)
    at = start + row["offset"] + 1
    assert data[at:at+length] == row["name"].encode()
    duplicate = data[:at] + existing.encode() + data[at+length:-64]
    for body in (data[:start] + b"\xff\x7f" + data[start+2:-64], data[:start+9], duplicate):
        corrupt.write_bytes(body + sha256(body).hexdigest().encode())
        run(exe, "run", corrupt, "main", error="E_OBC")


def across(exe, work, qemu):
    count = 4098  # Both the caller and one callee are past slot 4096.
    raw, stored, image = [work / ("large." + ext) for ext in ("omni", "ons", "obc")]
    text = function_source(count)
    raw.write_bytes(pin(text, "many", 0, True).encode())
    run(exe, "build", raw, image)
    original = {}
    decode(image.read_bytes(), function_trace=original)
    assert [row["name"] for row in original["rows"][-2:]] == ["f4097", "main"]
    assert run(exe, "run", image, "main") == str(count)
    image = work / "packed.obc"
    run(exe, "pack", stored, raw)
    assert run(exe, "run", stored, "main") == str(count)
    stats = json.loads(run(exe, "build", stored, image, "--stats"))
    assert stats["keptFunctions"] == count and stats["functionReader"] == "omnis"
    assert run(exe, "run", image, "main") == str(count)
    verify_image(exe, image, count)
    low_budget(exe, raw, image)
    print("함수 규모 · 4,098개 저장·실행, 함수표 전체 대조, 손상 거절과 예산 초과 때 원본 보존")

    flags = [TARGET, "--task", "main", TRACE]
    device = raw.with_suffix(".elf")
    report = inspect(exe, raw, *flags)
    run(exe, "build", raw, device, *flags)
    assert report["sha256"] == digest(device)
    if qemu:
        answer, _ = guest(qemu, device, ICOUNT)
        assert answer == ok(0, count), answer
        print(f"함수 규모 · Windows와 가상 기기 모두 {count} 반환")
    else:
        print("함수 규모 · 가상 기기 변환 확인, 기기 실행 미검증")

    other = work / "changed.omni"
    other.write_bytes(pin(text.replace("return 4097", "return 17"), "many", 0, True).encode())
    small = work / "small.omni"
    small.write_bytes(fn(1, "main", [], "integer", ["return 5"]).encode())
    rows = run(exe, "run-revisions", "main", raw, other, other, small, raw)
    values = [(r["value"], r["reused"]) for r in map(json.loads, rows.splitlines())]
    assert values == [(str(count), 0), ("18", 2), ("18", 3), ("5", 0), (str(count), 0)], values
    other.write_bytes(text.replace("function main", "function f1").encode())
    before = digest(image)
    run(exe, "build", other, image, error=f"[{count}] E_NAME")
    assert digest(image) == before
    print("함수 규모 · 끝부분 변경·같은 판본·축소·재확대 후 값과 재사용 수, 중복 선언의 위치 검사")


def signatures(exe, work, qemu):
    """Separate source limits from the current RV calling convention."""
    for n in (8, 9, 16, 17):
        inputs = [(f"p{k}", "integer") for k in range(n)]
        call = "helper(" + ",".join(f"p{k}:{k+1}" for k in reversed(range(n))) + ")"
        text = (fn(1, "helper", inputs, "integer", [f"return p0*100+p{n-1}"]) +
                fn(2, "main", [], "integer", ["return " + call]))
        raw = work / f"args-{n}.omni"
        raw.write_bytes(pin(text, "args", n, True).encode())
        for flags in ([], [TARGET, "--task", "main", TRACE]):
            image = raw.with_suffix(".elf" if flags else ".obc")
            reason = "E_RESOURCE" if n > 16 else "E_RV_LIMIT" if flags and n > 8 else None
            report = inspect(exe, raw, *flags, error=reason)
            run(exe, "build", raw, image, *flags, error=reason)
            if reason:
                phase, path = ("source", "1-17") if n > 16 else ("target", "1")
                assert not image.exists() and report["phase"] == phase
                assert report["error"]["path"] == path
                assert report["error"]["id"] == fixed_id(f"args/{n}/{path}")
                continue
            assert digest(image) == report["sha256"]
            if not flags:
                assert run(exe, "run", image, "main") == str(100+n)
            elif qemu:
                answer, _ = guest(qemu, image, ICOUNT)
                assert answer == ok(0, 100+n), answer
    print("함수 입력 · 역순 인자 8·9·16·17개, 공통 값과 대상별 거절 단계·선언 ID 대조")


def linked(exe, work):
    # Repeated private and public names in both modules. Only two functions
    # per import should survive. Distinct results expose a wrong alias.
    def unit(value):
        body = "".join(fn(i, f"pad{i} module:M", [], "integer", ["return 0"])
                       for i in range(1, 2049))
        return (body + fn(2049, "inner module:M", [], "integer", [f"return {value}"]) +
                fn(2050, "read module:M visibility:public", [], "integer", ["return inner()"]))

    flags = libraries(exe, work, [unit(7), unit(3)])
    raw = work / "client.omni"
    raw.write_bytes(fn(1, "main", [], "integer", ["return A::read()*10+B::read()"]).encode())
    saved, reference = work / "client.obc", work / "full.obc"
    stats = json.loads(run(exe, "build", raw, saved, *flags, "--stats"))
    assert stats["keptFunctions"] == 5 and stats["omittedLocations"] == 4096 * 3, stats
    assert stats["reusedUnits"] == 2 and stats["reusedBodies"] == 4100
    run(exe, "build", raw, reference, *flags, "--recheck-libraries")
    assert saved.read_bytes() == reference.read_bytes()
    assert run(exe, "run", saved) == "73"
    print("함수 규모 · 두 패키지와 앱의 4,101개 중 5개 유지, 전체 재검사와 바이트 일치, 결과 73")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory() as folder:
        qemu = args.qemu.resolve(strict=True) if args.qemu else None
        signatures(exe, Path(folder), qemu)
        across(exe, Path(folder), qemu)
        linked(exe, Path(folder))
