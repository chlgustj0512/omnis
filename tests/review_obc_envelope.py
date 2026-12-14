"""Compare two implementations of the same stored body-digest check on real images."""
from hashlib import sha256
import json
from statistics import median

from review_fold_file import sample
from test_obc_envelope import ENTRIES, PRIOR, ROOT, command, hash_value, write


def main():
    exe = ROOT / "build/omnis.exe"
    out = ROOT / "output/obc-envelope-0.23"
    old = PRIOR / "파일지문.obc"
    image = out / old.name
    rows = {}
    for key, path in (("small", ROOT/"output/bootstrap-hash-0.23"/old.name), ("prior", old), ("large", out/"점수표.obc")):
        raw = path.read_bytes()
        digest = sha256(raw[:-64]).hexdigest()
        assert digest.encode() == raw[-64:]
        trials = {"single": [], "streamed": []}
        commands = {"single":[exe, "result-tree", old, "SHA256::실행파일지문검사", "--read-file", path],
                    "streamed":[*command(exe, image, ENTRIES, path), "--require-ok"]}
        for i in range(3):
            for mode in (commands if i % 2 == 0 else reversed(commands)):
                code, stdout, stderr, stats = sample(commands[mode])
                if mode == "single" and key != "small":
                    assert code == 3 and b"E_RESOURCE" in stderr and not stdout
                    stats["outcome"] = "E_RESOURCE"
                else:
                    assert code == 0 and not stderr
                    doc = json.loads(stdout)
                    if mode == "single":
                        assert doc["root"]["tag"] == "ok"
                        doc = {"root":doc["root"]["payload"], "phase":"finish"}
                    assert hash_value(doc) == digest
                    stats["outcome"] = "verified"
                trials[mode].append(stats)
        rows[key] = {"bytes":len(raw), "bodySha256":digest, "runs":trials,
            "median":{mode:{k:median(row[k] for row in data) for k in ("ms","peakWorkingSet")}
                      for mode,data in trials.items()}}
    write(out/"costs.json", {"runtime":sha256(exe.read_bytes()).hexdigest(), "files":rows})
    print("PASS 3 images, 2 implementations, 3 processes per condition")


if __name__ == "__main__":
    main()
