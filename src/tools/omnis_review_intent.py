"""Read-only Korean review. A qualified reference is a hard scope constraint."""
import sys
if __name__=="__main__":sys.dont_write_bytecode=True
import argparse
import re
import json
import subprocess
from pathlib import Path
import omnis_intent as core

HERE=Path(__file__).resolve().parent

def bound_target(request,listing,roles):
    if "::"not in request:return None
    if request.count("::")!=1:return False
    refs={}
    for r in listing["rows"]:
        key=r["alias"]+"::"+r["function"]
        if re.search(r"(?<![\w:])"+re.escape(key)+r"(?=(?:에서|으로|의|은|는|을|를|만|에|도|과|와|이|가)?(?:[^\w:]|$))",request):
            entry=refs.setdefault((key,r["functionId"],r["alias"],r["function"]),set())
            entry.update(x["module"]+"::"+x["name"]for x in r["consumers"]if x["visibility"]=="public")
    if len(refs)!=1:return False
    (_,identity,alias,name),consumers=next(iter(refs.items()))
    if len(consumers)!=1 or not consumers<=set(roles):return False
    return dict(role=next(iter(consumers)),alias=alias,function=name,functionId=identity)

def review(folder,request,image,invoke):
    a=core.flags(folder)
    meta=core.read(folder/"goals.json")
    listing=invoke("literals",*a,"--context",1,128)
    index=core.discover(meta,listing)
    binding=bound_target(request,listing,meta["roles"])
    if binding is False:return core.hold("shared-or-unknown")
    intent=core.interpret(request,meta,index,image,invoke)
    if intent["status"]!="intent":return intent
    if binding and binding["role"]!=intent["role"]:return core.hold("scope")
    result=core.preview(a,meta,listing,intent,image,invoke,[])
    if result["status"]!="review":return result
    plan=result["plan"]
    change,=plan["plan"]["changes"]
    if binding and any(change[key]!=binding[key]for key in ("alias","function","functionId")):
        return core.hold("scope")
    if meta!=core.read(folder/"goals.json"):return core.hold("stale")
    if not plan["checksPassed"]:return core.hold("check")
    return dict(status="review",role=intent["role"],evidence=intent["evidence"],axes=meta["axes"],
                where=change["alias"]+"::"+change["function"],before=change["old"],after=change["new"],
                statement=change["statement"]["id"],ticket=plan["ticket"],
                cases=[dict(entry=c["entry"],args=c["args"],before=c["before"],after=v["actual"])
                       for c,v in zip(plan["contract"]["cases"],plan["results"],strict=True)])

def main():
    parser=argparse.ArgumentParser(description="검토 전용입니다. 원본과 사본을 저장하지 않습니다.")
    parser.add_argument("project",type=Path)
    parser.add_argument("request")
    args=parser.parse_args()
    def invoke(*cmd):
        p=subprocess.run([HERE/"omnis.exe",*map(str,cmd)],capture_output=True,timeout=30)
        if p.returncode:raise ValueError(p.stderr.decode("utf8"))
        return json.loads(p.stdout)
    try:
        r=review(args.project,args.request,HERE/"요청근거.obc",invoke)
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,subprocess.SubprocessError)as err:
        print("프로젝트를 확인할 수 없어 중단했습니다.",str(err),file=sys.stderr)
        return 2
    print("검토 전용  ·  파일 변경 없음")
    if r["status"]=="ask":
        print(r["question"]);return 0
    if r["status"]=="held":
        print({"shared-or-unknown":"여러 곳에서 쓰거나 찾을 수 없는 함수입니다. 사용처를 확인하세요.",
            "scope":"지정한 함수와 수정 후보가 다릅니다.","ambiguous":"조건에 맞는 수정이 여럿입니다.",
            "none":"조건에 맞는 수정이 없습니다.","units":"기존 값과 새 값의 단위 및 순서를 확인하세요.",
            "direction":"변경 방향과 숫자를 확인하세요.","exclusion":"예외나 부정 표현을 확인하세요."}.get(r["reason"],
            "근거를 확인할 수 없어 중단했습니다."),r["reason"])
        return 0
    print("사용처",r["role"]," / ".join(" · ".join(group)for group in r["evidence"]))
    print("수정 후보",r["where"],r["before"],"→",r["after"])
    print("입력 순서",*r["axes"])
    for item in r["cases"]:
        print(item["entry"],tuple(map(int,item["args"])),item["before"],"→",item["after"])
    print("표시한 사례에서만 확인했습니다.  문장 ID",r["statement"])
    return 0
if __name__=="__main__":sys.exit(main())
