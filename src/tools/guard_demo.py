"""A local, opt-in fee editing exercise using a real Omnis package."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from guard_review import GuardReview, Reject, fingerprint
from where_review import public_settings

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "examples/review/자리요금.omni"
SEATS = ("실내요금", "테라스요금")


def open_demo(exe, home, folder):
    """Compile checked-in dependencies and pin the public inputs for this copy."""
    def invoke(*args):
        job = subprocess.run([exe,*map(str,args)],capture_output=True,timeout=60)
        if job.returncode or job.stderr:
            raise RuntimeError(job.stderr.decode("utf8"))

    def build(source):
        image = home / (source.stem+".obc")
        invoke("build",source,image)
        return image

    lib = ROOT / "src/stdlib"
    witness = home / "갈림.omni"
    witness.write_bytes((ROOT/"src/bootstrap/구별입력.omni").read_bytes().rstrip()+b"\n\n"+
                        (lib/"evidence/갈림.omni").read_bytes())
    package,examples = home/"자리요금.ons",home/"원본.examples"
    invoke("pack",package,SOURCE)
    revision = json.loads(package.read_bytes())["revision"]
    options = []
    for people in (0,1,8):
        for seat in SEATS:
            options.extend(["--case",seat,"--arg",people])
    invoke("pin-examples",package,revision,examples,*options)
    return GuardReview(exe,build(lib/"aim/목표.omni"),build(witness),package,revision,
                       examples,fingerprint(examples),folder,image=build(lib/"filters/조건선택.omni"),
                       by_condition=True,writable=public_settings(package),
                       guard=build(lib/"contracts/유지계약.omni"))


def preview(editor, fee):
    listing = editor.act(dict(tool="list"))
    goals = [dict(entry=SEATS[0],op=">=",bound="0",value="0"),
             dict(entry=SEATS[1],op="=",bound="0",value="0"),
             dict(entry=SEATS[1],op=">",bound="0",value=fee)]
    offer = editor.act(dict(tool="seek",goals=goals))
    if len(offer["후보"])!=1:
        raise Reject("E_CHOICE")
    selected = offer["후보"][0]
    names = [listing["위치"][n-1][1] for n in selected["sites"]]
    if names != ["테라스::일행요금"]:
        raise Reject("E_SCOPE")
    changed = dict(offer["바뀐예시"])
    if changed != {4:fee,6:fee} or offer["유지예시"] != [1,2,3,5]:
        raise Reject("E_STATE")
    print("\n일행당 요금   ·   한 번에 한 팀을 받습니다.\n")
    for i,seat,args,kind,old in listing["예시"]:
        after = changed.get(i,old)
        verb = "변경" if i in changed else "유지"
        print(f"  {verb}    {seat}   {args[0]}명    {old}원 → {after}원")
    print(f"\n수정할 함수는 {names[0]}입니다. 실내 쪽의 동명 함수는 유지합니다.")
    print("공개된 여섯 예시를 검사했습니다. 원본은 그대로 남습니다.")
    return selected["candidate"]


def main():
    parser = argparse.ArgumentParser(description="테라스 요금을 고치고 실내 요금은 그대로 두기")
    parser.add_argument("--exe",type=Path,default=ROOT/"build/first/omnis.exe",help="옴니스 실행기")
    parser.add_argument("--folder",type=Path,default=ROOT/"build/seat-example",help="확정한 사본을 둘 폴더")
    args = parser.parse_args()
    if not args.exe.is_file():
        print("옴니스 실행기를 찾지 못했습니다. BUILD.md의 1단계를 확인해 주세요.",file=sys.stderr)
        return 2
    dest = args.folder/"reviewed.ons"
    if dest.exists():
        print("기존 사본을 보존했습니다. --folder 로 다른 폴더를 지정해 주세요.",file=sys.stderr)
        return 2
    try:
        print("테라스에 손님이 있을 때만 일행당 한 번 요금을 받습니다. 실내는 무료입니다.")
        fee = input("얼마를 받을까요? Enter를 누르면 500원입니다.  ").strip() or "500"
        if fee == "0":
            print("이미 무료입니다. 사본을 만들지 않았습니다.")
            return 0
        if not re.fullmatch("[1-9][0-9]{0,2047}",fee):
            print("원 단위로 양의 정수를 입력해 주세요. 예를 들어 1500입니다.",file=sys.stderr)
            return 2
        args.folder.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory() as tmp:
            editor = open_demo(args.exe.resolve(),Path(tmp),args.folder)
            candidate = preview(editor,fee)
            if input("사본을 만들려면 저장 또는 save를 입력하세요. Enter는 취소입니다.  ").strip() not in ("저장","save"):
                print("저장하지 않았습니다.")
                return 0
            evidence = editor.act(dict(tool="apply",candidate=candidate))
            print("사본을 만들었습니다.",editor.destination)
            print("판본",evidence["revision"])
        return 0
    except (EOFError,KeyboardInterrupt):
        print("\n입력이 중단됐습니다.")
        return 1
    except (OSError,RuntimeError,ValueError,subprocess.TimeoutExpired) as err:
        print("사본을 만들지 못했습니다.",str(err),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
