"""Compare complete WAV copies against samples constructed in the opposite channel order."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID
import wave

from check_binary_stream import APPS, LIB, chunk, declarations, fmt, pcm, riff
from check_fold_refactor import reject
from check_refactor import Suite, digest, named, read, refactor, run, sub
from check_stream_bytes import SWAP, check, driver
from check_stream_refactor import output
from check_workspace import tree


APP = APPS/"녹음좌우.omni"
CHANNELS = SWAP.with_suffix(".ons")
ENTRIES = ["교환준비", "녹음좌우", "교환완료"]
READER = APPS/"녹음.omni"
LOCK = APP.with_suffix(".lock")
FLAGS = ["--source", READER, "--lock", LOCK, "--library", LIB, "--library", CHANNELS]
PCM = UUID("00000001-0000-0010-8000-00aa00389b71").bytes_le


def build(exe, home):
    # A fresh pack has different IDs. Compare every declaration, then verify
    # the actual lock with the two packages the user builds against.
    fresh = home/"fresh.ons"
    run(exe, "pack", fresh, SWAP)
    assert declarations(exe, fresh) == declarations(exe, CHANNELS)
    lock = home/"fresh.lock"
    run(exe, "lock", lock, LIB, "바이트", "바이트", CHANNELS, "채널", "채널")
    assert lock.read_bytes() == LOCK.read_bytes()
    image = home/"녹음좌우.obc"
    run(exe, "build", APP, image, *FLAGS)
    for action in ("plan", "save", "verify"):
        info = driver(exe, image, action+"-stream", ENTRIES)
        assert info["streamOutput"] == "list<unsigned<8>>"
    return image


def extension(width, valid, mask=3, subtype=PCM, size=22):
    fixed = fmt(8*width, 2, codec=65534)[8:]
    return chunk(b"fmt ", fixed + struct.pack("<HHI", size, valid, mask) + subtype)


def recording(width, form, frames, offset, low=0):
    # Generate the answer from independent left and right sample sequences.
    # Do not locate data by searching: a decoy and an odd-size chunk precede it.
    high = 1 << (8*width-low)
    left, right = bytearray(), bytearray()
    for i in range(frames):
        a = ((i*65537 + (i >> 8)) % high) << low
        b = (((high-1) - i*257 - (i >> 5)) % high) << low
        x, y = a.to_bytes(width, "little"), b.to_bytes(width, "little")
        left.extend(x+y)
        right.extend(y+x)
    lead = chunk(b"JUNK", b"data!" + bytes(offset-26))
    assert len(lead)+12 == offset
    tail = chunk(b"LIST", b"INFO" + chunk(b"INAM", b"title\0")) + chunk(b"JUNK", b"fmt data!")
    pair = [riff(lead, form, pcm(v), tail) for v in (left, right)]
    for raw, expected in zip(pair, (left, right)):
        if len(form) < 48 or sys.version_info >= (3, 12):
            with wave.open(BytesIO(raw), "rb") as audio:
                assert (audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) == (2, width, frames)
                assert audio.readframes(frames) == expected
    return pair


def valid(exe, image, home):
    src = home/"입력.wav"
    # fmt at 510 splits its tag. For 40-byte fmt the two halves of the
    # subformat UUID begin at offset+32 and offset+40 respectively.
    cases = [(n, fmt(n*8, 2), 517, 470, 0) for n in range(1, 5)]
    cases += [(2, fmt(16, 2), 0, 510, 0),
              (2, chunk(b"fmt ", fmt(16, 2)[8:]+b"\0\0"), 258, 476, 0),
              (3, extension(3, 24), 700, 478, 0),
              (4, extension(4, 24), 383, 466, 8),
              (4, extension(4, 32), 513, 1030, 0),
              (2, extension(2, 16), 5, 454, 0)]
    for i, args in enumerate(cases):
        raw, wanted = recording(*args)
        src.write_bytes(raw)
        out = home/f"교환-{i}.wav"
        ticket = check(exe, image, src, out, wanted, ENTRIES)
        check(exe, image, out, home/f"복원-{i}.wav", raw, ENTRIES)
        assert src.read_bytes() == raw
    print(f"녹음 좌우 · {len(cases)}건 원본과 사본 전체 대조, 두 번 교환한 원본 복원")
    return ticket


def edit(exe, home):
    # Same two application sources and same byte package. Only the channel
    # package and the lock pointing to it may change in the edited copy.
    raw, wanted = recording(3, extension(3, 24), 700, 478)
    src, cut = home/"정상.wav", home/"잘림.wav"
    src.write_bytes(raw)
    cut.write_bytes(raw[:-1])
    original = {p: digest(p) for p in (APP, READER, LOCK, LIB, CHANNELS, src, cut)}
    dest, report = Suite(home, exe).edit("계산 분리", APP, "extract", "채널::구간교환", "길이", "구간길이",
                                        *FLAGS, "--stream-case", *ENTRIES, src, "--stream-case", *ENTRIES, cut)
    good, bad = report["results"]
    output(good, "finish", "ok", wanted)
    assert output(bad, "finish", "err", wanted[:-1])["summary"].startswith("E_WAV_SHORT ")
    assert set(report["changed"]) == {LOCK.name, CHANNELS.name}
    assert all(digest(p) == h for p, h in original.items()) and not list(dest.rglob("*.wav"))
    print("채널 패키지 편집 · 두 원문과 바이트 패키지 보존, 정상 출력과 잘린 녹음의 실패 직전까지 대조")
    shared_edit(Suite(home, exe), src, cut, wanted)


def shared_edit(suite, src, cut, wanted):
    # One actual candidate is both the library of a multi-source WAV app
    # and a standalone raw PCM program. Neither gets the other's entry points.
    root = suite.home/"공유"
    root.mkdir()
    for path in (APP, READER, LOCK, LIB, CHANNELS):
        (root/path.name).write_bytes(path.read_bytes())
    original = tree(root)
    pcm_file, short = suite.home/"정상.pcm", suite.home/"잘림.pcm"
    pcm_file.write_bytes(bytes(range(6))*200)
    short.write_bytes(pcm_file.read_bytes()[:-1])
    expected = bytes([3, 4, 5, 0, 1, 2])*200
    entry = ["준비", "좌우교환", "완료"]
    app = [root/APP.name, "extract", "채널::구간교환", "길이", "구간길이",
           "--workspace", root, "--source", root/READER.name,
           "--stream-case", *ENTRIES, src, "--stream-case", *ENTRIES, cut]
    both = [*app, "--app-stream-case", CHANNELS.name, *entry, pcm_file, 3,
            "--app-stream-case", CHANNELS.name, *entry, short, 3]
    more = ["--then", "extract", "채널::구간교환", "길이", "다음길이", "--usage"]
    args = [*both, *more]
    review = json.loads(run(*suite.tool, *args))
    expected_basis = ["--expect", review["basis"]]
    suite.edit("단독 누락", *app, *more, *expected_basis, error="E_STALE")
    short.write_bytes(short.read_bytes()[:-1]+b"x")
    suite.edit("예시 변경", *args, *expected_basis, error="E_STALE")
    short.write_bytes(pcm_file.read_bytes()[:-1])
    dest, report = suite.edit("함께 분리", *args, *expected_basis)
    first, second = report["steps"]
    assert first["after"] == second["before"] and report["after"] == tree(dest)
    assert set(report["changed"]) == {CHANNELS.name, LOCK.name}
    assert not report["consumerLocks"] and set(report["consumers"]) == {CHANNELS.name}
    for step in (first, second):
        good, bad = step["results"]
        output(good, "finish", "ok", wanted)
        assert output(bad, "finish", "err", wanted[:-1])["summary"].startswith("E_WAV_SHORT ")
        raw, partial = step["consumers"][CHANNELS.name]
        output(raw, "finish", "ok", expected)
        assert output(partial, "finish", "err", expected[:-4])["summary"] == "E_PARTIAL_FRAME"
    # Rebuild the standalone image from the delivered bytes, and check the
    # linked application's lock against that very same package and revision.
    package = read(dest/CHANNELS.name)
    link, = [r for r in read(dest/LOCK.name)["imports"] if r["alias"] == "채널"]
    assert report["appBindings"][CHANNELS.name] == dict(
        standalone=True, packageId=package["packageId"], revision=package["revision"])
    assert all(link[k] == package[k] for k in ("packageId", "revision"))
    image = suite.home/"단독.obc"
    run(suite.exe, "build", dest/CHANNELS.name, image)
    assert digest(image) == report["usage"]["after"][CHANNELS.name]["imageSha256"]
    for path, code in [(LIB.name, "E_CASE"), ("../"+CHANNELS.name, "E_PATH"),
                       (str(root/CHANNELS.name), "E_PATH"), ("다른.ons", "E_CASE")]:
        suite.edit("대상 밖", *app, "--app-stream-case", path, *entry, pcm_file, 3, error=code)
    suite.edit("실행 혼합", *both, "--app-case", CHANNELS.name, "준비", 3, error="E_CASE")

    # Both mutants preserve length and completion text. Only one use is wrong.
    for fn, field, value, affected in (("좌우교환", "너비", "2", CHANNELS.name),
                                      ("그대로", "위치", "0", APP.name)):
        class WrongBytes(refactor.Project):
            def write(self, file, doc):
                node, = [n for n in sub(doc, named(doc, fn)) if n["attributes"].get("name") == field]
                node["attributes"]["value"] = ["integer", value]
                return super().write(file, doc)

        reject(suite, WrongBytes, both, "E_BEHAVIOR", affected, "result.plan.outputSha256")

    class WrongFailure(refactor.Project):
        def write(self, file, doc):
            failure, = [n["attributes"]["value"] for n in doc["nodes"] if n["kind"] == "return"
                        and n["attributes"]["value"] == ["variant", "result<text,text>", "err",
                                                          ["text", "E_PARTIAL_FRAME"]]]
            failure[-1][-1] = "E_SAMPLE_WIDTH"
            return super().write(file, doc)

    reject(suite, WrongFailure, both, "E_BEHAVIOR", CHANNELS.name, "result.plan.summary")
    assert tree(root) == original and not list(dest.rglob("*.pcm")) and not list(dest.rglob("*.wav"))
    other = root/"다른판본.ons"
    other.write_bytes((dest/CHANNELS.name).read_bytes())
    current = read(root/CHANNELS.name)
    assert current["packageId"] == package["packageId"] and current["revision"] != package["revision"]
    suite.edit("같은 ID 다른 판본", *app, "--app-stream-case", other.name, *entry, pcm_file, 3, error="E_CASE")
    print("패키지 단독·연결 · 같은 판본으로 두 단계 편집, 한쪽만 바뀐 출력 두 건과 실패 이유 변경 거절")


def failures(exe, image, home, ticket):
    src, dest = home/"입력.wav", home/"거절.wav"
    form = fmt(16, 2)
    frame = pcm(b"\x01\0\x02\0")
    plain = riff(form, frame)
    broken = riff(form, pcm(bytes(2048)), chunk(b"JUNK", b"abc"))
    extra = extension(3, 24)
    errors = [
        (b"", "SHORT"), (b"bad!", "RIFF"), (riff(frame, form), "ORDER"),
        (riff(form), "DATA"), (riff(form, form, frame), "FMT"),
        (riff(form, frame, frame), "ORDER"), (riff(form, pcm(b"abc")), "FRAME"),
        (riff(fmt(16, 1), pcm(b"")), "CHANNELS"), (riff(fmt(32, 2, codec=3), frame), "CODEC"),
        (riff(fmt(20, 2), frame), "BITS"), (riff(fmt(16, 2, rate=0), frame), "RATE"),
        (plain[:32]+b"\x02\0"+plain[34:], "ALIGN"),
        (plain[:40]+b"\xff"*4+plain[44:], "SIZE"), (plain+b"x", "EXTRA"),
        (riff(extension(3, 0), pcm(b"")), "BITS"), (riff(extension(3, 25), pcm(b"")), "BITS"),
        (riff(extension(3, 24, mask=0), pcm(b"")), "LAYOUT"),
        (riff(extension(3, 24, mask=12), pcm(b"")), "LAYOUT"),
        (riff(extension(3, 24, size=20), pcm(b"")), "FMT"),
        (riff(extension(3, 24, subtype=b"\x03"+PCM[1:]), pcm(b"")), "CODEC"),
        (riff(extension(3, 24, subtype=PCM[:-1]+b"\0"), pcm(b"")), "CODEC"),
        (riff(chunk(b"fmt ", form[8:]+b"\x02\0"), frame), "FMT"),
        (riff(chunk(b"fmt ", fmt(16, 2, codec=65534)[8:]), frame), "CODEC"),
        (riff(extra, pcm(bytes(6)))[:56], "SHORT"),
        (broken[:513], "SHORT"), (broken[:-1], "SHORT"),
        (riff(form, pcm(bytes(2048)), frame), "ORDER"),
    ]
    args = ["save-stream", image, *ENTRIES, "--read-file", src, "--out", dest, "--expect", ticket]
    for raw, code in errors:
        src.write_bytes(raw)
        before = tree(home)
        p = subprocess.run([exe, *args], capture_output=True, timeout=30)
        reason = p.stderr.decode("utf8")
        phase = "finish" if code in ("SHORT", "DATA") else "step"
        assert p.returncode == 2 and not p.stdout and f"E_STREAM_RESULT: {phase} " in reason, reason
        assert "E_WAV_"+code in reason and tree(home) == before and not dest.exists(), (code, reason)
    # A valid file with a changed ancillary byte must still invalidate its preview.
    src.write_bytes(broken)
    stale = json.loads(run(exe, "plan-stream", *args[1:7]))["ticket"]
    src.write_bytes(broken[:-2]+b"z\0")
    before = tree(home)
    run(exe, *args[:-1], stale, error="E_STREAM_STALE")
    run(exe, "--run-memory", "1", *args, error="E_RESOURCE")
    assert tree(home) == before
    print(f"녹음 보호 · 잘못된 입력 {len(errors)}건, 부가 정보 변경·실행 예산 부족 시 원본 유지와 사본 거절")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--large", action="store_true")
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="om-wav-") as tmp:
        home = Path(tmp)
        image = build(exe, home)
        ticket = valid(exe, image, home)
        failures(exe, image, home, ticket)
        edit(exe, home)
        if args.large:
            raw, expected = recording(3, extension(3, 24), 48000*12, 478)
            src = home/"녹음.wav"
            src.write_bytes(raw)
            check(exe, image, src, home/"변환.wav", expected, ENTRIES)
            print("24비트 두 통로 · 48kHz 12초 576,000프레임 전체 일치")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    main()
