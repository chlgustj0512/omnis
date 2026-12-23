"""One reviewed edit can lift matching values from several linked apps."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, ENTRIES, LIB, LOCK, audio, maps, check_case
from check_fold_refactor import reject
from check_refactor import Suite, digest, nodes, read, refactor, run
from check_workspace import tree
from source_fixture import pin, fixed_id


def compare_views(suite, src, lib, owner, selectors):
    # A plain build and independent reads exercise the non-batched paths.
    exe, lock = suite.exe, src.with_suffix(".lock")
    plain, combined = (suite.home/f"{src.stem}-{i}.obc" for i in (0, 1))
    links = ["--lock", lock, "--library", lib]
    build = json.loads(run(exe, "build", src, plain, *links, "--stats"))
    queries = [part for key in selectors for part in ("--linked-value", owner, key)]
    report = json.loads(run(exe, "build", src, combined, *links, *queries, "--stats"))
    views = report.pop("linkedValues")
    assert plain.read_bytes() == combined.read_bytes() and views["imageSha256"] == digest(plain)
    assert report == build
    for row, key in zip(views["items"], selectors, strict=True):
        separate = json.loads(run(exe, "value-linked", src, owner, key, lock, lib))
        assert row == dict(owner=owner, selector=key, value=separate)
    # Failure of a later query must not leave a usable partial image.
    invalid = suite.home/"rejected.obc"
    for tail, error in [(["--linked-value", owner, "notFound"], "E_MISSING"),
                        (["--linked-value", owner], "E_ARGUMENT"),
                        (["--expect-inputs", "v1."+"0"*64+"."+digest(lock)], "E_INPUT_SOURCE")]:
        run(exe, "build", src, invalid, *links, *queries, *tail, error=error)
        assert not invalid.exists()


def preparation(exe, folder, wav, terrain):
    from windows_memory import measure

    with TemporaryDirectory() as tmp:
        work = Path(tmp)

        def sample(*args):
            code, _, err, _ = measure(work, exe, ["--memory-stats", *args])
            assert code == 0, err
            return json.loads(err)["buildPeakBytes"]

        lib = copyfile(folder / LIB.name, work / LIB.name)
        raw = lib.with_suffix(".omni")
        run(exe, "unpack", lib, raw, "--lang", "ko", "--compact")
        run(exe, "pack", work / "again.ons", raw)
        assert lib.read_bytes() == (work / "again.ons").read_bytes()
        for src in (raw, lib):
            peak = sample("build", src.name, src.name + ".obc")
            print(folder.name, src.name, "· 크기", src.stat().st_size, "· 제작", peak)
        for src, data in ((folder / "녹음.omni", wav), (folder / "그림/지형.omni", terrain)):
            lock = src.with_suffix(".lock")
            for path in (src, lock):
                copyfile(path, work / path.name)
            image = src.stem + ".obc"
            peak = sample("build", src.name, image, "--lock", lock.name, "--library", lib.name)
            load = sample("fold-file", image, *ENTRIES, "--read-file", data)
            print(folder.name, src.name, "· 제작", peak, "· 파일 실행 준비", load)


def media(suite):
    from windows_memory import measure
    home, exe = suite.home, suite.exe
    work, dest = home / "first", home / "final"
    work.mkdir()
    other = "그림/지형.omni"
    (work / other).parent.mkdir()
    for name in ("녹음.omni", other):
        copyfile(APPS / Path(name).name, work / name)
        copyfile(LOCK, (work / name).with_suffix(".lock"))
    copyfile(LIB, work / LIB.name)
    original = tree(work)
    args = [work / "녹음.omni", "share", "바이트::다음위치", "누적", "반환.바이트수",
            "--workspace", work, "--also", other, "누적", "반환.바이트수", "--usage", "--show"]
    for name, flag, cases in [
        ("wave", ["--fold-case"], audio),
        ("image", ["--app-fold-case", other], maps),
    ]:
        good = max((raw for raw, val in cases() if isinstance(val, dict)), key=len)
        for i, raw in enumerate([good, b"P2", b""]):
            data = home / f"{name}{i}.bin"
            data.write_bytes(raw)
            args += [*flag, *ENTRIES, data]
    preview = json.loads(run(*suite.tool, *args))
    run(*suite.tool, *args, "--no-growth", "--out", dest, error="E_GROWTH")
    assert not dest.exists()
    result = json.loads(run(*suite.tool, *args, "--expect", preview["basis"], "--out", dest))
    assert original == tree(work) == result["before"]
    assert result["after"] == tree(dest) and set(result["changed"]) == set(original)
    assert result["consumerLocks"] == {other: "그림/지형.lock"}
    info = result["change"]
    assert info["captured"] == ["기준", "길이"] and info["calls"] == 2
    assert [r["site"]["path"] for r in info["sites"]] == ["8-12", "6-17"]
    old, new = read(LIB), read(dest / LIB.name)
    assert old["packageId"] == new["packageId"] and old["revision"] != new["revision"]
    assert all(nodes(new)[k] == item for k, item in nodes(old).items())
    assert set(new["roots"]) - set(old["roots"]) == {info["helperId"]}
    assert nodes(new)[info["helperId"]]["attributes"] == dict(name="다음위치", module="바이트", visibility="public")
    print("두 앱 · 변경 파일", len(result["changed"]), "· 편집 한 번의 실행기 호출", result["compilerCalls"])
    assert preview["compilerCalls"] == result["compilerCalls"] <= 21
    for name, cases in [("녹음.omni", audio), (other, maps)]:
        lock = (dest / name).with_suffix(".lock")
        assert read(lock)["imports"] == [dict(read(LOCK)["imports"][0], revision=new["revision"])]
        # Different fields and lookalike calculations must not move.
        raw = (work / name).read_bytes()
        key = "바이트수:기준+길이".encode()
        assert raw.count(key) == 1 and (dest / name).read_bytes() == raw.replace(
            key, "바이트수:바이트::다음위치(기준:기준,길이:`길이`)".encode())
        # Build both packages again, without the editor, then compare all
        # fixtures including wrong lengths, bad headers and split values.
        images, peaks = [], []
        for folder in (work, dest):
            image = home / (folder.name + Path(name).stem + ".obc")
            code, _, err, _ = measure(
                folder, exe, ["--memory-stats", "build", name, image, "--lock",
                              Path(name).with_suffix(".lock"), "--library", LIB.name])
            assert code == 0, err
            peaks.append(json.loads(err)["buildPeakBytes"])
            images.append(image)
        data = home / "fixture.bin"
        count = 0
        for raw, expected in cases():
            assert check_case(exe, images[0], data, raw, expected) == check_case(exe, images[1], data, raw, expected)
            count += 1
        stats = [result["usage"][phase][name] for phase in ("before", "after")]
        print(name, count, "· 제작", peaks, "· 파일", [s["imageBytes"] for s in stats],
              "· 명령", [s["samples"][0]["instructions"] for s in stats],
              "· 메모리", [s["samples"][0]["gcPeakBytes"] for s in stats])
    for folder in (work, dest):
        preparation(exe, folder, home / "wave0.bin", home / "image0.bin")
    assert tree(dest) == result["after"] and original == tree(work)
    # The linked reader reports a nominal value even in an unpinned source.
    base = work / other
    compare_views(suite, base, work/LIB.name, "누적", ["기준", "반환.바이트수", "기준"])
    info = json.loads(run(exe, "value-linked", base, "누적", "기준", base.with_suffix(".lock"), work / LIB.name))
    assert info["reads"][0]["type"][0] == "record" and info["expression"][0] == "field"
    run(exe, "value-linked", base, "누적", "반환", base.with_suffix(".lock"), work / LIB.name, error="E_AMBIGUOUS")


def calculations(suite):
    home, exe = suite.home, suite.exe
    root, dest = home / "numbers", home / "published"
    root.mkdir()
    lib = root / "counts.ons"
    origin = home / "counts.omni"
    origin.write_bytes(b"1 function zero module:Math visibility:public\n1-1 output integer\n1-2 return 0\n")
    run(exe, "pack", lib, origin)
    uid = fixed_id("app/0/1-1")

    def app(name, alias, owner, left, right, expression, pinned=False):
        raw = (f"1 function {owner}\n1-1 input {left} type:integer\n1-2 input {right} type:integer\n"
               f"1-3 output integer\n1-4 const item value:{expression}\n"
               f"1-5 const twin value:{expression}\n1-6 return item+{alias}::zero()\n")
        if pinned:
            raw = pin(raw, name, 0, True).replace("value:x+", f'value:x@"{uid}"+')
        src = root / (name + ".omni")
        src.write_bytes(raw.replace("\n", "\r\n").encode("utf-8-sig"))
        run(exe, "lock", src.with_suffix(".lock"), lib, "Math", alias)
        return src

    src = app("app", "foo", "compute", "x", "y", "x+y*x", True)
    extra = app("other", "셈", "다른함수", "a", "b", "b+a*b")
    control = app("untouched", "구형", "compute", "x", "y", "x+y*x")
    original = tree(root)
    compare_views(suite, src, lib, "compute", ["item", "twin", fixed_id("app/0/1-4")])
    op = [src, "share", "foo::muladd", "compute", "item", "--workspace", root, "--case", "compute", 2, 3,
          "--app-case", extra.name, "다른함수", 4, 6, "--app-case", control.name, "compute", 2, 3]
    args = [*op, "--also", extra.name, "다른함수", "item"]
    preview = json.loads(run(*suite.tool, *args))
    result = json.loads(run(*suite.tool, *args, "--expect", preview["basis"], "--out", dest))
    assert (dest / control.name).read_bytes() == control.read_bytes()
    assert (dest / control.name).with_suffix(".lock").read_bytes() != control.with_suffix(".lock").read_bytes()
    assert [s["arguments"] for s in result["change"]["sites"]] == [["x", "y"], ["b", "a"]]
    for file, owner, numbers, expected in ((src, "compute", (-7, 8), -63), (extra, "다른함수", (-5, 3), -12)):
        target = dest / file.name
        before, after = (p.read_bytes().splitlines(keepends=True) for p in (file, target))
        changes = [i for i, (x, y) in enumerate(zip(before, after)) if x != y]
        assert len(before) == len(after) and changes == [5 if file == src else 4]
        assert all(line.endswith(b"\r\n") for line in after)
        if file == src:
            assert uid.encode() in after[5] and fixed_id("app/0/1-4").encode() in after[5]
            helper = result["change"]["helperId"]
            assert helper.encode() in after[5]
            for child in nodes(read(dest / lib.name))[helper]["children"][:2]:
                assert child["id"].encode() in after[5]
        image = home / (file.stem + ".obc")
        run(exe, "build", target, image, "--lock", target.with_suffix(".lock"), "--library", dest / lib.name)
        assert run(exe, "run", image, owner, "--arg", numbers[0], "--arg", numbers[1]) == str(expected)

    # Restrict the actual requested site even if the twin computes the same value.
    class WrongSite(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after and app == self.app:
                file = directory / app
                a = f'x@"{uid}"+y*x'.encode()
                lines = file.read_bytes().splitlines(keepends=True)
                call = lines[5].split(b"value:")[1].split(b" @id:")[0]
                assert a in lines[6] and b"muladd" in call
                lines[5], lines[6] = lines[5].replace(call, a), lines[6].replace(a, call)
                file.write_bytes(b"".join(lines))
            super().build(directory, image, app, lock)

    reject(suite, WrongSite, op, "E_SCOPE")

    class Broken(refactor.Project):
        def run(self, *command, **kwargs):
            raw = super().run(*command, **kwargs)
            if command[0] != "build" or "--linked-value" not in command:
                return raw
            report = json.loads(raw)
            items = report["linkedValues"]["items"]
            assert len(items) == 2
            if fault == "missing":
                items.pop()
            elif fault == "repeat":
                items[1] = items[0]
            elif fault == "site":
                items[1]["value"] = items[0]["value"]
            elif fault == "lock":
                items[0]["value"]["lockSha256"] = "0"*64
            elif fault == "image" and command[1].parent == self.after:
                command[2].write_bytes(command[2].read_bytes()+b"x")
            return json.dumps(report).encode()

    pair = [*op, "--also", "@main", "compute", "twin"]
    for fault, error in [("missing", "E_COVERAGE"), ("repeat", "E_COVERAGE"), ("site", "E_SCOPE"),
                         ("lock", "E_STALE"), ("image", "E_STALE")]:
        reject(suite, Broken, pair, error)
    denied = home / "denied"
    for options, error in [
        ([*args[:-1], "twin", "--expect", preview["basis"]], "E_STALE"),
        ([*args, "--also", "@main", "compute", "item"], "E_SCOPE"),
        ([*args, "--also", "missing.omni", "compute", "item"], "E_SCOPE"),
        ([*op[:4], "반환", *op[5:]], "E_SHARE"),
        ([src, "share", "foo::zero", *op[3:]], "E_NAME"),
    ]:
        run(*suite.tool, *options, "--out", denied, error=error)
        assert not denied.exists()
    saved = extra.read_bytes()
    # Preserve the sample result for b=6 but change the real calculation.
    extra.write_bytes(saved.replace(b"b+a*b", b"b+a*6"))
    run(*suite.tool, *args, "--out", denied, error="E_DIFFERENT")
    run(*suite.tool, *args, "--out", denied, "--expect", preview["basis"], error="E_STALE")
    assert not denied.exists()
    extra.write_bytes(saved)
    two = json.loads(run(*suite.tool, *pair,
                         "--then", "extract", "foo::muladd", "반환", "formula"))
    assert [s["operation"] for s in two["steps"]] == ["share", "extract"]
    assert two["steps"][0]["change"]["calls"] == 2 and original == tree(root)


def out_of_order(suite):
    from test_channels import fn
    home, exe = suite.home, suite.exe
    lib = home / "numbers/counts.ons"
    src, lock = home / "reverse.omni", home / "reverse.lock"
    run(exe, "lock", lock, lib, "Math", "cost")

    def make(k, owner):
        return fn(k, owner, [("x", "integer")], "integer",
                  ["const subtotal value:x+1", "return subtotal+cost::zero()"])

    # Both functions have the same number of lines and result. Their
    # physical positions are the inverse of their logical positions.
    first, second = make(1, "a"), make(2, "b")
    src.write_bytes((second + first).encode())
    for k, name in ((1, "a"), (2, "b")):
        value = json.loads(run(exe, "value-linked", src, name, "subtotal", lock, lib))
        assert value["owner"]["path"] == str(k) and value["site"]["path"] == f"{k}-3"
        assert value["reads"][0]["path"] == f"{k}-1"
    dest = home / "picked"
    run(*suite.tool, src, "share", "cost::increment", "a", "subtotal", "--lock", lock, "--library", lib,
        "--case", "a", 7, "--case", "b", 7, "--out", dest)
    assert (dest / src.name).read_bytes() == (second + first.replace("x+1", "cost::increment(x:x)")).encode()
    assert src.read_bytes() == (second + first).encode()
    # One value over two lines. Keep later diagnostics at the same lines.
    multiline = first.replace("x+1", "(x+\r\n    1)")
    src.write_bytes((second + multiline).encode())
    target = home / "multiline"
    run(*suite.tool, src, "share", "cost::increment", "a", "subtotal", "--lock", lock, "--library", lib,
        "--case", "a", 7, "--out", target)
    assert (target / src.name).read_bytes() == (second + first.replace("x+1", "cost::increment(\r\n    x:x)")).encode()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), cli.parse_args().exe.resolve(strict=True))
        calculations(suite)
        out_of_order(suite)
        media(suite)
    print("공용 함수 분리 · 서로 다른 별명과 입력, 겹친 선택·다른 계산·잘못된 위치·판본 변경 거절, 녹음과 지형 재검증")
