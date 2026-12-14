"""Exercise both hardware targets, independently of the installed tool search path."""
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from check_batch import command
from trial_contrast import prev, driver, digest, read, ROOT
from regress_board import OUT, EXE

SOURCE = ROOT / "src/tools/board"
RELEASE = EXE.parent / "release/omnis.exe"
OLD = ROOT / "output/contrast-0.23/omnis.exe"
SEED = ROOT / "build/omnis.exe"
BOARD = "두버튼.omni"
PROFILE = "두버튼.clock"
WAVE = "두버튼.wave"
PACKAGE = "규칙.ons"
LOCK = "연결.lock"
LINK = ["--lock", LOCK, "--library", PACKAGE]
COMB = "한쪽.v"
CLOCK = "두버튼.v"
SCORES = list(product(range(8), range(8), range(2), range(2), range(2)))
BOOL = ("거짓", "참")
LABELS = ("0b0", "0b1")


def cli(folder, *args, fail=None, exe=None):
    p = subprocess.run([exe or (folder / "omnis.exe"), *map(str, args)], cwd=folder, timeout=90,
                       env=dict(os.environ, PATH=""), stdin=subprocess.DEVNULL, capture_output=True)
    if fail:
        assert p.returncode == 2 and not p.stdout and fail in p.stderr.decode(), (args, fail, p.returncode, p.stderr.decode()[:200])
        return
    assert p.returncode == 0 and not p.stderr, (args[:7], p.returncode, p.stderr.decode()[:400])
    return p.stdout.decode().strip()


def prepare(folder, binary):
    shutil.copyfile(binary, folder / "omnis.exe")
    for src in SOURCE.iterdir():
        shutil.copyfile(src, folder / src.name)
    # Use the existing identity assignment, without randomizing the package on rebuild.
    path = folder / "득점규칙.omni"
    path.write_text(prev.last.pin(path.read_text("utf8"), "board-score/v1", 1, True), "utf8", newline="\n")
    cli(folder, "pack", PACKAGE, path.name)
    cli(folder, "lock", LOCK, PACKAGE, "규칙", "심판")
    cli(folder, "build-circuit", BOARD, "한쪽", COMB, *LINK)
    cli(folder, "build-clock", BOARD, PROFILE, CLOCK, *LINK)
    for action, goal, file in [("verify-circuit", "한쪽", COMB), ("verify-clock", PROFILE, CLOCK)]:
        assert cli(folder, action, BOARD, goal, file, *LINK) == "OK"
    assert not any(f.suffix == ".obc" for f in folder.iterdir())


def expected(x, y, blocked, a, b):
    return [min(7, x + int(not blocked and a and not b)),
            min(7, y + int(not blocked and b and not a)), int(bool(a or b))]


def text(state):
    return f"전광판(파랑점수: {state[0]}, 노랑점수: {state[1]}, 대기중: {BOOL[state[2]]})"


def bits(values):
    return [f"0b{values[0]:03b}", f"0b{values[1]:03b}", LABELS[values[2]]]


def compare_program(folder):
    demo = text([1, 1, 1])
    assert cli(folder, "go", BOARD, *LINK) == cli(folder, "run", BOARD, *LINK) == demo
    sample = [json.loads(row) for row in cli(folder, "sim-clock", BOARD, PROFILE, WAVE, *LINK).splitlines()]
    states = [[0,0,0], [1,0,1], [1,0,1], [1,0,0], [1,1,1]]
    assert [row["after"] for row in sample if row["edge"]] == list(map(bits, states))
    check = folder / "검사.omni"
    check.write_bytes((folder / BOARD).read_bytes() + b"\n" + (folder / "상태대조.omni").read_bytes())
    image = folder / "검사.obc"
    cli(folder, "build", check, image, *LINK)
    run = [("한차례", [x, y, BOOL[z], BOOL[a], BOOL[b]]) for x,y,z,a,b in SCORES]
    results = []
    for start in range(0, len(run), 64):
        batch = run[start:start + 64]
        r = json.loads(cli(folder, "run-many", image, "--expect", digest(image), *command(batch)))
        assert r["imageSha256"] == digest(image)
        assert [(v["entry"], v["args"]) for v in r["results"]] == [(n, list(map(str, args))) for n,args in batch]
        results.extend(v["value"] for v in r["results"])
    assert results == [text(expected(*case)) for case in SCORES]
    return dict(sample=sample, calls=len(results), software=digest(image))


def stimulus():
    # Reach every state from a real reset. Do not inject values into registers.
    yield 0, 0, 0, None
    for x,y,locked,a,b in SCORES:
        yield 1, 0, 0, None
        for side,count in enumerate((x,y)):
            for _ in range(count):
                yield 0, 1-side, side, None
                yield 0, 0, 0, None
        if locked:
            yield 0, 1, 1, None
        yield 0, a, b, (x,y,locked,a,b)


