"""Make a candidate for a direct binding named in a unique reader diagnostic."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from omnis_view import EXE, find_function, native


def report(package, function):
    r=subprocess.run([EXE,"review-readers",package,function],capture_output=True,timeout=45)
    if r.returncode not in (0,1):
        raise ValueError(r.stderr.decode().strip())
    return json.loads(r.stdout)


def diagnosed_read(package,function,revision,module):
    found,uid=find_function(package,function,module)
    review=report(package,uid)
    def same_base(data):
        if (data.get("revision"),data.get("packageId"))!=(revision,found["packageId"]):
            raise ValueError("조회한 패키지 판본이 요청과 다릅니다.")
    same_base(found)
    same_base(review)
    hits=review["findings"]+review["conditional"]
    if len(hits)!=1 or "binding" not in hits[0]:
        raise ValueError("직접 읽은 선언을 가리키는 진단 한 건이 필요합니다. 여러 위치는 read-refs로 선택하세요.")
    hit=hits[0]
    stmt,old=hit["use"]["id"],hit["binding"]["id"]
    sites=json.loads(native("read-refs",package,stmt))
    same_base(sites)
    reads=[v for v in sites["reads"] if v["startByte"]==hit["startByte"] and v["target"]["id"]==old]
    if len(reads)!=1:
        raise ValueError("진단의 바이트 위치와 선언이 같은 읽기 한 곳을 확인할 수 없습니다.")
    return uid,stmt,str(reads[0]["index"]),old,same_base


def check_candidate(package,revision,path,args,uid):
    edited=native("replace-ref",package,revision,path,*args).strip()
    after=report(path,uid)
    if after["revision"]!=edited:
        raise ValueError("후보 판본이 재검사 중 바뀌었습니다.")
    return edited,not (after["findings"] or after["conditional"])


def repair(package,destination,function,new_name,revision,*,module=None,new_id=None):
    package,destination=Path(package),Path(destination)
    if package.resolve()==destination.resolve():
        raise ValueError("원본과 다른 후보 파일을 지정하세요.")
    uid,stmt,index,old,same_base=diagnosed_read(package,function,revision,module)
    filters=["--name",new_name] if new_id is None else []
    search=json.loads(native("find",package,*filters,"--within",uid))
    same_base(search)
    choices=[r["declaration"] for r in search["matches"] if r["declaration"]["kind"] in
             ("input","const","var","case","loop") and (new_id is None or r["declaration"]["id"]==new_id)]
    if len(choices)!=1:
        raise ValueError("이 함수에서 새 값의 이름으로 선언 하나를 선택할 수 없습니다.")
    args=[stmt,index,old,choices[0]["id"]]
    with tempfile.TemporaryDirectory() as d:
        staged=Path(d)/"candidate.ons"
        edited,clear=check_candidate(package,revision,staged,args,uid)
        if not clear:
            raise ValueError("후보를 다시 검사한 결과 해당 함수에 읽기표 진단이 남아 있습니다.")
        if native("replace-ref",package,revision,destination,*args).strip()!=edited or destination.read_bytes()!=staged.read_bytes():
            raise ValueError("검증한 후보와 저장한 후보가 다릅니다.")
    return {"base":revision,"revision":edited,"function":uid,"use":stmt,"index":int(index),"old":old,"new":args[-1]}


def alternatives(package,function,revision,*,module=None):
    uid,stmt,index,old,same_base=diagnosed_read(package,function,revision,module)
    found=json.loads(native("find",package,"--within",uid))
    same_base(found)
    choices=[]
    with tempfile.TemporaryDirectory() as folder:
        for row in found["matches"]:
            decl=row["declaration"]
            if decl["kind"] not in ("input","const","var","case","loop") or decl["id"]==old:
                continue
            path=Path(folder)/(decl["id"]+".ons")
            try:
                rev,clear=check_candidate(package,revision,path,[stmt,index,old,decl["id"]],uid)
            except ValueError as exc:
                # Scope, type and result-flow rejection rule out this candidate.
                # I/O, revision and resource errors invalidate the entire list.
                if any(" "+code+":" in str(exc) for code in ("E_ID","E_TYPE","E_UNHANDLED")):
                    continue
                raise
            if clear:
                choices.append({"declaration":decl,"candidateRevision":rev})
    return {"base":revision,"function":uid,"use":stmt,"index":int(index),"old":old,"choices":choices}


def main():
    if sys.argv[1:2]==["--choices"]:
        p=argparse.ArgumentParser(description="List candidates that resolve the selected reader diagnostic.")
        p.add_argument("package")
        p.add_argument("function")
        p.add_argument("revision")
        p.add_argument("--module")
        a=p.parse_args(sys.argv[2:])
        try:
            result=alternatives(a.package,a.function,a.revision,module=a.module)
        except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
            p.exit(2,str(exc)+"\n")
        print(json.dumps(result,ensure_ascii=False))
        return
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("package","destination","function","new_name","revision"):
        p.add_argument(key)
    p.add_argument("--module")
    p.add_argument("--id",action="store_true",help="interpret new_name as a declaration UUID selected from --choices")
    a=p.parse_args()
    try:
        receipt=repair(a.package,a.destination,a.function,a.new_name,a.revision,module=a.module,new_id=a.new_name if a.id else None)
    except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
        p.exit(2,str(exc)+"\n")
    print(json.dumps(receipt,ensure_ascii=False))


if __name__=="__main__":
    main()
