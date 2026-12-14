"""Build executable OBC with the Omnis lowerer and compare with the seed."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/bootstrap/lower"))
from build_expr import EXE, LINKER, compile_program, prepare, run

EXAMPLES = ROOT / "examples"
PAD = ROOT / "output/bit-inference-0.23/패드원본.ons"
SCORE = EXAMPLES / "numbers/절반이상승리.omni"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def equivalent(src, work, compiler, build=compile_program):
    target = work / "own.obc"
    reference = work / "seed.obc"
    info = build(src, target, compiler=compiler)
    run([EXE, "build", src, reference])
    assert target.read_bytes() == reference.read_bytes(), (src, digest(target), digest(reference))
    return {**info, "bytes": target.stat().st_size, "sha256": digest(target)}


def output(exe, image, args):
    p = subprocess.run([exe, "run", image, *args], capture_output=True, timeout=30)
    return p.returncode, (p.stderr if p.returncode else p.stdout).decode().strip()


def run_examples(work, compiler, out, build=compile_program):
    fixtures = sorted(EXAMPLES.glob("0?-*.omni"))
    assert len(fixtures) == 5
    cases = [(src, [([], value)]) for src, value in zip(fixtures[:4], ["5", "참", "10", str(2**100)], strict=True)]
    cases.extend([
        (fixtures[4], [([], ("E_ZERO_DIVIDE", 3, "1-2"))]),
        (SCORE, [([], "참"), (["기록충족", "--arg", "0", "--arg", "0"], "거짓"),
                 (["기록충족", "--arg", "1", "--arg", "2"], "참"),
                 (["기록충족", "--arg", "1", "--arg", "3"], "거짓")]),
        (PAD, [([], "성공(있음(9))"), (["연습::읽기"], "17"),
               (["경기::읽기", "--arg", "0b00000011", "--arg", "0"], "성공(없음)"),
               (["경기::읽기", "--arg", "0b00000000", "--arg", "7"], '실패("E_RANGE")')]),
        (EXAMPLES / "values/연락처.omni", [([], "등록된 연락처 없음"), (["실패예제"], "조회 요청 실패")]),
        (EXAMPLES / "tasks/한칸전달.omni", [([], "성공(7)")]),
        (EXAMPLES / "records/선수.omni", [([], "30")]),
    ])
    # The wrong evaluation order raises before returning. A second case also
    # pins how a failing expression's physical line is carried through a group.
    src = work / "갈래.omni"
    src.write_text('''1 function main
1-1 input x type:boolean
1-2 output boolean
1-3 return x or (
      (1 /
        0) = 0)
2 function unknownTest
2-1 output logic
2-2 return 논리.모름 그리고 false
3 function difference
3-1 input a type:integer
3-2 input b type:integer
3-3 output integer
3-4 return a-b
4 function passed
4-1 output integer
4-2 return difference(b:3,a:12)
''', encoding="utf8")
    cases.append((src, [(["main", "--arg", "true"], "참"),
                        (["main", "--arg", "false"], ("E_ZERO_DIVIDE", 5, "1-3")),
                        (["unknownTest"], "거짓"), (["passed"], "9")]))
    contextual = work / "폭이정해진칸.omni"
    contextual.write_text('''1 함수 주함수
1-1 출력 부호정수<4>
1-2 반환 -8
2 함수 명시폭
2-1 출력 부호정수<4>
2-2 반환 부호정수<4>.만들기(-8)
''', encoding="utf8")
    cases.append((contextual, [([], "-8"), (["명시폭"], "-8")]))
    same = work / "같은문장.omni"
    same.write_text('''1 함수 일반
1-1 출력 정수
1-2 반환 1
2 함수 좁은칸
2-1 출력 무부호정수<2>
2-2 반환 1
3 함수 첫칸
3-1 입력 점수 종류:정수
3-2 입력 부록 종류:정수
3-3 출력 정수
3-4 반환 점수
4 함수 둘째칸
4-1 입력 부록 종류:정수
4-2 입력 점수 종류:정수
4-3 출력 정수
4-4 반환 점수
''', encoding="utf8")
    cases.append((same, [(["일반"], "1"), (["좁은칸"], "1"),
                         (["첫칸", "--arg", "3", "--arg", "9"], "3"),
                         (["둘째칸", "--arg", "3", "--arg", "9"], "9")]))
    results = {}
    engines = [EXE, ROOT / "build/omnis-debug.exe", ROOT / "build/omnis-gc-stress.exe"]
    for i, (source, expectations) in enumerate(cases):
        folder = work / str(i)
        folder.mkdir()
        row = equivalent(source, folder, compiler, build)
        if source == same:
            assert row["reused"] == 2 and row["generated"] == 2
        image = folder / "own.obc"
        verified = []
        for args, want in expectations:
            for exe in engines:
                for artifact in (source, image):
                    status, text = output(exe, artifact, args)
                    if isinstance(want, str):
                        assert status == 0 and text == want, (source, args, want, status, text)
                    else:
                        code, line, address = want
                        assert status != 0 and f":{line} [{address}] {code}" in text, (artifact, text)
            verified.append([args, want])
        results[source.name] = {**row, "cases": verified}
        if source == SCORE:
            (out / "절반이상승리.obc").write_bytes(image.read_bytes())
    invalid = work / "잘못된합.omni"
    invalid.write_text('1 function main\n1-1 output integer\n1-2 return 1 + "둘"\n', encoding="utf8")
    dest = work / "invalid.obc"
    try:
        build(invalid, dest, compiler=compiler)
    except ValueError as exc:
        assert "E_TYPE" in str(exc) and "[1-2]" in str(exc) and not dest.exists(), str(exc)
    else:
        raise AssertionError("ill-typed source was published")
    dest.write_bytes(b"prior candidate")
    try:
        build(SCORE, dest, compiler=compiler)
    except ValueError:
        assert dest.read_bytes() == b"prior candidate"
    else:
        raise AssertionError("existing candidate was overwritten")
    budget = work / "계산예산.omni"
    uid = "21ab7d6f-e313-4ce0-8db8-9126909a91b7"
    budget.write_text("1 function main\n1-1 output integer\n1-2 var x type:integer value:0\n"
                      "1-3 loop mode:times count:600000\n"
                      f'1-3-1 set @id:"{uid}" target:x value:x+1\n1-4 return x\n', encoding="utf8")
    limited = work / "bounded"
    limited.mkdir()
    budget_info = equivalent(budget, limited, compiler, build)
    for artifact in (budget, limited / "own.obc"):
        status, message = output(EXE, artifact, [])
        assert status == 3 and ":5 [1-3-1] E_RESOURCE" in message and uid in message, message
    return {"programs": results, "runtimes": {e.name: digest(e) for e in engines},
            "runtimeBudget": {**budget_info, "code": "E_RESOURCE", "path": "1-3-1", "line": 5, "id": uid},
            "rejections": ["E_TYPE at 1-2 before publication", "existing candidate preserved"]}


def corpus(work, compiler, reference, build=compile_program):
    files = sorted(EXAMPLES.rglob("*.omni")) + sorted(EXAMPLES.rglob("*.ons"))
    files += [ROOT / "src/bootstrap/bind/형식추론.omni", ROOT / "src/bootstrap/bind/이름연결.omni",
              ROOT / "tests/binding_shapes.omni", PAD]
    passed, exclusions = {}, {}
    for i, src in enumerate(files):
        name = src.relative_to(ROOT).as_posix()
        # A library client on its own can be rejected by the normal build.
        folder = work / str(i)
        folder.mkdir()
        oracle = subprocess.run([reference, "build", src, folder / "control.obc"], capture_output=True)
        if oracle.returncode:
            exclusions[name] = re.search(rb"\bE_[A-Z_]+\b", oracle.stderr).group().decode()
            continue
        info = build(src, folder / "own.obc", compiler=compiler)
        actual = folder / "own.obc"
        assert actual.read_bytes() == (folder / "control.obc").read_bytes(), name
        passed[name] = {**info, "sha256": digest(actual)}
    assert exclusions == {
        "examples/circuits/패드점수.omni": "E_NAME", "examples/effects/안내판.omni": "E_NAME",
        "examples/imports/시작.omni": "E_UNSUPPORTED", "examples/modules/시작.omni": "E_NAME",
        "examples/package/시작.omni": "E_NAME", "examples/upgrades/안내판.omni": "E_NAME",
        "examples/upgrades/전광판.omni": "E_NAME",
    }, exclusions
    return {"byteIdentical": passed, "seedRejectedStandalone": exclusions,
            "reference": {"file": reference.name, "sha256": digest(reference)}}


def build_costs(work, compiler):
    records = {}
    repeated = work / "반복원문32.omni"
    repeated.write_text("".join(f"{i} 함수 점수{i}\n{i}-1 입력 점수 종류:정수\n"
                                f"{i}-2 출력 정수\n{i}-3 반환 점수-1\n" for i in range(1, 33)), encoding="utf8")
    for source in (SCORE, PAD, repeated):
        samples = {"seed": [], "fresh": [], "reused": []}
        for sample in range(3):
            engines = tuple(samples)
            order = engines[sample:] + engines[:sample]
            images = []
            for engine in order:
                destination = work / f"{source.stem}-{sample}-{engine}.obc"
                start = time.perf_counter()
                if engine == "seed":
                    run([EXE, "build", source, destination])
                else:
                    compile_program(source, destination, compiler=compiler, reuse=(engine == "reused"))
                samples[engine].append(round(1000 * (time.perf_counter() - start), 3))
                images.append(destination)
            assert len({digest(image) for image in images}) == 1
        records[source.name] = {"samplesMs": samples,
                                "medianMs": {k: statistics.median(v) for k, v in samples.items()}}
    return {"inputs": records, "compilerPreparationTimed": False, "trialsPerMode": 3}


def self_compile(work, compiler, out):
    source = work / "식생성기.omni"
    generations = [{"builtBy": "seed", "sha256": digest(compiler)}]
    prev = compiler
    for step in (2, 3):
        dest = work / f"gen-{step}.obc"
        start = time.monotonic()
        info = compile_program(source, dest, compiler=prev, reuse=(step == 3))
        assert dest.read_bytes() == prev.read_bytes(), (step, digest(prev), digest(dest))
        generations.append({"builtBy": step - 1, **info, "sha256": digest(dest),
                            "elapsedSeconds": round(time.monotonic() - start, 3)})
        prev = dest
    (out / "식생성기.obc").write_bytes(prev.read_bytes())
    example = work / "from-third"
    example.mkdir()
    info = equivalent(SCORE, example, prev)
    assert output(EXE, example / "own.obc", ["기록충족", "--arg", "0", "--arg", "0"]) == (0, "거짓")
    return {"sourceSha256": digest(source), "compilerBytes": compiler.stat().st_size,
            "generations": generations, "gameFromThirdGeneration": info}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=("examples", "corpus", "self", "time"))
    p.add_argument("--out", type=Path, default=ROOT / "output/bootstrap-expr-0.23")
    p.add_argument("--reference-exe", type=Path, default=EXE, help="corpus 대조에 사용할 기본 C 실행기")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        folder = Path(tmp)
        tool = prepare(folder)
        if args.suite == "examples":
            report = run_examples(folder, tool, args.out)
        elif args.suite == "corpus":
            report = corpus(folder, tool, args.reference_exe.resolve())
        elif args.suite == "time":
            report = build_costs(folder, tool)
        else:
            report = self_compile(folder, tool, args.out)
    report["linkerSha256"] = digest(LINKER)
    (args.out / (args.suite + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("PASS", args.suite)
