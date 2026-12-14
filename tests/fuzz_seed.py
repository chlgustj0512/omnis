"""Bounded deterministic malformed-input smoke testing; not a fuzzing proof."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")
exe = ROOT / "build/omnis.exe"
rng = random.Random(20261029)
seeds = [p.read_bytes() for p in sorted((ROOT / "examples").glob("*.omni"))]
collections = (ROOT / "examples/collections/점수판.omni").read_bytes()
records = (ROOT / "examples/records/선수.omni").read_bytes()
atoms = [b"(", b")", b'"', b"`", b"\\", b"\n", b":", b"=", b"@", b"\0", b"\xff",
         b"1-", b"99999999999999999999", b"value:", "반환".encode(), b"\xef\xbb\xbf"]
results = []
with tempfile.TemporaryDirectory(prefix="omnis-fuzz-", dir=ROOT / "tmp") as directory:
    path = Path(directory) / "mutated.omni"
    for i in range(240):
        if i < 160:
            data, tokens = bytearray(seeds[i % len(seeds)]), atoms
        elif i < 200:
            data, tokens = bytearray(collections), [*atoms, b"[", b"]", b",", b"loop", b"items:", b"break"]
        else:
            data, tokens = bytearray(records), [*atoms, b".", b"record", b"field", b"copy(", b"<>", b","]
        for _ in range(1 + i % 5):
            position = rng.randrange(len(data) + 1)
            action = rng.randrange(3)
            if action == 0:
                data[position:position] = rng.choice(tokens)
            elif action == 1:
                del data[position:position + rng.randrange(1, 9)]
            else:
                data[position:position + rng.randrange(1, 5)] = rng.choice(tokens)
        path.write_bytes(data)
        try:
            run = subprocess.run([str(exe), "run", str(path)], capture_output=True, timeout=5)
            run.stdout.decode("utf-8", errors="strict")
            run.stderr.decode("utf-8", errors="strict")
            passed = run.returncode in (0, 2, 3)
            if run.returncode:
                passed = passed and b" E_" in run.stderr and not run.stdout
            result = {"case": i, "exit": run.returncode, "passed": bool(passed)}
        except (subprocess.TimeoutExpired, UnicodeDecodeError) as error:
            result = {"case": i, "passed": False, "error": str(error)}
        results.append(result)
        if not result["passed"]:
            (ROOT / "build/fuzz-failure.omni").write_bytes(data)
            break
report = {"seed": 20261029, "cases": len(results), "passed": all(x["passed"] for x in results),
          "sha256": hashlib.sha256(exe.read_bytes()).hexdigest(), "results": results,
          "limits": "기존 예제 변형 160개, 목록·반복 40개, 선수 묶음 40개의 종료 상태와 시간초과를 검사한다."}
(ROOT / "build/fuzz-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"{'PASS' if report['passed'] else 'FAIL'}: {len(results)} malformed-input cases")
raise SystemExit(0 if report["passed"] else 1)
