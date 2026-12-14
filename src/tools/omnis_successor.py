"""Edition-bound review, save to a new directory and reopen. Windows x64."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

if __name__=="__main__":
    sys.dont_write_bytecode=True
import omnis_choices as choices
from omnis_choices import core, bindings, digest, project_args, validate_graph
from omnis_rebind import only_change

HERE=Path(__file__).resolve().parent
# The unit is read literally and must match both amounts AND the verified output.
TAIL=re.compile(choices.TAIL.pattern.replace("원|점","[a-zA-Z가-힣]{1,32}"),choices.TAIL.flags)
DETAIL=re.compile(choices.DETAIL.pattern.replace("점수|돈","점수|돈|이동량|거리|시간|소요시간|전력량"))
def need(ok,code):
    if not ok:
        raise ValueError(code)

def product(phrase,axes,direct,groups):
    """Only promote a partial hit if it is one entire half of a unique pair."""
    halves=[{form for word in axis["words"] for form in
             ("per "+word,word+"당",word+"마다","매 "+word)} for axis in axes]
    matches=[(a,b) for a in halves[0] for b in halves[1]
             if a!=b and phrase in (a+" "+b,b+" "+a)]
    if len(matches)!=1:
        return False
    if direct in (2,3):
        return groups[direct-1]==[matches[0][direct-2]]
    return direct in (0,4)

def measure(folder,q,image,invoke,actions):
    """A conservative rule-only reader. Goal search and position checks stay shared."""
    if len(q)>512 or q!=unicodedata.normalize("NFC",q) or any(ord(x)<32 for x in q):
        return core.hold("text")
    files=bindings(folder)
    graph=invoke("project-units",*project_args(folder))
    if not validate_graph(folder,graph,files):
        return core.hold("stale-project")
    meta=core.read(folder/"goals.json")
    policy=choices.scope(folder)
    args=core.flags(folder)
    listing=invoke("literals",*args,"--context",1,128)
    check_registration(folder,listing,files)
    binding=choices.bound_target(q,listing,meta["roles"])
    if binding is False:
        return core.hold("shared-or-unknown")
    targets,groups=core.signals(q,meta,core.discover(meta,listing))
    side,_=core.native(invoke,image,"구분",q,q,q,targets,[[],[],[],[]])
    if not side:
        return core.ask("ask-target")
    role=meta["roles"][side-1]
    if binding and binding["role"]!=role:
        return core.hold("scope")
    target=max(targets[side-1],key=len)
    tail=TAIL.fullmatch(q)
    if not tail or not q.startswith(target):
        return core.ask("ask-basis")
    old,new=int(tail["old"]),int(tail["new"])
    if old==new or (new<old and tail["verb"] in ("인상해","올려","높여")) or (new>old and tail["verb"] in ("인하해","내려","낮춰")):
        return core.hold("direction")
    rest=tail["text"][len(target):]
    prefix=choices.ROLE.match(rest)
    detail=prefix and DETAIL.fullmatch(rest[prefix.end():])
    if not detail:
        return core.ask("ask-basis")
    phrase=detail["phrase"]
    if "기본" in detail[0] and "기본" not in phrase and phrase not in ("한 번만","딱 한 번"):
        return core.hold("conflict")
    alias=meta["names"][side-1]
    link,=[r for r in core.read(folder/"omnis.lock")["imports"] if r["alias"]==alias]
    pkg,=[p for p in folder.glob("*.ons") if core.read(p)["packageId"]==link["packageId"]]
    report=dictionary(pkg,phrase,invoke)
    axes=report["axes"]
    if report["revision"]!=link["revision"] or report["output"]!=tail["unit"] or [x["name"] for x in axes]!=meta["axes"]:
        return core.hold("units")
    bank=choices.candidate_sets(dict(rows=[r for r in listing["rows"] if r["alias"]==alias]),report,graph,old)
    if not bank:
        return core.hold("no-candidate")
    recognized=[k for k,g in enumerate(groups,1) if g]
    cited=choices.evidence(phrase,axes)
    if len(recognized)>1 or len(cited)>1:
        return core.hold("conflict")
    direct=next(iter(recognized),0)
    explicit=report["rule"]
    partial=None
    if explicit==4 and not report["excluded"] and product(phrase,axes,direct,groups):
        if direct in (2,3):
            partial=groups[direct-1][0]
            direct=4
        cited.add(4)
    if len(cited)>1:
        return core.hold("conflict")
    if not explicit and not cited:
        return core.ask("ask-basis")
    proof=[explicit,direct,next(iter(cited),0),0]
    decision=invoke("run",image.with_name("후보판정.obc"),"후보::승인",
                    *[v for x in (*proof,list(bank)) for v in ("--arg",core.wire(x))])
    if not decision:
        return core.hold("conflict")
    k,=decision
    if k not in bank or (explicit and bank[k]!=[s for s in report["candidates"] if s["value"]==str(old)]):
        return core.hold("outside-units")
    intent=dict(status="intent",role=role,rule=k,old=old,new=new,evidence=[targets[side-1],[phrase]],
                dimensions=dict(report,rule=k,candidates=bank[k]),basisProof=proof,partial=partial)
    return choices.prior.preview(folder,args,intent,image,invoke,actions,meta,listing,policy,binding)

def dictionary(pkg,phrase,invoke):
    unit=pkg.with_suffix(".units")
    words=pkg.with_suffix(".words")
    doc=core.read(pkg)
    report=invoke("quantities",pkg,"--check",unit,"--words",words,"--basis",phrase,"--expect",digest(words))
    need(report["format"]=="omnis-quantities/1" and report["package"]==doc["packageId"]
         and report["revision"]==doc["revision"] and report["contract"]==digest(unit)
         and report["dictionary"]==digest(words) and report["basis"]==phrase,"E_WORDS")
    return report

def registration(folder,listing):
    return dict(format="omnis-quantity-bindings/1",session=listing["session"],files=bindings(folder))

def check_registration(folder,listing,files):
    need(core.read(folder/"quantities.json")==dict(format="omnis-quantity-bindings/1",
         session=listing["session"],files=files),"E_REGISTRATION")
    policy=choices.scope(folder)
    need(policy and set(policy)=={"format","session","groups"} and policy["format"]=="omnis-interchangeable/1"
         and policy["session"]==listing["session"] and type(policy["groups"]) is list,"E_POLICY")
    imports=core.read(folder/"omnis.lock")["imports"]
    packages={r["alias"]:r["packageId"] for r in imports}
    paths=set()
    for row in listing["rows"]:
        need(not row["moreValues"],"E_INCOMPLETE")
        paths.update((packages[row["alias"]],row["functionId"],row["statement"]["id"],p) for p in row["paths"])
    for g in policy["groups"]:
        need(set(g)=={"packageId","functionId","statementId","order"} and type(g["order"]) is list
             and 2<=len(g["order"])<=32,"E_POLICY")
        for path in g["order"]:
            key=(g["packageId"],g["functionId"],g["statementId"],path)
            need(key in paths,"E_POLICY_PATH")
            paths.remove(key)
    return policy

def snapshot(folder):
    files=bindings(folder)
    files["quantities.json"]=digest(folder/"quantities.json")
    if (folder/"program.obc").exists():
        files["program.obc"]=digest(folder/"program.obc")
    return dict(sorted(files.items()))

def write(path,data):
    with path.open("xb") as handle:
        handle.write(data)

def seal(folder,dest,review,invoke):
    """Carry declarations, never inferred guesses, across the reviewed change."""
    plan=review["plan"]
    change,=plan["changes"]
    before=invoke("literals",*core.flags(folder),"--context",1,128)
    policy=check_registration(folder,before,bindings(folder))
    need(before["session"]==plan["session"],"E_SESSION")
    need(digest(dest/"program.omni")==plan["sourceSha256"] and digest(dest/"omnis.lock")==plan["nextLockSha256"]
         and digest(dest/"program.obc")==plan["imageSha256"],"E_ARTIFACT")
    tables={r["package"]:r for r in review["tables"]}
    need(digest(folder/"app.units")==digest(dest/"app.units")==tables["app"]["after"],"E_APP")
    write(dest/"goals.json",(folder/"goals.json").read_bytes())
    for pkg in folder.glob("*.ons"):
        doc=core.read(pkg)
        ident=doc["packageId"]
        target=dest/(ident+".ons")
        new=core.read(target)
        if ident==change["packageId"]:
            only_change(doc,new,change)
        else:
            need(core.wire(doc)==core.wire(new),"E_SCOPE")
        table=tables[ident]
        need(table["before"]==digest(pkg.with_suffix(".units")) and
             table["after"]==digest(target.with_suffix(".units")),"E_TABLE")
        old=dictionary(pkg,"한 번만",invoke)
        head,nl,tail=pkg.with_suffix(".words").read_bytes().partition(b"\n")
        header=["omnis-quantities/1",ident,doc["revision"],table["before"]]
        need(nl and head.decode().split()==header,"E_HEADER")
        head=head.replace(doc["revision"].encode(),new["revision"].encode(),1)
        head=head.replace(table["before"].encode(),table["after"].encode(),1)
        write(target.with_suffix(".words"),head+nl+tail)
        current=dictionary(target,"한 번만",invoke)
        need(all(old[k]==current[k] for k in ("package","axes","output","functionId","engine")),"E_AXIS")
    graph=invoke("project-units",*project_args(dest))
    need(validate_graph(dest,graph,bindings(dest)),"E_LINKS")
    after=invoke("literals",*core.flags(dest),"--context",1,128)
    need(after["session"]!=before["session"],"E_SESSION")
    write(dest/"alternatives.json",core.wire(dict(policy,session=after["session"])).encode())
    write(dest/"quantities.json",core.wire(registration(dest,after)).encode())
    check_registration(dest,after,bindings(dest))
    return after["session"]

def edit(folder,q,image,invoke,actions,*,expected=None,out=None,reader="measure"):
    """Regenerate all command arguments on every invocation. No caller-supplied paths into the AST."""
    folder=folder.resolve(strict=True)
    need((out is None)==(expected is None) and reader in ("search","measure"),"E_OPTIONS")
    files=snapshot(folder)
    result=(measure if reader=="measure" else choices.inspect)(folder,q,image,invoke,actions)
    if result["status"]!="review":
        return result
    args=result["args"]
    a=project_args(folder)
    prefix=[a[0],*a[a.index("--app"):],"--edit",*args[1:]]
    checks=result["checks"]
    report=invoke("preview-linked",*prefix,*checks)
    need(report["behavior"]=="goals" and report["checksPassed"] and all(
        report[k]==result["plan"][k] for k in ("plan","contract","results","checksPassed")),"E_REVIEW")
    need(snapshot(folder)==files,"E_STALE")
    key=hashlib.sha256(core.wire(["omnis-copy/1",reader,q,files,report["ticket"]]).encode()).hexdigest()
    result=dict(status="review",key=key,review=report,intent=result["intent"])
    if out is None:
        return result
    need(key==expected,"E_EXPECT")
    dest=out.parent.resolve(strict=True)/out.name
    need(os.name=="nt" and not os.path.lexists(dest) and not dest.is_relative_to(folder),"E_DEST")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".omnis-") as tmp:
        staged=Path(tmp)/"project"
        receipt=invoke("save-linked",*prefix,"--expect",report["ticket"],"--out",staged,*checks)
        need(receipt==report,"E_RECEIPT")
        session=seal(folder,staged,receipt,invoke)
        need(snapshot(folder)==files,"E_STALE")
        os.rename(staged,dest)  # no overwrite on Windows
    return dict(result,status="saved",session=session)

def main():
    parser=argparse.ArgumentParser(description="요청을 검토하고 승인한 판본에서 새 사본을 만듭니다.")
    parser.add_argument("project",type=Path)
    parser.add_argument("request")
    parser.add_argument("--expect")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    def invoke(*parts):
        p=subprocess.run([HERE/"omnis.exe",*map(str,parts)],capture_output=True,timeout=40)
        need(not p.returncode,p.stderr.decode())
        return json.loads(p.stdout)
    try:
        result=edit(args.project,args.request,HERE/"근거확장.obc",invoke,[],expected=args.expect,out=args.out)
        if args.json:
            print(core.wire(result))
        elif result["status"] in ("review","saved"):
            intent=result["intent"]
            row,=result["review"]["plan"]["changes"]
            print(intent["role"],intent["evidence"][1][0],row["old"],"→",row["new"],intent["dimensions"]["output"])
            print("수정 위치",row["alias"],row["function"],row["statement"]["path"],row["literalPath"])
            for case,r in zip(result["review"]["contract"]["cases"],result["review"]["results"],strict=True):
                print(case["entry"],*case["args"],case["before"],"→",r["actual"])
            print("새 사본" if args.out else "검토값",args.out or result["key"])
        else:
            print(result.get("question","검토 보류"),result["reason"])
        return 0 if result["status"] in ("review","saved") else 1
    except (ValueError,KeyError,TypeError,IndexError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        print("저장 중단",exc,file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
