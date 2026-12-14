"""Change a unique signed integer literal inside a named function and publish a checked candidate."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from omnis_view import find_function, native


def replace(package, destination, name, old, new, *, module=None, base=None, expected_output=None, entry=None):
    package, destination = Path(package), Path(destination)
    if package.resolve() == destination.resolve():
        raise ValueError("원본과 다른 후보 파일을 지정하세요.")
    if entry is not None and expected_output is None:
        raise ValueError("시작 함수를 지정하면 기대 출력도 필요합니다.")
    found, uid = find_function(package, name, module)
    revision = found["revision"]
    if base is not None and base != revision:
        raise ValueError("이름을 조회한 패키지가 요청의 기준 판본과 다릅니다.")
    args = [uid,str(old),str(new)]
    with tempfile.TemporaryDirectory() as folder:
        candidate = Path(folder)/"candidate.ons"
        result = native("replace-int",package,revision,candidate,*args).strip()
        values = {"base":revision,"function":uid,"revision":result}
        if expected_output is not None:
            observed = native("run",candidate,*([entry] if entry is not None else [])).removesuffix("\n")
            if observed != expected_output:
                raise ValueError(f"기대 출력 {expected_output!r}, 실행 결과 {observed!r}")
            values["verifiedOutput"] = observed
        verified = candidate.read_bytes()
        if native("replace-int",package,revision,destination,*args).strip() != result or destination.read_bytes() != verified:
            raise ValueError("검증한 후보와 저장한 후보가 다릅니다.")
        return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("function")
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--module")
    parser.add_argument("--base",help="previously observed revision, for a saved request")
    parser.add_argument("--expect-output")
    parser.add_argument("--entry")
    a = parser.parse_args()
    try:
        result = replace(a.package,a.destination,a.function,a.old,a.new,module=a.module,base=a.base,
                         expected_output=a.expect_output,entry=a.entry)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(2,str(exc)+"\n")
    print(json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    main()
