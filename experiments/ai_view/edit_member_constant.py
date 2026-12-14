"""Create a checked candidate by changing the shared constant that supplied a selected member."""
import argparse
import json
from pathlib import Path
import subprocess

from operand_history import constant_origin, explain
from omnis_view import Window, bind_command


def edit(capture, package, member, new, destination, *, digest=None, expected=None, entry=None):
    with Path(capture).open("rb") as stream:
        facts=constant_origin(explain(stream,digest=digest,member_path=member),Path(package).read_bytes())
    site=facts["statement"]["id"]
    window=Window(package,site,False,dependencies=False)
    selected=window.select(site,facts["packageRevision"])
    if str(window.literal_value(selected))!=facts["value"]:
        raise ValueError("기록의 옛값과 선택한 상수의 값이 다릅니다.")
    command=bind_command(window,{"new":new},selected)
    receipt=window.publish(command,destination,expected_output=expected,entry=entry)
    return {"captureSha256":facts["captureSha256"],"base":facts["packageRevision"],
            "memberPath":facts["path"],"old":facts["value"],**receipt}


if __name__=="__main__":
    p=argparse.ArgumentParser(description="선택한 칸의 공유 상수 선언을 고쳐 별도 후보를 만듭니다. 같은 선언의 모든 사용처에 적용됩니다.")
    p.add_argument("capture",type=Path)
    p.add_argument("package",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--member",action="append",required=True)
    p.add_argument("--new",type=int,required=True)
    p.add_argument("--sha256")
    p.add_argument("--expect-output")
    p.add_argument("--entry")
    args=p.parse_args()
    try:
        receipt=edit(args.capture,args.package,args.member,args.new,args.destination,
                     digest=args.sha256,expected=args.expect_output,entry=args.entry)
        print(json.dumps(receipt,ensure_ascii=False))
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        p.exit(1,str(error)+"\n")
