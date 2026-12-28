"""Independent byte answers for applications using the same two Omnis libraries."""
import argparse
from fractions import Fraction
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from check_aligned_streams import checked, grants, refusal
from check_binary_stream import APPS, LIB, OUTPUT_LOCK, WRITER, check_case, chunk, fmt, maps, pcm, riff
from check_json import build_composer, composed_app
from check_refactor import group, run
from check_stream_bytes import check
from check_wav_channels import PCM, extension

HEIGHT = ["변환준비", "높이변환", "변환완료"]
GAIN = ["음량준비", "녹음음량", "음량완료"]
MIX = ["결합준비", "녹음결합", "결합완료"]
WEIGHTED = ["배율결합준비", *MIX[1:]]


def build(exe, home, entries, *readers):
    image = home/(entries[1]+".obc")
    cmd = [exe, "build", APPS/(entries[1]+".omni"), image,
           *(arg for reader in readers for arg in ("--source", APPS/reader)),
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


def mix_format(width, channels, valid=None, mask=None):
    if valid is None:
        return fmt(width*8, channels)
    fixed = fmt(width*8, channels, codec=65534)[8:]
    if mask is None:
        mask = 3 if channels == 2 else 4
    return chunk(b"fmt ", fixed + struct.pack("<HHI", 22, valid, mask) + PCM)


def plan_cases(exe, home, image, source, spans, expected):
    plan = home/"edits.json"
    entries = ["계획준비", "계획편집", "계획완료"]
    paths = [plan, source]
    command = [image, *entries, *grants(paths)]
    keys = ("시작", "한계", "배율", "끝배율")
    objects = [dict(zip(keys, row)) for row in spans]
    # The second object's first key straddles a UTF-8 block boundary.
    body = json.dumps(objects, ensure_ascii=False).encode()
    split = body.index("시작".encode(), body.index(b"}")) + 1
    data = b" "*(512-split) + body
    assert data[511:514] == "시".encode()
    plan.write_bytes(data)
    ticket = checked(exe, image, entries, paths, home/"planned.wav", expected, selected=True, limit="256KiB")
    dest = home/"denied.wav"
    plan.write_bytes(data + b"\n")
    refusal(exe, command, "E_STREAM_STALE", dest, ticket)
    plan.write_bytes(data)
    original = source.read_bytes()
    # Only the title changes. The same audio samples cannot authorize this input.
    assert original.count(b"data!") == 1
    changed = original.replace(b"data!", b"title")
    source.write_bytes(changed)
    refusal(exe, command, "E_STREAM_STALE", dest, ticket)
    source.write_bytes(original[:-1])
    refusal(exe, command, "E_WAV_SHORT", dest, ticket)
    source.write_bytes(original)
    for text, reason in [
        ("", "E_JSON_EMPTY@0"), ("{}", "E_JSON_ARRAY@0"), ("[1]", "E_JSON_OBJECT@1"),
        ('[{"시작":0,"시작":1}]', "E_JSON_DUPLICATE@13"),
        ('[{"시작":0,"한계":2}]', "E_PLAN_GAIN@1"),
        ('[{"시작":0,"한계":2,"배율":null}]', "E_PLAN_INTEGER@33"),
        (data[:-1].decode(), "E_JSON_END@"+str(len(data)-1)),
        (data.decode()+"x", "E_JSON_VALUE@"+str(len(data))),
        *[(json.dumps([dict(objects[0], **attrs)], ensure_ascii=False), reason)
          for attrs, reason in [({"배율":"1"}, "E_PLAN_INTEGER"), ({"배율":1.0}, "E_PLAN_INTEGER"),
                                ({"끝배율":None}, "E_PLAN_INTEGER"), ({"끝배율값":0}, "E_PLAN_KEY"),
                                ({"시작":-1}, "E_GAIN_SPAN"), ({"한계":1032}, "E_GAIN_SPAN"),
                                ({"배율":65537}, "E_GAIN_RANGE")]],
        (json.dumps([objects[0]]*2, ensure_ascii=False), "E_GAIN_ORDER"),
    ]:
        plan.write_bytes(text.encode())
        run(exe, "plan-stream", *command, error=reason)
        refusal(exe, command, reason, dest, ticket)
    plan.write_bytes(b"[]")
    checked(exe, image, entries, paths, home/"unchanged.wav", original, selected=True)

    # One frame per gain. With samples of +/-256 the expected magnitude
    # is exactly the gain. Leave a full chunk after the last edit.
    mono = home/"mono512.wav"
    tail = struct.pack("<512h", *range(512))
    mono.write_bytes(riff(fmt(16), pcm(struct.pack("<512h", *([256, -256]*256))+tail)))
    rows, samples = [], []
    for i in range(512):
        gain = (257*i) % 512
        row = {"시작": i, "한계": i+1, "배율": gain}
        if i % 2:
            row["끝배율"] = gain
        rows.append(row)
        samples.append(-gain if i % 2 else gain)

    def encode(items):
        return json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()

    plan.write_bytes(encode(rows))
    answer = riff(fmt(16), pcm(struct.pack("<512h", *samples)+tail))
    ticket = checked(exe, image, entries, [plan, mono], home/"edited512.wav", answer,
                     selected=True, limit="256KiB")

    # A repeated interval across an empty block is still an overlap.
    overlap = encode(rows[:1])[:-1].ljust(1024) + b"," + encode(rows[:1])[1:]
    # A gain range error is reported only after the entire plan parses.
    rows[0]["배율"] = 65537
    invalid = encode(rows)
    rows[-1]["배율"] = None
    late = encode(rows)
    cli = [exe, "--run-memory", "256KiB"]
    command = [image, *entries, *grants([plan, mono])]
    for raw, reason in [(overlap, "E_GAIN_ORDER 구간을 겹치지 않게 시간순으로 지정하세요"),
                        (invalid, "E_GAIN_RANGE 원래 음량 256을 기준으로 0~65536을 지정하세요"),
                        (late, "E_PLAN_INTEGER@"+str(late.index(b"null"))),
                        (invalid[:-1], "E_JSON_END@"+str(len(invalid)-1))]:
        plan.write_bytes(raw)
        before = group(home)
        review = json.loads(run(*cli, "plan-stream", *command, "--review-stream"))
        assert review["status"] == "err" and review["plan"]["summary"] == reason, review
        assert [item["chunks"] for item in review["plan"]["inputs"]] == [(len(raw)+511)//512, 0]
        run(*cli, "save-stream", *command, "--out", dest, "--expect", ticket, error=reason)
        assert group(home) == before
    # Raw columns do not constitute a validated stream start.
    fake = "계획표(표:구간표(시작들:[0],한계들:[1],배율들:[-1],끝지정들:[0],끝배율들:[0]))"
    run(*cli, "plan-stream", image, "계획확정", "구간음량", "구간완료",
        "--read-file", mono, "--arg", fake, error="E_STREAM_TYPE")
    print("녹음 계획 · 256KiB에서 배율 512개, 뒤 원음·조각 간 겹침·오류 순서와 저장 거절 대조")


def region_cases(exe, home, image, planned):
    source = home/"region.wav"
    entries = ["구간준비", "구간음량", "구간완료"]

    def args(*spans):
        def item(start, stop, gain, final=None):
            tail = "" if final is None else f",끝배율:있음({final})"
            return f"음량구간(시작:{start},한계:{stop},배율:{gain}{tail})"
        return ["--arg", "["+",".join(item(*s) for s in spans)+"]"]

    # Place a sample or the stereo boundary on the next 512-byte block.
    # Derive each expected frame with exact fractions in valid-bit units.
    frames = 1031
    spans = [(0, 4, 127, 129), (5, 8, 0), (8, 266, 0, 256), (299, 337, 128),
             (338, frames, 256, 0)]
    factors = [Fraction(1)]*frames
    for start, stop, gain, *end in spans:
        for j in range(start, stop):
            ratio = Fraction(j-start, stop-start-1)
            factors[j] = (gain*(1-ratio)+(end or [gain])[0]*ratio)/256
    for i, (width, channels, valid) in enumerate([
        (1, 1, None), (1, 2, 1), (2, 2, None), (3, 1, 20), (3, 2, None), (4, 2, 24), (4, 1, 32)
    ]):
        bits = valid or width*8
        bound = 1 << (bits-1)
        form = mix_format(width, channels, valid)
        lead = chunk(b"JUNK", bytes(510-28-len(form)))
        tail = chunk(b"LIST", b"INFO"+chunk(b"INAM", b"data!"))

        def audio(scale):
            data = bytearray()
            for frame, factor in enumerate(scale):
                a = 1 if frame < 4 else (frame*17) % bound
                for x in (min(bound-1, a), -a)[:channels]:
                    q = x*factor
                    n = int(abs(q)+Fraction(1, 2))*(-1 if q < 0 else 1)
                    value = (n << (width*8-bits)) + (128 if width == 1 else 0)
                    data.extend(value.to_bytes(width, "little", signed=width != 1))
            body = pcm(data)
            if len(data)%2:
                body = body[:-1]+b"\xa5"
            raw = riff(lead, form, body, tail)
            assert raw[510:510+len(data)] == data
            return raw

        source.write_bytes(audio([1]*frames))
        check(exe, image, source, home/f"region{i}.wav", audio(factors), entries, args(*spans), limit="128KiB")
        if (width, channels, valid) == (3, 2, None):
            plan_cases(exe, home, planned, source, spans, audio(factors))

    empty = riff(chunk(b"JUNK", bytes(1024)), fmt(16), pcm(b""))
    source.write_bytes(empty)
    blank = check(exe, image, source, home/"empty-region.wav", empty, entries, args())
    reject(exe, image, entries, source, blank, args((0, 1, 256)), "E_GAIN_SPAN")
    raw = riff(fmt(16), pcm(b"\xff\x7f"*2))
    source.write_bytes(raw)
    ticket = check(exe, image, source, home/"identity.wav", raw, entries, args((0, 1, 256)))
    for spans_in, code in [
        ([(1, 2, 256)], "E_STREAM_STALE"), ([(-1, 1, 0)], "E_GAIN_SPAN"),
        ([(0, 0, 0)], "E_GAIN_SPAN"), ([(0, 1, 0, 256)], "E_GAIN_SPAN"),
        ([(0, 2, 128), (1, 2, 256)], "E_GAIN_ORDER"), ([(1, 2, 1), (0, 1, 1)], "E_GAIN_ORDER"),
        ([(0, 2, 0, 65537)], "E_GAIN_RANGE"), ([(0, 2, 512)], "E_BYTE_RANGE"),
        ([(0, 10**4096-1, 512, 0)], "E_GAIN_SPAN"),
    ]:
        reject(exe, image, entries, source, ticket, args(*spans_in), code)
    # The muted frame must not hide malformed padding elsewhere or a short tail.
    bad = riff(mix_format(3, 1, 20), pcm(bytes(3*200)+b"\1\0\0"))
    source.write_bytes(bad)
    reject(exe, image, entries, source, ticket, args((0, 1, 0)), "E_PCM_PADDING")
    source.write_bytes(raw[:-1])
    reject(exe, image, entries, source, ticket, args((0, 1, 0)), "E_WAV_SHORT")
    print("녹음 구간 · 프레임별 음소거와 점진 조절, 경계·동시 채널·부가 자료·확인표 대조")


def meter_cases(exe, home, image):
    source = home/"peak.wav"
    # The two digit boundaries exercise different upper and lower paths.
    base, top = 1 << 21, (1 << 63)-1
    divisions = [(0, 1), (5, 11), (63, 7), (top, 3), (10**80+107, 10**37-1),
                 (top+1, 3), (10**4096-1, 1), (10**4096-1, 10**4095-1)]
    for size in (2, base-1, base, base+1, base**2-1, base**2, base**2+1):
        divisions.append((top, size))
        divisions.extend((size*place+delta, size) for place in (base, base**2)
                         for delta in (-1, 0, 1) if size*place+delta <= top)
    for n, size in divisions:
        assert run(exe, "run", image, "자연수::몫", "--arg", n, "--arg", size) == f"성공({n // size})"
    for n, size in [(1, 0), (1, -1), (-1, 2)]:
        assert run(exe, "run", image, "자연수::몫", "--arg", n, "--arg", size).startswith('실패("E_COUNT_RANGE ')

    def measure(raw, expected):
        check_case(exe, image, source, raw, expected, entries=["측정시작", "측정누적", "측정완료"],
                   integer_options={"한계배율"}, flags=["--run-memory", "128KiB"])

    # Place the first sample at byte 510. Count signed sample units (before
    # packing), then try gains with the writer's rounding rule independently.
    cases = [
        (1, 1, None, []), (1, 1, None, [0]), (1, 1, None, [64]), (1, 1, None, [-64]),
        (1, 2, 1, [0, -1]), (2, 1, None, [1]), (2, 2, None, [32767, -32768]),
        (3, 1, None, [-65537, 65536, 0]), (3, 1, 20, [131072, -131072, 1]),
        (3, 2, 21, [-120, 6143]), (4, 1, 24, [-2**22, 2**22-1, 0]),
        (4, 2, None, [2**31-1, -2**31]), (4, 2, 32, [0, 2**30]),
    ]
    for i, (width, channels, valid, samples) in enumerate(cases):
        bits = valid or 8*width
        limit = 1 << (bits-1)
        form = mix_format(width, channels, valid)
        lead = chunk(b"JUNK", bytes(510-28-len(form)))
        tail = chunk(b"LIST", b"INFO"+chunk(b"INAM", b"test\0"))

        def scaled(x, gain):
            whole, rem = divmod(abs(x)*gain, 256)
            return (whole + (rem >= 128)) * (-1 if x < 0 else 1)

        def audio(gain):
            def encode(x):
                value = scaled(x, gain) << (8*width-bits)
                if width == 1:
                    value += 128
                return value.to_bytes(width, "little", signed=width != 1)
            return riff(lead, form, pcm(b"".join(encode(x) for x in samples)*173), tail)

        count = len(samples)*173//channels
        peak = Fraction(max(map(abs, samples)), limit) if samples else None
        gain = None
        if peak:
            lo, hi = 256, 65537
            while lo+1 < hi:
                mid = (lo+hi)//2
                if all(-limit <= scaled(x, mid) < limit for x in samples):
                    lo = mid
                else:
                    hi = mid
            gain = lo
        measure(audio(256), dict(통로=channels, 초당=48000, 비트=8*width, 유효비트=bits, 프레임수=count,
                                 시간초=Fraction(count, 48000), 최대진폭=peak, 한계배율=gain))
        if gain is not None:
            ticket = check(exe, image, source, home/f"peak{i}.wav", audio(gain), GAIN, ["--arg", gain],
                           limit="128KiB")
            if gain < 65536:
                reject(exe, image, GAIN, source, ticket, ["--arg", gain+1], "E_BYTE_RANGE")

    split = riff(chunk(b"JUNK", bytes(434)), mix_format(3, 1, 20), pcm(b"\1\0\0"))
    assert split[510:513] == b"\1\0\0"
    measure(split, ("E_PCM_PADDING", 510, "step"))
    measure(split[:510]+bytes(2), ("E_WAV_SHORT", 512, "finish"))
    print("녹음 측정 · 모노와 스테레오의 빈 자료·무음·최대진폭, 한계배율 사본과 한 단계 초과 거절")


def mix_pair(width, channels, valid, frames, left, right, *, gains=None):
    # Sum in signed units before converting to the container representation.
    bits = valid or width*8
    m = 1 << (bits-1)
    values = [(-m, 0), (m-1, 0), (0, 0), (0, -1), (0, m-1), (-m, m-1), (-1, 0), (m-1, -m)]
    pairs = [values[i % len(values)] for i in range(frames*channels)]

    def total(x, y):
        if gains is None:
            return x+y
        # Work in signed units of the *valid* bits before packing. Round
        # only once, including when the two tracks nearly cancel.
        numerator = x*gains[0] + y*gains[1]
        whole, remainder = divmod(abs(numerator), 256)
        return (-1 if numerator < 0 else 1) * (whole + (remainder >= 128))

    def make(n, header, samples, tail):
        lead = chunk(b"JUNK", b"data"+bytes(n-12)) if n else b""
        encoded = b"".join(((v << (width*8-bits)) + (128 if width == 1 else 0))
                           .to_bytes(width, "little", signed=width > 1) for v in samples)
        return riff(lead, header, pcm(encoded), chunk(b"LIST", b"odd!"+bytes(tail)))

    first = mix_format(width, channels, valid)
    second = mix_format(width, channels, bits)
    return (make(left, first, (x for x, y in pairs), 9),
            make(right, second, (y for x, y in pairs), 577),
            make(left, first, (total(x, y) for x, y in pairs), 9))


def mix_cases(exe, home):
    image = build(exe, home, MIX, "녹음.omni", "표본읽기.omni")
    a, b = home/"a.wav", home/"b.wav"
    command = [image, *MIX, *grants([a, b])]
    dest = home/"refused.wav"
    for i, case in enumerate([(3, 2, None, 1203, 466, 4850), (1, 1, None, 513, 0, 2420),
                              (3, 1, 20, 553, 440, 0), (4, 2, 24, 515, 4550, 442),
                              (1, 1, 1, 459, 14, 442), (2, 1, None, 0, 0, 4180)]):
        x, y, expected = mix_pair(*case)
        a.write_bytes(x)
        b.write_bytes(y)
        ticket = checked(exe, image, MIX, [a, b], home/f"mix{i}.wav", expected,
                         limit="128KiB", selected=True)
    # Even discarded metadata in the second source is part of the request.
    run(exe, "verify-stream", *command, "--out", a, "--expect", ticket, error="E_STREAM_COPY")
    b.write_bytes(y[:-2]+b"X"+y[-1:])
    refusal(exe, command, "E_STREAM_STALE", dest, ticket)
    b.write_bytes(y[:-1])
    refusal(exe, command, "E_WAV_SHORT", dest)

    def wave(header, raw=b""):
        return riff(header, pcm(raw))

    empty = wave(fmt())
    partial = mix_format(3, 1, 20)
    for x, y, error in [
        (empty, wave(fmt(rate=44100)), "E_MIX_RATE"),
        (empty, wave(fmt(16, 2)), "E_MIX_CHANNELS"),
        (wave(fmt(8)), empty, "E_MIX_BITS"),
        (wave(partial), wave(fmt(24)), "E_MIX_BITS"),
        (empty, wave(fmt(), bytes(2)), "E_MIX_FRAMES"),
        (empty, wave(fmt(), bytes(1)), "E_WAV_FRAME"),
        (empty, wave(mix_format(2, 1, 16, 3)), "E_WAV_LAYOUT"),
        (wave(partial, b"\1\0\0"), wave(partial, b"\xff"*3), "E_PCM_PADDING"),
        (wave(partial, bytes(3)), wave(partial, b"\1\0\0"), "E_PCM_PADDING"),
        (wave(fmt(8), b"\0"), wave(fmt(8), b"\x7f"), "E_BYTE_RANGE"),
        (wave(fmt(), bytes(1024)+b"\xff\x7f"), wave(fmt(), bytes(1024)+b"\1\0"), "E_BYTE_RANGE"),
        (wave(fmt(), bytes(1024)+b"\0\x80"), wave(fmt(), bytes(1024)+b"\xff\xff"), "E_BYTE_RANGE"),
    ]:
        a.write_bytes(x)
        b.write_bytes(y)
        refusal(exe, command, error, dest)
    print("녹음 결합 · 다른 길이의 머리말과 부가 자료, 분할된 표본, 형식·범위 오류와 원본 보존 확인")


def weighted_cases(exe, home, image):
    a, b = home/"first.wav", home/"second.wav"
    command = [image, *WEIGHTED, *grants([a, b])]
    dest = home/"rejected-mix.wav"

    def args(g, h):
        return ["--arg", g, "--arg", h]

    def mix(label, raw, gains):
        x, y, expected = raw
        a.write_bytes(x)
        b.write_bytes(y)
        return checked(exe, image, WEIGHTED, [a, b], home/f"tracks{label}.wav", expected,
                       args(*gains), limit="128KiB", selected=True)

    for i, (case, gains) in enumerate([
            ((1, 1, None, 513, 0, 2420), (0, 173)), ((1, 2, 1, 537, 0, 442), (128, 128)),
            ((2, 2, None, 527, 466, 442), (256, 256)), ((3, 1, 20, 553, 440, 0), (128, 128)),
            ((3, 2, None, 1203, 466, 4850), (31, 225)), ((4, 2, 24, 515, 4550, 442), (179, 0)),
            ((4, 1, 1, 311, 442, 0), (128, 128)), ((2, 1, None, 0, 0, 4180), (1, 255))]):
        mix(i, mix_pair(*case, gains=gains), gains)

    def wave(*values):
        return riff(fmt(), pcm(struct.pack(f"<{len(values)}h", *values)))

    mix("half", (wave(-32768, 1, -1, 32767), wave(32767, 1, 0, 1), wave(-1, 1, -1, 16384)), (128, 128))
    # Neither intermediate contribution fits in 16 bits. The sum does.
    mix("cancel", (wave(32767), wave(-32768), wave(-256)), (65536, 65536))
    ticket = mix("quiet", (wave(0), wave(0), wave(0)), (128, 0))
    refusal(exe, command, "E_STREAM_STALE", dest, ticket, args(0, 128))
    for pair in ((-1, 0), (0, -1), (65537, 0), (0, 65537)):
        refusal(exe, command, "E_GAIN_RANGE", dest, args=args(*pair))
    a.write_bytes(wave(32767))
    b.write_bytes(wave(1))
    refusal(exe, command, "E_BYTE_RANGE", dest, args=args(256, 128))
    # Muting a track never grants permission to ignore malformed input.
    form = mix_format(3, 1, 20)
    a.write_bytes(riff(form, pcm(bytes(3))))
    b.write_bytes(riff(form, pcm(b"\1\0\0")))
    refusal(exe, command, "E_PCM_PADDING", dest, args=args(256, 0))
    print("두 녹음 배율 · 유효 자리에서 한 번 반올림, 상쇄·음소거, 범위 초과와 배율 변경 거절")

    # Exact-size input that failed after the receiver started returning an
    # extra live output record. Keep the working budget of the previous app.
    x, y, expected = mix_pair(3, 1, 20, 553, 440, 0, gains=(128, 128))
    a.write_bytes(x)
    b.write_bytes(y)
    checked(exe, image, WEIGHTED, [a, b], home/"small-mix.wav", expected,
            args(128, 128), limit="18944", selected=True)
    placement_cases(exe, home, image)


def placement_cases(exe, home, image):
    whole = ["배치준비", "녹음배치", "배치완료"]
    selected = ["구간배치준비", *whole[1:]]
    a, b = home/"base.wav", home/"clip.wav"
    dest = home/"refused-placement.wav"

    def args(*values):
        return [part for v in values for part in ("--arg", v)]

    def place(label, x, y, answer, params, entries=whole):
        a.write_bytes(x)
        b.write_bytes(y)
        return checked(exe, image, entries, [a, b], home/f"place-{label}.wav", answer,
                       args(*params), limit="128KiB", selected=True)

    def wave(*values):
        return riff(fmt(), pcm(struct.pack(f"<{len(values)}h", *values)))

    fresh = run(exe, "run", image, whole[0], *args(0, 256, 256))
    assert fresh.startswith("성공(") and fresh.endswith(")")
    state = fresh.removeprefix("성공(").removesuffix(")")
    assert run(exe, "run", image, whole[2], "--arg", state).startswith('실패("E_WAV_SHORT ')

    # A short clip fits strictly inside the first chunk. Gains apply only there.
    base = wave(100, 20, 80, 40, 50)
    place("inside", base, wave(5, -5), wave(100, 13, 38, 40, 50), (1, 128, 128))
    place("end", base, wave(900, 5, -5, 900, 900, 900), wave(100, 20, 80, 45, 45),
          (3, 1, 3, 256, 256), selected)
    place("cancel", wave(32767), wave(-32768), wave(-256), (0, 65536, 65536))
    place("empty", base, wave(), base, (5, 0, 0))

    # Frame indices are independent of channel count and physical chunk boundaries.
    # Use independent signed values, with the first sample split at byte 512.
    for i, (width, channels, valid, at, start, length) in enumerate([
            (1, 1, None, 0, 0, 513), (1, 2, 1, 3, 256, 251),
            (2, 2, None, 128, 3, 380), (3, 1, 20, 170, 171, 511),
            (3, 2, 24, 427, 85, 257), (4, 2, 17, 137, 1, 717),
            (4, 1, 1, 259, 257, 1)]):
        bits = valid or width*8
        bound = 1 << (bits-1)
        header = mix_format(width, channels, valid)

        def audio(samples, offset):
            lead = chunk(b"JUNK", bytes(offset-28-len(header)))
            raw = b"".join(((x << (width*8-bits)) + (128 if width == 1 else 0))
                           .to_bytes(width, "little", signed=width > 1) for x in samples)
            body = pcm(raw)
            if len(raw) % 2:
                body = body[:-1]+b"\xa5"
            data = riff(lead, header, body, chunk(b"LIST", b"data!" + bytes(offset//2)))
            assert data[offset:offset+len(raw)] == raw
            return data

        left = [(x*17) % (bound*2) - bound for x in range((at+length+173)*channels)]
        right = [(x*31+5) % (bound*2) - bound for x in range((start+length+349)*channels)]
        answer = left.copy()
        for j in range(length*channels):
            k = at*channels+j
            exact = Fraction(left[k]*83+right[start*channels+j]*173, 256)
            answer[k] = int(abs(exact)+Fraction(1, 2))*(-1 if exact < 0 else 1)
        place(i, audio(left, 510), audio(right, 4610), audio(answer, 510),
              (at, start, start+length, 83, 173), selected)

    def fail(entries, code, params, ticket="0"*64):
        refusal(exe, [image, *entries, *grants([a, b])], code, dest, ticket, args(*params))

    silent = wave(0, 0, 0)
    ticket = place("silent", silent, wave(0), silent, (1, 256, 256))
    fail(whole, "E_STREAM_STALE", (2, 256, 256), ticket)
    for at in (-1, 3, 10**4096-1):
        fail(whole, "E_MIX_SPAN", (at, 256, 256))
    for start, end in [(-1, 1), (0, 0), (1, 0), (0, 2), (1, 10**4096-1)]:
        fail(selected, "E_MIX_SPAN", (0, start, end, 0, 0))
    fail(whole, "E_GAIN_RANGE", (0, 256, 65537))
    a.write_bytes(wave(32767))
    b.write_bytes(wave(1))
    fail(whole, "E_BYTE_RANGE", (0, 256, 256))
    b.write_bytes(riff(fmt(rate=44100), pcm(bytes(2))))
    fail(whole, "E_MIX_RATE", (0, 0, 0))

    # Never skip validation before or after the overlap, even in the discarded input.
    header = mix_format(3, 1, 20)
    good = riff(chunk(b"JUNK", bytes(434)), header, pcm(bytes(603)), chunk(b"LIST", b"info"))
    for source in (a, b):
        for index in (0, 100, 200):
            a.write_bytes(good)
            b.write_bytes(good)
            bad = bytearray(good)
            bad[510+3*index] = 1
            source.write_bytes(bad)
            fail(selected, "E_PCM_PADDING", (100, 100, 101, 0, 0))
    a.write_bytes(good)
    b.write_bytes(good[:-1])
    fail(selected, "E_WAV_SHORT", (0, 0, 1, 0, 0))
    print("녹음 배치 · 전체·부분 선택, 겹친 구간 한 번 반올림, 비선택 구간과 양쪽 끝 검증")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    runner = parser.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory(prefix="om-encode-") as tmp:
        heights(runner, Path(tmp))
        gain_cases(runner, Path(tmp))
        builder = build_composer(runner, Path(tmp))
        meter = composed_app(runner, builder, "media/녹음음량")
        planned = composed_app(runner, builder, "media/녹음계획")
        meter_cases(runner, Path(tmp), meter)
        region_cases(runner, Path(tmp), meter, planned)
        mix_cases(runner, Path(tmp))
        weighted_cases(runner, Path(tmp), meter)
