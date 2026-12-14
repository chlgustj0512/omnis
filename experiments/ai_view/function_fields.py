"""Find the declaration(s) a named function reads without a file, row or occurrence hint."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import tempfile
from unicodedata import normalize

from source_bindings import EXE, SourceIndex, facts, literal, native, source_snapshot


def location(index,node):
    result={"source":node.file,"path":node.path,"name":node.name}
    if node.identity:
        result["id"]=node.identity
    root=index.path[node.file,node.path.partition("-")[0]]
    result["module"]=root.module
    if node.parent:
        result["owner"]=root.name
    return result


def find_reads(paths,function,field,module=None,expected=None,details=False):
    function,field=normalize("NFC",function),normalize("NFC",field)
    if module is not None:
        module=normalize("NFC",module)
    with source_snapshot(paths,expected) as (copies,receipt):
        report={**receipt,"function":function,"module":module,"field":field}
        if expected is not None and receipt["review"]!=expected:
            return {**report,"status":"stale"},1
        index=SourceIndex(facts(copies),copies)
        functions=[n for n in index.by_name[function] if n.kind=="function"
                   and (module is None or (n.module or "")==module)]
        if len(functions)!=1:
            return {**report,"status":"ambiguous-function" if functions else "missing-function",
                    "functions":[location(index,n) for n in functions]},1
        fn,=functions
        report["scope"]=location(index,fn)
        matches=[]
        for stmt,sites in index.uses.items():
            n=index.nodes[stmt]
            if n.file!=fn.file or n.path.partition("-")[0]!=fn.path:
                continue
            matches.extend(u for u in sites if u.role=="field" and (u.name==field or u.identity)
                           and not index.is_replacement(u))
        answers=index.resolve(dict.fromkeys(u.statement for u in matches))
        counts=Counter()
        pending=0
        evidence=[]
        for u in sorted(matches,key=lambda use:use.begin):
            answer=answers[u.key]
            target=index.nodes[answer["node"]] if answer["state"]=="found" else None
            if target:
                if target.name!=field:
                    continue
                counts[target.number]+=1
            else:
                pending+=1
            if details:
                site={"statement":index.nodes[u.statement].path,"range":[u.begin,u.end],"state":answer["state"]}
                if target:
                    site["declaration"]=location(index,target)
                evidence.append(site)
        if details:
            report["sites"]=evidence
        report["matches"]=[{"declaration":location(index,index.nodes[k]),"reads":v} for k,v in counts.items()]
        report["unresolved"]=pending
        if pending:
            return {**report,"status":"incomplete"},1
        if len(counts)!=1:
            return {**report,"status":"ambiguous-field" if counts else "no-read"},1
        return {**report,"status":"unique"},0


def package_reads(package,function,field,module=None,revision=None,details=False,rename=None,destination=None):
    if (rename is None)!=(destination is None):
        raise ValueError("새 이름과 후보 파일을 함께 지정하세요.")
    if destination is not None and package.resolve()==destination.resolve():
        raise ValueError("원본과 다른 후보 파일을 지정하세요.")
    with tempfile.TemporaryDirectory() as td:
        frozen=Path(td)/"package.ons"
        unfolded=Path(td)/"source.omni"
        shutil.copyfile(package,frozen)
        native([EXE,"unpack",frozen,unfolded])
        stamp=json.loads(frozen.read_bytes())["revision"]
        receipt={"package":str(package),"revision":stamp}
        if revision is not None and revision!=stamp:
            return {**receipt,"status":"stale"},1
        result,code=find_reads([unfolded],function,field,module,details=details)
        del result["sources"],result["review"]
        result.update(receipt,locations="unpacked-source")
        if code or destination is None:
            return result,code
        match,=result["matches"]
        uid=match["declaration"]["id"]
        # The last operation checks the live package against the inspected revision.
        new=native([EXE,"patch",package,stamp,destination,uid,"name",rename]).decode().strip()
        return {**result,"status":"renamed","candidate":str(destination),"candidateRevision":new},0


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources",type=Path,nargs="+")
    p.add_argument("--function",required=True)
    p.add_argument("--field",required=True)
    p.add_argument("--module")
    p.add_argument("--expect-sha256")
    p.add_argument("--details",action="store_true")
    p.add_argument("--package",action="store_true",help="정규 패키지 하나에서 고정 주소로 조회")
    p.add_argument("--revision",help="조회할 정규 패키지의 기준 판본")
    p.add_argument("--rename",help="유일하게 확인한 칸의 새 이름")
    p.add_argument("--out",type=Path,help="변경된 패키지를 쓸 새 파일")
    a=p.parse_args()
    try:
        if a.package:
            if len(a.sources)!=1 or a.expect_sha256:
                p.error("패키지 하나를 지정하고 기준 판본에는 --revision을 쓰세요.")
            report,code=package_reads(a.sources[0],a.function,a.field,a.module,a.revision,a.details,a.rename,a.out)
        else:
            if any(v is not None for v in (a.revision,a.rename,a.out)):
                p.error("판본 확인과 이름 변경에는 --package가 필요합니다.")
            report,code=find_reads(a.sources,a.function,a.field,a.module,a.expect_sha256,a.details)
    except (OSError,ValueError) as exc:
        p.exit(2,str(exc)+"\n")
    print(literal(report))
    raise SystemExit(code)
