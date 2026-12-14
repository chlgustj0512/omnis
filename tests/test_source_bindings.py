"""Compare name-to-declaration edges, including byte spans, against the production checker."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from source_fixture import fixed_id, pin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from source_bindings import BINDER, BRIDGE, EXE, SourceIndex, facts, inspect, native
from source_tokens import source_bytes
from source_inference import ENGINE


def compare(files, exe, binder):
    syntax = SourceIndex(facts(files),files)
    checked = facts(files,oracle=True)
    refs = {(stmt,begin,end): (role,target) for tag,*row in checked if tag=="use"
            for stmt,_,begin,_,end,role,_,_,_,_,_,target in [row]}
    resolved = syntax.resolve(syntax.uses,exe,binder)
    seen, counts, pending = set(),Counter(),[]
    for stmt,uses in syntax.uses.items():
        for u in uses:
            k = stmt,u.begin,u.end
            assert k not in seen
            seen.add(k)
            role,target = refs[k]
            actual = resolved[u.key]
            if actual["state"]=="requires-type":
                assert u.role=="field" and target
                counts["requires-type"]+=1
                pending.append({"statement":syntax.nodes[stmt].path,"byteRange":[u.begin,u.end],"name":u.name,
                                "checkerTarget":syntax.nodes[target].path})
            elif role=="builtin":
                assert actual=={"state":"builtin","node":0},(k,files,u,actual)
                counts["builtin"]+=1
            else:
                assert actual=={"state":"found","node":target},(k,files,u,actual,role,target)
                counts[u.role]+=1
    assert seen==refs.keys(), (files,seen ^ refs.keys())
    return dict(counts),pending


def scope_trials(work,exe,binder):
    file = work/"갈래.omni"
    def put(program):
        file.write_bytes(program.encode())

    def errors(program,path,name,state,seed_code=None):
        put(program)
        index = SourceIndex(facts([file]))
        node = index.path[0,path]
        hits = [u for u in index.uses[node.number] if u.name==name]
        assert len(hits)==1,(path,hits)
        hit = index.resolve([node.number],exe,binder)[hits[0].key]
        assert hit["state"]==state,(program,hit,state)
        check = subprocess.run([exe,"check",file],capture_output=True)
        assert check.returncode==2 and (" "+(seed_code or state)+":").encode() in check.stderr,check.stderr

    branch = ("1 function main\n1-1 input flag type:boolean\n1-2 output integer\n"
              "1-3 if flag\n1-3-1 then\n1-3-1-1 const 점수 value:7\n1-3-1-2 return 점수\n"
              "1-3-2 else\n1-3-2-1 const 점수 value:9\n1-3-2-2 return 점수\n")
    pinned = pin(branch,"binder/scopes",0,True)
    lines = pinned.splitlines()
    put("\ufeff"+lines[0]+"\r\n"+"\r\n".join(reversed(lines[1:]))+"\r\n")
    row,_ = compare([file],exe,binder)
    assert row["read"]==3
    raw = file.read_bytes()
    name = "점수".encode()
    for path,label,want in (("1-3-1-2","1-3-1-1",b"7"),("1-3-2-2","1-3-2-1",b"9")):
        offset = raw.index(name,raw.index((path+" return").encode()))
        got,code = inspect([file],path,byte=offset+1)
        assert code==0
        ref, = got["bindings"]
        assert ref["range"]==[offset,offset+len(name)]
        assert ref["declaration"]["path"]==label and ref["declaration"]["id"]==fixed_id("binder/scopes/0/"+label)
        assert native([exe,"run",file,"main","--arg","true" if want==b"7" else "false"]).strip()==want
    assert inspect([file],"1-3-1-2",byte=0)[0]["status"]=="no-expression-site"
    assert inspect([file],"999")[0]["status"]=="missing"
    left=fixed_id("binder/scopes/0/1-3-1-1")
    old=pinned.replace("1-3-1-2 return 점수 ",f'1-3-1-2 return 옛철자@"{left}" ')
    put(old)
    bound=inspect([file],"1-3-1-2")[0]["bindings"][0]
    assert bound["declaration"]["id"]==left and bound["raw"].startswith("옛철자")
    assert native([exe,"run",file,"main","--arg","true"]).strip()==b"7"
    errors(old.replace("1-3-2-2 return 점수 ",f'1-3-2-2 return 점수@"{left}" '),"1-3-2-2","점수","E_ID")
    errors(branch.replace("1-3-2-1 const 점수 value:9\n",""),"1-3-2-2","점수","E_NAME")
    short = "1 function main\n1-1 output integer\n"
    errors(short+"1-2 const x value:x\n1-3 return x\n","1-2","x","E_NAME")
    errors(short+"1-2 const x value:y\n1-3 const y value:3\n1-4 return x\n","1-2","y","E_NAME")
    errors(short+"1-2 const x value:2\n1-3 set target:x value:3\n1-4 return x\n","1-3","x","E_IMMUTABLE")
    errors(short+"1-2 return M::hidden()\n2 function hidden module:M\n2-1 output integer\n2-2 return 1\n",
           "1-2","hidden","E_VISIBILITY")
    errors(short+"1-2 return f(other:1)\n2 function f\n2-1 input x type:integer\n2-2 output integer\n2-3 return x\n",
           "1-2","other","E_ARGUMENT")
    errors(short+"1-2 const x type:integer value:2\n1-3 return x.y\n","1-3","y","E_TYPE")
    errors(short+"1-2 return R(y:1).x\n2 record R\n2-1 field x type:integer\n","1-2","y","E_FIELD")
    duplicate=short+"1-2 const x value:2\n1-3 const x value:3\n1-4 return x\n"
    errors(duplicate,"1-4","x","E_NAME")
    # This source is valid; assigning the type of the first literal element
    # without checking all its siblings would make an unsafe general rule.
    literal_list = (short+"1-2 match list.at([R(x:3)],1)\n1-2-1 case some(v)\n1-2-1-1 return v.x\n"
                    "1-2-2 case none\n1-2-2-1 return 0\n2 record R\n2-1 field x type:integer\n")
    put(literal_list)
    assert native([exe,"run",file,"main"]).strip()==b"3"
    result,code=inspect([file],"1-2-1-1")
    assert code==0 and result["status"]=="inspected"
    field, = [r for r in result["bindings"] if r["role"]=="field"]
    assert field["state"]=="found" and field["declaration"]["path"]=="2-1"
    for terms,ok in ((129,True),(130,False)):
        put(short+"1-2 return "+"+".join(["1"]*terms)+"\n")
        proc = subprocess.run([BRIDGE,"--syntax",file],capture_output=True)
        assert (proc.returncode==0)==ok
        if not ok:
            assert b"E_RESOURCE" in proc.stderr and b"1-2" in proc.stderr
    module = work/"함수.omni"
    module.write_bytes(b"1 function twice module:M visibility:package\n1-1 input a type:integer\n1-2 output integer\n1-3 return a+a\n")
    put(short+"1-2 return M::twice(a:3)\n")
    ok,code = inspect([file,module],"1-2")
    assert code==0 and [r["declaration"]["source"] for r in ok["bindings"]]==[1,1]
    assert all("id" not in r["declaration"] for r in ok["bindings"])
    module.write_bytes(module.read_bytes().replace(b"a+a",b"a*a"))
    assert inspect([file,module],"1-2",expected=ok["review"])[0]["status"]=="stale"
    scales = {}
    for size in (2,32,97):
        program = "".join(f"{i} function f{i}\n{i}-1 input x type:integer\n{i}-2 output integer\n{i}-3 return x\n" for i in range(1,size+1))
        put(program)
        current = SourceIndex(facts([file]))
        key = current.path[0,f"{size}-3"].number
        target = current.path[0,f"{size}-1"].number
        assert current.resolve([key],exe,binder)[key,1]=={"state":"found","node":target}
        oracle = [r for r in facts([file],oracle=True) if r[0]=="use" and r[1]==key]
        assert len(oracle)==1 and oracle[0][-1]==target
        scales[str(size)]={"candidatesWithSameName":len(current.by_name["x"]),
                           "localBucket":len(current.name_candidates(current.uses[key][0])),"targetPath":f"{size}-1"}
    blocks = "".join(f"1-{i} loop mode:times count:0\n1-{i}-1 const x value:{i}\n1-{i}-2 const y value:x\n" for i in range(2,35))
    put(short+blocks+"1-35 return 1\n")
    index = SourceIndex(facts([file]))
    key=index.path[0,"1-34-2"].number
    assert len(index.name_candidates(index.uses[key][0]))==33
    assert index.resolve([key],exe,binder)[key,1]=={"state":"found","node":index.path[0,"1-34-1"].number}
    assert native([exe,"run",file,"main"]).strip()==b"1"
    return {"negativeChecks":10,"manySameNames":scales,"sameSpellingBranchOutputs":[7,9],
            "bomAndReversedSource":True,"staleOtherFile":True,"staleDisplayLabelId":left,
            "literalListInference":{"seedOutput":3,"binderField":field["state"]},"siblingLoopLocals":33}


def rename_trial(work,exe):
    package = ROOT/"examples/modules/점수.ons"
    source, candidate = work/"점수원문.omni",work/"홈보너스.ons"
    native([exe,"unpack",package,source])
    index = SourceIndex(facts([source]))
    function, = [n for n in index.nodes.values() if n.kind=="function" and n.module=="경기" and n.name=="계산"]
    ret, = [n for n in index.nodes.values() if n.parent==function.number and n.kind=="return"]
    row,code = inspect([source],ret.path)
    call, = [r for r in row["bindings"] if r["role"]=="call"]
    uid = call["declaration"]["id"]
    before = json.loads(package.read_bytes())
    native([exe,"patch",package,before["revision"],candidate,uid,"name","홈보너스"])
    after = json.loads(candidate.read_bytes())
    a,b = ({n["id"]:n for n in doc["nodes"]} for doc in (before,after))
    assert code==0 and before["packageId"]==after["packageId"] and a.keys()==b.keys()
    assert [k for k in a if a[k]!=b[k]]==[uid] and a[uid]["attributes"]["module"]=="경기"
    assert a[uid]["attributes"]["name"]=="보너스" and b[uid]["attributes"]["name"]=="홈보너스"
    assert native([exe,"run",candidate]).strip()==native([exe,"run",package]).strip()==b"[12, 30]"
    assert len([n for n in b.values() if n["attributes"].get("name")=="보너스" and n["attributes"].get("module")=="훈련"])==1
    stale = subprocess.run([exe,"patch",candidate,before["revision"],work/"만료.ons",uid,"name","옛판"],
                           capture_output=True)
    assert stale.returncode and b"E_REVISION" in stale.stderr and not (work/"만료.ons").exists()
    return {"lookup":row,"id":uid,"before":before["revision"],"after":after["revision"],
            "unchangedIds":len(b),"changedDeclarations":1,"output":[12,30],"stalePatch":"E_REVISION"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",nargs="?",type=Path,default=EXE)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--report-only",action="store_true",help="원문과 실행 예제 복사 없이 검증 결과만 저장")
    args = parser.parse_args()
    exe = args.exe.resolve()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work = Path(tmp)
        image = work/"names.obc"
        native([exe,"build",BINDER,image])
        modules = ROOT/"examples/modules"
        group = [modules/(n+".omni") for n in ("시작","경기","훈련")]
        corpus = {}
        skipped = {}
        if exe.name=="omnis.exe":
            for path in sorted((ROOT/"examples").rglob("*.omni")):
                p = subprocess.run([BRIDGE,"--oracle",path],capture_output=True)
                key = path.relative_to(ROOT).as_posix()
                if p.returncode:
                    skipped[key]=p.stderr.decode().strip()
                else:
                    corpus[key]=[path]
            combined = work/"낱말분석.omni"
            combined.write_bytes(source_bytes())
            corpus["bootstrap-lexer"]= [combined]
            for path in sorted((ROOT/"src/bootstrap").glob("*.omni")):
                corpus[path.relative_to(ROOT).as_posix()] = [path]
        corpus["three-module-files"] = group
        corpus["controller-and-roster"] = [ROOT/"examples/circuits/조작패드.omni",ROOT/"examples/circuits/패드점수.omni"]
        corpus["binder-source"] = [BINDER]
        corpus["type-engine-source"] = [ENGINE]
        patterns = ROOT/"tests/binding_shapes.omni"
        assert json.loads(native([exe,"run",patterns]))==[3,7,9]
        for name in ("짧은전파","긴전파"):
            value = json.loads(native([exe,"result-tree",patterns,name]))["root"]
            assert value["tag"]=="ok" and value["payload"]["value"]=="11"
        assert native([exe,"run",patterns,"같은철자"]).strip()==b"13"
        corpus["pattern-and-array"] = [patterns]
        def check(item):
            key,inputs = item
            return key,compare(inputs,exe,image)
        with ThreadPoolExecutor(max_workers=3) as pool:
            receipts = dict(pool.map(check,corpus.items()))
        docs = {k:v[0] for k,v in receipts.items()}
        pending = {k:v[1] for k,v in receipts.items() if v[1]}
        assert not pending,("binding coverage regressed in the differential corpus",pending)
        summary = Counter()
        for row in docs.values():
            summary.update(row)
        boundary = scope_trials(work,exe,image)
        rename = rename_trial(work,exe)
        rename["lookup"]["sources"][0]["file"] = "점수원문.omni"
        report = {"runtime":sha256(exe.read_bytes()).hexdigest(),"bridge":sha256(BRIDGE.read_bytes()).hexdigest(),
                  "binder":sha256(BINDER.read_bytes()).hexdigest(),"documents":docs,"skippedStandalone":skipped,
                  "totals":dict(summary),"pendingFieldSites":pending,"scope":boundary,"rename":rename}
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            if exe.name=="omnis.exe" and not args.report_only:
                for artifact in (work/"점수원문.omni",work/"홈보너스.ons",image):
                    (args.out.parent/artifact.name).write_bytes(artifact.read_bytes())
            args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
        print(f"PASS {len(docs)} inputs/groups, {dict(summary)}, {len(skipped)} standalone rejected")


if __name__=="__main__":
    main()