def observe(folder):
    path = folder / "전체.wave"
    pulses = list(stimulus())[1:]
    rows = ["0 0 0 0 0b0 0b0"]
    for time,(rst,a,b,_) in enumerate(pulses, 1):
        for edge in (0,1):
            rows.append(f"{time} {edge} {edge} {rst} 0b{a} 0b{b}")
    path.write_text("\n".join(reversed(rows))+"\n", "ascii", newline="\n")
    output = cli(folder, "sim-clock", BOARD, PROFILE, path, *LINK)
    events = [json.loads(row) for row in output.splitlines()]
    last = ["0bXXX", "0bXXX", "0bX"]
    assert events[0] == dict(time=0, delta=0, edge=False, reset=False, before=last, after=last)
    assert len(events) == 1 + 2 * len(pulses)
    selected, observed = [], []
    for t,(rst,a,b,case) in enumerate(pulses, 1):
        low, high = events[t*2-1:t*2+1]
        assert low == dict(time=t, delta=0, edge=False, reset=False, before=last, after=last)
        state = [0,0,0] if rst else expected(*state, a, b)
        assert high == dict(time=t, delta=1, edge=True, reset=bool(rst), before=last, after=bits(state))
        last = high["after"]
        observed.append("".join(v[2:] for v in last))
        if case is not None:
            assert high["before"] == bits(case[:3]) and last == bits(expected(*case))
            selected.append([*case, *[int(s, 2) for s in last]])
    assert [tuple(row[:5]) for row in selected] == SCORES
    return dict(inputs=len(rows), transitions=selected, trace=sha256(output.encode()).hexdigest()), observed


def controls(w):
    rejected = []
    def reject(code, *args):
        cli(w, *args, fail=code)
        rejected.append([args[0],code])
    # Keep IDs identical, change only the scoring rule. The old lock must stop both backends.
    src = (w / "득점규칙.omni").read_text("utf8")
    (w / "교체.omni").write_text(src.replace("기존,1", "기존,2"), "utf8", newline="\n")
    cli(w, "pack", "다른.ons", "교체.omni")
    initial, changed = [read(w / file) for file in (PACKAGE, "다른.ons")]
    assert initial["packageId"] == changed["packageId"] and initial["revision"] != changed["revision"]
    for kind,entry,file,code in (("circuit","한쪽",COMB,"E_NET_VERIFY"), ("clock",PROFILE,CLOCK,"E_CLOCK_VERIFY")):
        artifact = w / file
        before = artifact.read_bytes()
        job = ["build-"+kind, BOARD, entry]
        reject("E_", *job, file, *LINK)
        assert artifact.read_bytes() == before
        reject("E_REVISION", *job, "금지.v", *LINK[:-1], "다른.ons")
        reject("E_ARGUMENT", *job, "금지.v", "--library", PACKAGE)
        reject("E_ARGUMENT", *job, "금지.v", *LINK, "--lock", LOCK)
        reject("E_ARGUMENT", *job, *LINK)
        assert not (w / "금지.v").exists()
        (w / "불일치.v").write_bytes(before + b"\n")
        reject(code, "verify-"+kind, BOARD, entry, "불일치.v", *LINK)
    reject("E_NET_INPUT", "sim-circuit", BOARD, "한쪽", "0b10", "0b0", "0b0", "0b0", *LINK)
    reject("E_CLOCK_TIME", "sim-clock", BOARD, PROFILE, "겹침.wave", *LINK)
    for name in ("netlist", "sim-circuit", "build-circuit", "verify-circuit",
                 "map-clock", "sim-clock", "build-clock", "verify-clock", "unpack"):
        reject("E_ARGUMENT", name)
    return rejected


def run(w, binary):
    prepare(w, binary)
    hardware = json.loads(cli(w,"netlist",BOARD,"한쪽",*LINK))
    chart = json.loads(cli(w,"map-clock",BOARD,PROFILE,*LINK))
    assert [r["name"] for r in chart["registers"]] == ["파랑점수","노랑점수","대기중"]
    assert [r["width"] for r in chart["registers"]] == [3,3,1]
    assert chart["sha256"] == digest(w / CLOCK) and hardware["sha256"] == digest(w / COMB)
    assert any(g["unit"] > 0 and g["id"] for g in hardware["logic"])
    # The previous portable compiler supported "build --circuit" already.
    for index,exe in enumerate((OLD, binary)):
        old = w / f"before{index}.v"
        cli(w, "build", BOARD, old, "--circuit", "한쪽", *LINK, exe=exe)
        assert old.read_bytes() == (w / COMB).read_bytes()
    for x,locked,a,b in product(range(8),range(2),range(2),range(2)):
        out = cli(w,"sim-circuit",BOARD,"한쪽",f"0b{x:03b}", LABELS[locked],LABELS[a],LABELS[b],*LINK)
        assert int(out) == expected(x,0,locked,a,b)[0]
    (w/"겹침.wave").write_bytes((w/WAVE).read_bytes()+b"\n0 0 0 0 0b0 0b0\n")
    errors = controls(w)
    soft = compare_program(w)
    evidence, _ = observe(w)
    return dict(binary=digest(binary), net=hardware, clock=chart, controls=errors, combinational=64,
                files={k:digest(w/k) for k in (PACKAGE,LOCK,CLOCK,COMB)}, **soft, **evidence)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    for exe, name in [(EXE, "development"),(RELEASE,"distribution")]:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            record = run(Path(d), exe)
        if name == "distribution":
            assert record == dict(read(OUT/"development.json"), binary=digest(exe))
        if "--record" in sys.argv:
            driver.sealed(OUT/(name+".json"),record)
        assert record == read(OUT/(name+".json"))
        print("PASS",name,record["calls"],record["inputs"],len(record["controls"]),flush=True)
