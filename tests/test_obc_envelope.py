"""Check the streamed OBC1 envelope independently of bytecode validation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
import tempfile

from source_fixture import fixed_id, pin
from test_bootstrap_hash import MAGIC, ROOT, SOURCE, call, write
from test_fold_file import GENERIC, SIMPLE, command, hash_value


PRIOR = ROOT / "output/fold-file-0.23"
ENTRIES = ["SHA256::본문검사시작", "SHA256::본문검사읽기", "SHA256::본문검사완료"]


def envelope(body):
    return body + sha256(body).hexdigest().encode("ascii")


def expected(data):
    if len(data) < 72 or not data.startswith(MAGIC):
        return "E_OBC_HEADER"
    trailer = data[-64:]
    if any(c not in b"0123456789abcdef" for c in trailer):
        return "E_SHA_DIGIT"
    digest = sha256(data[:-64]).hexdigest()
    return digest if digest.encode("ascii") == trailer else "E_SHA_MISMATCH"


def verify(exe, program, target, *, strict=True, mode=None):
    data = target.read_bytes()
    want = expected(data)
    args = command(exe, program, ENTRIES, target, mode)
    if strict:
        args.append("--require-ok")
    proc = subprocess.run(args, capture_output=True, timeout=420)
    assert proc.returncode == int(strict and want.startswith("E_")), (proc.returncode, proc.stderr, want)
    doc = json.loads(proc.stdout)
    early = data[:len(MAGIC)] != MAGIC[:min(len(data), len(MAGIC))]
    assert doc["phase"] == ("step" if early else "finish")
    n = min(len(data), 512) if early else len(data)
    assert doc["bytesRead"] == n and doc["chunks"] == (n + 511) // 512
    if want.startswith("E_"):
        assert doc["root"]["tag"] == "err" and doc["root"]["payload"]["value"] == want, doc
    else:
        assert hash_value(doc) == want
    return want, proc


def build_package(exe, folder, source, namespace, basename):
    raw = folder / (basename + ".omni")
    package = folder / (basename + ".ons")
    image = folder / (basename + ".obc")
    raw.write_text(pin(source, namespace, 0, True), encoding="utf8")
    call(exe, "pack", package, raw)
    call(exe, "build", package, image)
    call(exe, "check", image)
    return package, image


def score_program(count):
    # Every generated function contributes to the observed entry result.
    rows = [f"{i} 함수 점수{i}\n{i}-1 입력 x 종류:정수\n{i}-2 출력 정수\n{i}-3 반환 x+{i}\n"
            for i in range(1, count + 1)]
    entry = count + 1
    rows.append(f"{entry} 함수 주함수\n{entry}-1 출력 정수\n{entry}-2 변수 합 종류:정수 값:0\n")
    rows.extend(f"{entry}-{i+2} 바꾸기 대상:합 값:합+점수{i}(1)\n" for i in range(1, count + 1))
    rows.append(f"{entry}-{count+3} 반환 합\n")
    return "".join(rows)


def suite(exe, folder, out, probe):
    release = exe.name == "omnis.exe"
    package, image = build_package(exe, folder, SOURCE.read_text(encoding="utf8"), "bootstrap/sha256", "파일지문")
    source = json.loads(package.read_bytes())
    old_package = PRIOR / package.name
    old = json.loads(old_package.read_bytes())
    assert source["packageId"] == old["packageId"]
    nodes = {node["id"]: node for node in source["nodes"]}
    changed = [node["id"] for node in old["nodes"] if nodes[node["id"]] != node]
    assert changed == [fixed_id("bootstrap/sha256/0/13-10")]
    exports = call(exe, "exports", package, "--ids").stdout
    assert len(json.loads(exports)) == 3 and exports == call(exe, "exports", old_package, "--ids").stdout
    rng = Random(751)
    temp = folder / "fixture.bin"
    valid_sizes = [8, 55, 56, 448, 449, 511, 512, 513, 575, 576, 1023, 1024, 1025, 4097]
    if release:
        valid_sizes = sorted(set(range(8, 72)) | set(valid_sizes) | {447, 577, 4095, 4096})
    for n in valid_sizes:
        temp.write_bytes(envelope(MAGIC + rng.randbytes(n - 8)))
        verify(exe, image, temp)
    sealed = envelope(MAGIC + rng.randbytes(1024))
    invalid = {"empty": b"", "prefix": MAGIC[:7], "missing": MAGIC, "short": MAGIC+b"0"*63,
               "zero": sealed[:-64]+b"0"*64, "upper": sealed[:-64]+sealed[-64:].upper(),
               "digit": sealed[:-1]+b"?", "truncated": sealed[:-1],
               "payload": sealed[:9]+bytes([sealed[9]^1])+sealed[10:]}
    for i in range(8):
        invalid[f"magic-{i}"] = sealed[:i] + bytes([sealed[i]^1]) + sealed[i+1:]
    outcomes = {}
    for name, data in invalid.items():
        temp.write_bytes(data)
        kind, strict = verify(exe, image, temp)
        assert kind.startswith("E_")
        assert strict.stdout == verify(exe, image, temp, strict=False)[1].stdout
        outcomes[name] = kind
    temp.write_bytes(envelope(MAGIC))
    assert verify(exe, image, temp)[0] == sha256(MAGIC).hexdigest()
    bad_image = folder / "empty-body.obc"
    bad_image.write_bytes(temp.read_bytes())
    assert b"E_OBC" in call(exe, "check", bad_image, code=2).stderr
    for form in (SOURCE, package):
        verify(exe, form, temp)
    args = command(exe, image, ENTRIES, temp)
    for extra in (["--unknown"], ["--require-ok", "--require-ok"]):
        call(*args, *extra, code=2)
    assert b"E_FILE_GRANT" in call(*command(exe, image, ENTRIES, folder/"absent"), "--require-ok", code=2).stderr
    nested = folder / "nested.omni"
    nested.write_text(SIMPLE.replace("3-2 output result<text,text>", "3-2 output result<result<text,text>,text>")
                      .replace('ok("done")', 'ok(result<text,text>.err("inside"))'), encoding="utf8")
    ans = json.loads(call(*command(exe, nested, GENERIC, temp), "--require-ok").stdout)["root"]
    assert ans["tag"] == "ok" and ans["payload"]["tag"] == "err"
    if release:
        busy = SIMPLE.replace("2-4 return ok(prev+file.chunk_length(part))",
                              "2-4 loop mode:times count:2000000\n2-4-1 const n value:1\n2-5 return ok(prev)")
        nested.write_text(busy, encoding="utf8")
        failed = call(*command(exe, nested, GENERIC, temp), "--require-ok", code=3)
        assert b"E_RESOURCE" in failed.stderr and not failed.stdout
    targets = {"self": image, "prior": PRIOR / image.name}
    if release:
        count = 512
        _, score = build_package(exe, folder, score_program(count), "bootstrap/score-catalog", "점수표")
        assert int(call(exe, "run", score).stdout) == sum(i+1 for i in range(1, count+1))
        targets["score"] = score
    real = {}
    for label, target in targets.items():
        digest, _ = verify(exe, image, target)
        real[label] = {"bytes": target.stat().st_size, "bodySha256": digest, "fileSha256": sha256(target.read_bytes()).hexdigest()}
    if release:
        prior_result = call(exe, "result-tree", PRIOR/image.name, "SHA256::실행파일지문검사", "--read-file", targets["prior"], code=3)
        assert b"E_RESOURCE" in prior_result.stderr
    audits = {}
    if probe:
        host = ROOT / "build/omnis-file-probe.exe"
        for mode, target, program in (("no-host-sha", targets["score"], SOURCE), ("short-chunks", targets["prior"], image)):
            _, proc = verify(host, program, target, mode=mode)
            rows = [json.loads(line) for line in proc.stderr.splitlines() if line.startswith(b"{")]
            assert rows[-1]["acquired"] == rows[-1]["closed"] == 1 and rows[-1]["remaining"] == 0
            if mode == "no-host-sha":
                assert rows[0] == {"hostShaAttempts": 0}
            audits[mode] = rows
        for mode, error in (("read-second", b"E_FILE_READ"), ("early-end", b"E_FILE_READ"), ("close", b"E_FILE_GRANT_CLOSE")):
            proc = call(*command(host, image, ENTRIES, targets["prior"], mode), "--require-ok", code=2)
            assert error in proc.stderr and not proc.stdout
            audits[mode] = json.loads(proc.stderr.splitlines()[-1])
    if out:
        out.mkdir(parents=True, exist_ok=True)
        for path in (package, image, *([targets["score"]] if release else [])):
            (out / path.name).write_bytes(path.read_bytes())
        write(out / "verification.json", {"runtime": sha256(exe.read_bytes()).hexdigest(), "sourceRevision":source["revision"],
             "retainedIds":len(old["nodes"]), "changedIds":changed,
             "bodySizes":valid_sizes, "invalid":outcomes, "real":real, "host":audits})
    print(f"PASS {exe.name}: {len(valid_sizes)} sizes, {len(outcomes)} invalid envelopes, {len(real)} real images, {len(audits)} host cases")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--probe", action="store_true")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        suite(args.exe.resolve(), Path(tmp), args.out, args.probe)
