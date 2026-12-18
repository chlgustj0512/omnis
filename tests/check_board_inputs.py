"""Check the host, board and image verifier against the same sensor results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from entry_budget import board_hash
from check_refactor import ROOT, digest, run
from test_channels import fn


SENSOR = ROOT / "src/states/센서.omni"
CASES = {
    "영점": "성공(확인(있음(0)))",
    "빈칸": "성공(확인(없음))",
    "대기중": '성공(미확인("응답 대기"))',
    "끊김": '실패("연결 끊김")',
    "영점안내": "측정 완료",
    "빈칸안내": "등록된 측정값 없음",
    "대기안내": "응답 대기",
    "실패안내": "연결 끊김",
}


def altered_text(tool, home, image, src, entry):
    # Only the text changes. A check over instructions alone would accept it.
    blob = image.read_bytes()
    old = "응답 대기".encode()
    assert blob.count(old) == 1
    other = home / "다른이유.elf"
    other.write_bytes(blob.replace(old, "점검 대기".encode()))
    assert run(tool, "run-rv64", other) == '성공(미확인("점검 대기"))'
    for op in ("verify-rv64", "profile-rv64"):
        run(tool, op, other, src, entry, error="E_RV_MISMATCH")
    bad = home / "손상.elf"
    bad.write_bytes(blob.replace(old, b"\xff" + old[1:]))
    for op in ("run-rv64", "inspect-rv64"):
        run(tool, op, bad, error="E_RV_FILE")


def check_image(tool, home, src, entry, expected, legacy, bootstrap=False):
    image, raw = home / (entry + ".elf"), home / (entry + ".bin")
    assert run(tool, "run", src, entry) == expected
    for path in (image, raw):
        run(tool, "build", src, path, "--rv64", entry)
    assert run(tool, "verify-rv64", image, src, entry) == expected
    stats = json.loads(run(tool, "run-rv64", raw, "--stats"))
    profile = json.loads(run(tool, "profile-rv64", image, src, entry))
    assert stats["value"] == profile["value"] == expected
    assert stats["instructions"] == profile["instructions"]
    assert stats["stack_peak"] == profile["stack_peak"]
    blob = image.read_bytes()
    # Read offsets from the two ELF64 program headers, independently of the CLI.
    assert blob[:4] == b"\x7fELF" and blob[56:58] in (b"\1\0", b"\2\0")
    start = int.from_bytes(blob[72:80], "little")
    size = int.from_bytes(blob[96:104], "little")
    code = blob[start:]
    assert len(code) == size and profile["sha256"] == sha256(code).hexdigest()
    data = b""
    if blob[56] == 2:
        assert not legacy
        offset = int.from_bytes(blob[128:136], "little")
        count = int.from_bytes(blob[152:160], "little")
        data = blob[offset:offset+count]
        assert offset == 176 and count == len(data) == profile["textBytes"] > 0
        assert sha256(data).hexdigest() == profile["textSha256"]
    else:
        assert "textSha256" not in profile and "textBytes" not in profile
    assert raw.read_bytes() == code + data
    if entry == "대기중" and not legacy:
        assert data
        altered_text(tool, home, image, src, entry)
    if legacy:
        return digest(image), digest(raw)
    debit = 3 if bootstrap and src == SENSOR else 0
    return board_hash(image, debit), board_hash(raw, debit)


def check(tools, legacy=None, bootstrap=None):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        cases = [(SENSOR, entry, expected) for entry, expected in CASES.items()]
        for name, text in (("빈글자", ""), ("경계", "A가🪐"), ("긴글자", "밤" * 400)):
            src = root / (name + ".omni")
            src.write_bytes(fn(1, name, [], "글자", [f'return "{text}"']).encode())
            cases.append((src, name, text))
        before = {src: digest(src) for src, _, _ in cases}
        reference = None
        for index, tool in enumerate([*tools, *([bootstrap] if bootstrap else [])]):
            home = root / str(index)
            home.mkdir()
            images = [check_image(tool, home, *case, False, tool == bootstrap) for case in cases]
            assert len(set(images)) == len(images)
            if reference is None:
                reference = images
            assert images == reference, tool
        if legacy:
            home = root / "초기형식"
            home.mkdir()
            for case in cases[:-1]:
                check_image(legacy, home, *case, True)
                for tool in tools:
                    for ext in (".elf", ".bin"):
                        assert run(tool, "run-rv64", home / (case[1] + ext)) == case[2]
            _, entry, _ = cases[-1]
            dest = home / (entry + ".elf")
            run(legacy, "build", cases[-1][0], dest, "--rv64", entry, error="E_RV_TEXT_LIMIT")
            assert not dest.exists()
        assert all(digest(src) == value for src, value in before.items())
        old = f"{2*(len(cases)-1)}개" if legacy else "별도 검사"
        print(f"보드 결과 · 실행기 {len(tools) + int(bootstrap is not None)}개, 상태와 안내 8종, 글자 3종, "
              f"기기 파일 {2*len(cases)}개, 글자 변경·손상 거절, 이전 형식 {old}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe", type=Path, nargs="+", help="current compilers")
    cli.add_argument("--legacy", type=Path, help="optional build-states host without a ROM segment")
    cli.add_argument("--bootstrap", type=Path, help="builder with a precharged instruction budget")
    args = cli.parse_args()
    check(args.exe, args.legacy, args.bootstrap)
