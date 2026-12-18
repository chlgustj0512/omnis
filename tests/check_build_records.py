"""Compare three freshly measured reports without accepting a new runner implicitly."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "docs/implementation"
RECORDS = {"MIGRATIONS-CHECK.json": "runner", "REFACTOR-CHECK.json": "executable",
           "REPLICATION-CHECK.json": "executable"}


def unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("E_RECORD_DUPLICATE 검사 기록에 같은 이름이 두 번 나옵니다.")
    return fields


def load(path):
    record = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if type(record) is not dict:
        raise ValueError(f"E_RECORD_FORMAT {path.name}")
    return record


def differences(before, after, path=""):
    """JSON object order is immaterial. List order, field presence and types matter."""
    if type(before) is not type(after):
        yield path
    elif isinstance(before, dict):
        for key in sorted(before.keys() | after.keys()):
            child = f"{path}/{key}"
            if key not in before or key not in after:
                yield child
            else:
                yield from differences(before[key], after[key], child)
    elif isinstance(before, list):
        if len(before) != len(after):
            yield path
        else:
            for i, (left, right) in enumerate(zip(before, after)):
                yield from differences(left, right, f"{path}/{i}")
    elif before != after:
        yield path


def compare(folder, exe, reference=REFERENCE):
    with exe.open("rb") as stream:
        actual = file_digest(stream, "sha256").hexdigest()
    issues = []
    for filename, key in RECORDS.items():
        measured, baseline = load(folder / filename), load(reference / filename)
        if measured.get(key) != actual:
            issues.append(f"E_RECORD_CAPTURE {filename} 방금 측정한 실행기와 기록이 다릅니다.")
        for path in differences(baseline, measured):
            field = path.split("/")[1]
            category = ("RUNNER" if field == key else "SOURCE" if field in ("source", "sources")
                        else "BINARY" if field == "binaries" else "RESULT")
            issues.append(f"E_RECORD_{category} {filename}{path}")
    return issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    issues = compare(args.folder, args.exe)
    if issues:
        raise SystemExit("\n".join(issues + ["검사 기록이 달라 중단합니다. 새 기록은 빌드 폴더에만 있습니다."]))
    print("세 검사 기록 일치 · 실행기, 제작 입력, 제작 결과와 관찰한 동작 대조")


if __name__ == "__main__":
    main()
