"""Run the official Unicode 16 NFC vectors through the compiled Omnis normalizer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LEX = ROOT / "src/bootstrap/lex"
VECTORS = ROOT / "tests/data/NormalizationTest-16.0.0.txt.gz"
OFFICIAL_SHA = "d811971453e7075e1ad56fb1b301eece5aa80757b81f6156e74a1bfb3ae5ceb1"


def load_vectors():
    raw = gzip.decompress(VECTORS.read_bytes())
    assert sha256(raw).hexdigest() == OFFICIAL_SHA
    items = {}
    count = 0
    for line in raw.decode("utf8").splitlines():
        fields = line.partition("#")[0].strip().split(";")
        if len(fields) < 5:
            continue
        columns = [tuple(int(c,16) for c in col.split()) for col in fields[:5]]
        for index, value in enumerate(columns):
            expected = columns[1 if index < 3 else 3]
            assert items.setdefault(value, expected) == expected
        count += 1
    return count, list(items.items())


def verify_chunk(exe, image, vectors):
    rows = [[*key, -1, *value] for key, value in vectors]
    arg = json.dumps(rows, separators=(",",":"))
    proc = subprocess.run([exe,"run",image,"글자분석::이름시험","--arg",arg],capture_output=True,timeout=90)
    if proc.returncode == 3 and b"E_RESOURCE" in proc.stderr and len(rows)>1:
        mid = len(rows)//2
        return verify_chunk(exe,image,vectors[:mid]) + verify_chunk(exe,image,vectors[mid:])
    assert proc.returncode == 0, proc.stderr.decode("utf8","replace")
    failed = int(proc.stdout)
    assert failed == 0, (failed, vectors[failed-1])
    return len(rows)


def identity_ranges(excluded):
    start = None
    for cp in range(0x110001):
        allowed = cp < 0x110000 and not 0xD800 <= cp <= 0xDFFF and cp not in excluded
        if start is not None and (not allowed or cp-start == 1500):
            yield start, cp-start
            start = None
        if start is None and allowed:
            start = cp


def verify_identity(exe, image, span):
    first, count = span
    proc = subprocess.run([exe,"run",image,"글자분석::단독시험","--arg",str(first),"--arg",str(count)],
                          capture_output=True,timeout=90)
    if proc.returncode == 3 and b"E_RESOURCE" in proc.stderr and count>1:
        mid = count//2
        return verify_identity(exe,image,(first,mid)) + verify_identity(exe,image,(first+mid,count-mid))
    assert proc.returncode == 0 and int(proc.stdout) == -1, (span,proc.stderr,proc.stdout)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str(LEX))
    from generate_tables import render, render_keywords
    assert render().encode() == (LEX/"유니코드표.omni").read_bytes()
    assert render_keywords().encode() == (LEX/"문장종류.omni").read_bytes()
    exe = ROOT/"build/omnis.exe"
    test_count, vectors = load_vectors()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        src, image = (Path(tmp)/n for n in ("검사.omni","검사.obc"))
        inputs = [LEX/"이름정규화.omni", LEX/"유니코드표.omni", ROOT/"tests/nfc_vectors.omni"]
        src.write_bytes(b"\n".join(p.read_bytes() for p in inputs))
        subprocess.run([exe,"build",src,image],capture_output=True,check=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            tested = sum(pool.map(lambda chunk:verify_chunk(exe,image,chunk),
                                  (vectors[i:i+60] for i in range(0,len(vectors),60))))
            listed = {value[0] for value,_ in vectors if len(value) == 1}
            others = sum(pool.map(lambda span:verify_identity(exe,image,span), identity_ranges(listed)))
    assert tested == len(vectors)
    assert len(listed) + others == 0x110000 - 0x800
    record = {"unicodeVersion":"16.0.0","suiteSha256":OFFICIAL_SHA,"testLines":test_count,
              "listedNfcComparisons":5*test_count,"distinctInputsVerified":tested,
              "listedSingletons":len(listed),"otherSingletonsUnchanged":others,"allUnicodeScalars":len(listed)+others,
              "runtime":sha256(exe.read_bytes()).hexdigest()}
    if args.out:
        args.out.parent.mkdir(exist_ok=True,parents=True)
        args.out.write_text(json.dumps(record,indent=2),encoding="utf8")
    print(json.dumps(record))


if __name__ == "__main__":
    main()
