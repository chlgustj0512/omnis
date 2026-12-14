"""Check one input of two Omnis package revisions against an exact return and file-order contract."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from file_effects import read_order_contract, specified_order
from review_member_edit import (EXE, InputSnapshots, check_file_effects, differences, file_hash,
                              observe, opaque_paths, seal)


def check(original, candidate, *, exe=EXE, arguments=(), entry=None, file_order=None, expected=None,
          channel_bytes=None, chunk_bytes=None):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        packages = []
        for name,source in (("base",original),("candidate",candidate)):
            path = work/(name+".ons")
            path.write_bytes(Path(source).read_bytes())
            package = json.loads(path.read_bytes())
            packages.append((path,package["packageId"],package["revision"]))
        (base,identity,revision),(changed,other_id,new_revision) = packages
        if identity!=other_id:
            raise ValueError("같은 패키지의 두 판본을 지정하세요.")
        opts,inputs = InputSnapshots(work).options(arguments,entry,channel_bytes,chunk_bytes)
        rules = read_order_contract(file_order,revision,set()) if file_order is not None else {}
        old,baseline = observe(exe,base,revision,opts,True)
        target = specified_order(baseline,rules[None]) if rules else None
        new,actual = observe(exe,changed,new_revision,opts,True)
        wanted = json.loads(Path(expected).read_bytes()) if expected is not None else old
        if not isinstance(wanted,dict) or not isinstance(wanted.get("type"),str):
            raise ValueError("기대 반환값에는 자료형을 포함한 결과 트리가 필요합니다.")
        # Reject opaque values even when the current trace or the supplied
        # expected result serializes two different resources in the same way.
        try:
            unknown = next(opaque_paths(wanted,()),None) is not None or next(opaque_paths(new,()),None) is not None
            witness = next(differences(wanted,new),None)
        except (KeyError,AttributeError,TypeError) as error:
            raise ValueError("기대 반환값의 내부 구조가 실행 결과 트리와 맞지 않습니다.") from error
        match = not unknown and seal(wanted)==seal(new)
        returned = {"rule":"exact" if expected is not None else "unchanged",
                    "state":"unverified" if unknown else "matched" if match else "mismatch",
                    "expectedSha256":seal(wanted),"actualSha256":seal(new)}
        if not match:
            returned["firstDifference"] = witness
        report = {"format":"omnis-file-order-check/1","runtime":file_hash(exe),"packageId":identity,
                  "baseRevision":revision,"candidateRevision":new_revision,"baseSha256":file_hash(base),
                  "candidateSha256":file_hash(changed),"entry":entry,"inputs":inputs,"channelBytes":channel_bytes,
                  "chunkBytes":chunk_bytes,"return":returned,"available":match,
                  "fileEffectsPolicy":"specified-order" if target else "preserve"}
        check_file_effects(report,baseline,actual,target)
        if rules:
            report["requestedOrder"]=rules[None]
        report["checkSha256"]=seal(report)
        return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original",type=Path)
    p.add_argument("candidate",type=Path)
    p.add_argument("--entry")
    p.add_argument("--arg",dest="arguments",type=lambda s:("value",s),action="append")
    p.add_argument("--read-file",dest="arguments",type=lambda s:("file",Path(s)),action="append")
    p.add_argument("--file-order",type=Path,help="이 입력의 파일 순서 계약, 생략하면 원래 순서 유지")
    p.add_argument("--expected",type=Path,help="자료형을 포함한 기대 반환값 JSON, 생략하면 원래 반환값 유지")
    p.add_argument("--channel-bytes",type=int)
    p.add_argument("--chunk-bytes",type=int)
    args=vars(p.parse_args())
    args["arguments"]=args["arguments"] or ()
    try:
        report=check(**args)
    except (KeyError,IndexError,TypeError,ValueError,OSError,subprocess.TimeoutExpired) as error:
        p.exit(2,str(error)+"\n")
    print(json.dumps(report,ensure_ascii=False,separators=(",",":")))
    raise SystemExit(0 if report["available"] else 1)
