"""Check bootstrap target selections against independent expected answers."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run


# Each column is the first supported profile. Earlier profiles must refuse
# the program before publishing machine code, even when the host can run it.
CASES = (
    ("targets/frames/전달예제", {"순서": "성공(7)"}),
    ("states/센서", {
        "영점": "성공(확인(있음(0)))", "빈칸": "성공(확인(없음))",
        "대기중": '성공(미확인("응답 대기"))', "끊김": '실패("연결 끊김")',
    }),
    ("rom/글자예제", {"한글시작": "있음(234)", "끝너머": "없음"}),
)
PROFILES = ("core", "states", "rom")


def check(tool, home, profile):
    level = PROFILES.index(profile)
    images = {}
    for required, (name, cases) in enumerate(CASES):
        source = ROOT / "src" / (name + ".omni")
        for entry, answer in cases.items():
            assert run(tool, "run", source, entry) == answer, (tool, entry)
            for suffix in (".bin", ".elf"):
                path = home / (entry + suffix)
                command = (tool, "build", source, path, "--rv64", entry)
                if required > level:
                    run(*command, error="E_RV_TYPE" if profile == "core" else "E_RV_OP")
                    assert not path.exists(), (tool, entry)
                    continue
                run(*command)
                assert run(tool, "run-rv64", path) == answer, (tool, path)
                if suffix == ".elf":
                    info = json.loads(run(tool, "inspect-rv64", path))
                    assert info["machine"] == 243
                    if entry == "대기중":
                        # Old boards initialize the text in RAM. The ROM
                        # profile must preserve the second loadable segment.
                        assert info["format"] == ("omnis-elf/2" if profile == "rom" else "omnis-elf/1")
                images[path.name] = digest(path)
    return images


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tools", type=Path, nargs="+")
    cli.add_argument("--profile", choices=PROFILES, default="rom")
    cli.add_argument("--same-images", action="store_true", help="require byte identity across equivalent builds")
    args = cli.parse_args()
    reference = None
    for tool in args.tools:
        with TemporaryDirectory() as folder:
            actual = check(tool, Path(folder), args.profile)
        if args.same_images and reference is not None:
            assert actual == reference, tool
        reference = actual
    print(f"기기 변환 · {args.profile}, 실행기 {len(args.tools)}개, 각 {len(actual)}개 실행, "
          f"{2 * sum(len(cases) for _, cases in CASES) - len(actual)}개 저장 전 거절")
