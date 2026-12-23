"""Independent byte answers for the same two Omnis libraries in two applications."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, LIB, OUTPUT_LOCK, WRITER, chunk, fmt, maps, pcm, riff
from check_refactor import group, run
from check_stream_bytes import check
from check_wav_channels import extension

HEIGHT = ["변환준비", "높이변환", "변환완료"]
GAIN = ["음량준비", "녹음음량", "음량완료"]


def build(exe, home, entries, reader):
    image = home/(entries[1]+".obc")
    cmd = [exe, "build", APPS/(entries[1]+".omni"), image, "--source", APPS/reader,
           "--lock", OUTPUT_LOCK, "--library", LIB, "--library"]
    if entries == HEIGHT:
        fresh = home/"new.ons"
        run(exe, "pack", fresh, WRITER.with_suffix(".omni"))
        run(*cmd, fresh, error="E_IMPORT")
        assert not image.exists()
    run(*cmd, WRITER)
    return image


def reject(exe, image, entries, source, ticket, args, error):
    before = group(source.parent)
    cmd = [image, *entries, "--read-file", source]
    if error != "E_STREAM_STALE":
        run(exe, "plan-stream", *cmd, *args, error=error)
    run(exe, "save-stream", *cmd, "--out", source.parent/"rejected.bin",
        "--expect", ticket, *args, error=error)
    assert group(source.parent) == before


def heights(exe, home):
    image = build(exe, home, HEIGHT, "지형.omni")
    source = home/"input.pgm"
    pixels = bytes(range(256))*6
    source.write_bytes(b"P5 1536 1 255 " + pixels)
    for width, limit in [(2, "10KiB"), (3, "12KiB")]:
        expected = b"".join(v.to_bytes(width, "little") for v in pixels)
        check(exe, image, source, home/f"compact{width}.bin", expected, HEIGHT,
              ["--arg", width, "--arg", "거짓"], limit=limit)
    valid = [(raw, meta['가로']*meta['세로']) for raw, meta in maps() if isinstance(meta, dict)]
    for i, ((raw, count), size, width, big) in enumerate([
        (valid[0], 1, 1, False), (valid[1], 1, 8, True),
        (valid[2], 2, 2, False), (valid[3], 2, 3, True),
        (valid[4], 2, 8, False), (valid[5], 2, 2, True),
        ((b"P5 2 1 65535 \0\xff\0\0", 2), 2, 1, True),
    ]):
        source.write_bytes(raw)
        pixels = raw[-size*count:]
        values = (int.from_bytes(pixels[j:j+size], "big") for j in range(0, len(pixels), size))
        expected = b"".join(v.to_bytes(width, "big" if big else "little") for v in values)
        args = ["--arg", width, "--arg", "참" if big else "거짓"]
        ticket = check(exe, image, source, home/f"map{i}.bin", expected, HEIGHT, args)
    # The same output bytes in the opposite order do not authorize a new call.
    reject(exe, image, HEIGHT, source, ticket, ["--arg", 1, "--arg", "거짓"], "E_STREAM_STALE")
    reject(exe, image, HEIGHT, source, ticket, ["--arg", 9, "--arg", "참"], "E_BYTE_WIDTH")
    for raw, width, error in [(b"P5 257 1 65535 " + bytes(512) + b"\1\0", 1, "E_BYTE_RANGE"),
                              (valid[2][0][:-1], 2, "E_MAP_SHORT"), (valid[0][0]+b"x", 1, "E_MAP_EXTRA"),
                              (b"P5 1 1 9 \n", 1, "E_MAP_RANGE")]:
        source.write_bytes(raw)
        reject(exe, image, HEIGHT, source, ticket, ["--arg", width, "--arg", "참"], error)
    print("높이 변환 · 표본 분할, 너비 확대·축소, 양쪽 순서와 늦은 오류 대조")


def wave_pair(width, low, gain, offset):
    # Start from signed amplitudes in units of one valid bit. Round the
    # rational result by its remainder, independently of Omnis bit shifts.
    limit = 1 << (8*width-low-1)
    samples = [-limit, limit-1, -3, 3, -1, 1, 0, 2] if limit >= 4 else [-1, 0]
    if gain > 256:
        samples = [-1, 1, 0, 0]
    form = extension(width, 8*width-low) if low else fmt(8*width, 2)
    lead = chunk(b"JUNK", b"data!" + bytes(offset-26))
    assert len(lead)+12 == offset
    tail = chunk(b"LIST", b"INFO"+chunk(b"INAM", b"title\0")) + chunk(b"JUNK", b"data!")

    def convert(factor):
        data = bytearray()
        for value in samples*67:
            count, rem = divmod(abs(value)*factor, 256)
            magnitude = (count + (rem >= 128)) << low
            result = -magnitude if value < 0 else magnitude
            if width == 1:
                result += 128
            data.extend(result.to_bytes(width, "little", signed=width != 1))
        return riff(lead, form, pcm(data), tail)

    return convert(256), convert(gain)


def gain_cases(exe, home):
    image = build(exe, home, GAIN, "녹음.omni")
    source = home/"original.wav"
    samples = b"".join(i.to_bytes(3, "little", signed=True) for i in range(-768, 768))
    original = riff(fmt(24, 2), pcm(samples))
    source.write_bytes(original)
    check(exe, image, source, home/"unity.wav", original, GAIN, ["--arg", 256], limit="12KiB")
    cases = [(w, 0, 128, 478) for w in range(1, 5)]
    cases += [(1, 0, 0, 510), (3, 4, 173, 456), (4, 8, 128, 454), (4, 31, 128, 510),
              (1, 2, 128, 510), (2, 0, 65536, 510), (3, 0, 256, 476)]
    for i, (width, low, gain, offset) in enumerate(cases):
        raw, expected = wave_pair(width, low, gain, offset)
        source.write_bytes(raw)
        ticket = check(exe, image, source, home/f"gain{i}.wav", expected, GAIN, ["--arg", gain])
    reject(exe, image, GAIN, source, ticket, ["--arg", 128], "E_STREAM_STALE")
    for n in (-1, 65537):
        reject(exe, image, GAIN, source, ticket, ["--arg", n], "E_GAIN_RANGE")
    for form, data, code in [
        (fmt(16, 2), bytes(1024)+b"\0\0\xff\x7f", "E_BYTE_RANGE"),
        (fmt(8, 2), b"\x80\0", "E_BYTE_RANGE"),
        (extension(4, 24), bytes(512)+b"\1"+bytes(7), "E_PCM_PADDING"),
        (fmt(24, 2), bytes(515), "E_WAV_FRAME"),
    ]:
        source.write_bytes(riff(form, pcm(data)))
        reject(exe, image, GAIN, source, ticket, ["--arg", 512], code)
    print("녹음 음량 · 8~32비트, 유효 자리, 반올림·무음·원음, 소리 밖 보존과 실패 시 미저장 대조")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    runner = parser.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory(prefix="om-encode-") as tmp:
        heights(runner, Path(tmp))
        gain_cases(runner, Path(tmp))
