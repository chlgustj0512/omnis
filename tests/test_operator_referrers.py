"""Exercise the portable CLI, revision-bound reviewer and independent reference graph."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from operator_review import encoded, package_review, run
from operator_owners import EXE
from referrer_fixture import check_outcome, prepare, python_review


def verify(exe,out):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        facts={}
        for size in (7,24,97,161):
            root=work/str(size);root.mkdir()
            pkg,py=prepare(root,size); pinned=pkg.with_suffix(".omni")
            second=root/"packed.ons"
            run([exe,"pack",second,pinned])
            assert pkg.read_bytes()==second.read_bytes()
            assert run([exe,"show",pkg,"--lang","both"])==run([EXE,"show",pkg,"--lang","both"])
            doc=json.loads(pkg.read_bytes()); revision=doc["revision"]
            nodes={n["id"]:n for n in doc["nodes"]}
            owners={}
            def index(uid,root_id):
                owners[uid]=root_id
                for edge in nodes[uid]["children"]: index(edge["id"],root_id)
            for uid in doc["roots"]: index(uid,uid)
            targets=doc["roots"]
            observed=json.loads(run([exe,"referrers",pkg,revision,*targets]))
            assert observed["revision"]==revision
            assert [r["id"] for r in observed["targets"]]==targets
            for row in observed["targets"]:
                baseline=json.loads(run([EXE,"impact",pkg,row["id"]]))
                assert {owners[r["id"]] for r in baseline["directUses"]}=={r["id"] for r in row["referrers"]}
                assert len({r["id"] for r in row["referrers"]})==len(row["referrers"])
            eager=package_review(exe,pkg,"새이름",root/"x.ons").view(True)
            assert eager["details"]==python_review(py,"새이름",root/"x.py").view(True)["details"]
            facts[size]={"rootDeclarations":len(targets),"rows":len(eager["entries"]),
                         "directEdges":sum(len(r["referrers"]) for r in observed["targets"])}
            if size==7:
                (out/"센서눈금.ons").write_bytes(pkg.read_bytes())
                (out/"센서눈금.omni").write_bytes(pinned.read_bytes())
                (out/"센서한영.omni").write_bytes(run([exe,"show",pkg,"--lang","both"]))
        pkg=work/"7/센서눈금.ons"; doc=json.loads(pkg.read_bytes())
        dest=work/"선택후보.ons"; rev=doc["revision"]; target=doc["roots"][0]
        def reject(args,code):
            p=subprocess.run([exe,*args],capture_output=True)
            assert p.returncode and not p.stdout and code.encode() in p.stderr,(p.returncode,p.stderr)
        for args,code in ((["stale",target],"E_REVISION"),([rev,"1"],"E_ID"),
                          ([rev,target,target],"E_ID"),([rev,target,"wrong"],"E_ID")):
            reject(["referrers",pkg,*args],code)
        def editor(new_name):
            return package_review(exe,pkg,new_name,dest)
        s=editor("연료변환")
        initial=s.view()
        row=next(i for i,op,ins,result,n in initial["entries"] if op=="wrap" and n==2)
        assert "details" not in initial
        main_row=next(i for i,op,_,_,_ in initial["entries"] if op=="-")
        assert f"pick {main_row}" not in s.available_moves()
        def withheld(window,action,code):
            try: s.act(window,action)
            except ValueError as exc: assert code in str(exc),exc
            else: raise AssertionError(action)
            assert not dest.exists()
        for window,action,code in ((s.window,{"open":True},"E_ROW"),(s.window,{"open":-1},"E_ROW"),
            (s.window,{"pick":str(row)},"E_AMBIGUOUS"),(s.window,{"pick":f"{row}.0"},"E_UNSEEN_OWNER"),
            (editor("진동변환").window,{"open":row},"E_WINDOW")):
            withheld(window,action,code)
        assert f"open {row}" in s.available_moves() and f"pick {row}.0" not in s.available_moves()
        opened=s.act(s.window,f"open {row}")["details"]
        assert list(opened)==[str(row)] and not dest.exists()
        labels=opened[str(row)]
        assert [r[1:] for r in labels]==[["별::변환",["진동기록","함께보기"]],["솔::변환",["연료눈금","함께보기"]]]
        assert f"pick {row}.0" in s.available_moves() and f"open {row}" not in s.available_moves()
        withheld(s.window,{"pick":f"{row}.2"},"E_UNSEEN_OWNER")
        before=pkg.read_bytes()
        receipt=s.act(s.window,{"pick":labels[1][0]})
        assert pkg.read_bytes()==before
        assert check_outcome(exe,"omnis",pkg,None,dest,receipt,"fuel")
        (out/"연료변환후보.ons").write_bytes(dest.read_bytes())
        # Underlying path replaced after review, including after a detail was opened.
        changed=work/"live.ons";changed.write_bytes(before)
        output=work/"stale-output.ons"; old=package_review(exe,changed,"다른이름",output)
        old.act(old.window,{"open":row})
        changed.write_bytes(dest.read_bytes())
        for action in ({"open":row},{"pick":labels[1][0]}):
            try: old.act(old.window,action)
            except ValueError: pass
            else: raise AssertionError("accepted stale source")
            assert not output.exists()
        # Pass actual JSON lines through the shipped adapter command.
        target_file=work/"shell.ons"
        window=editor("연료변환").window
        payloads=[{"window":window,"action":a} for a in ({"open":row},{"pick":labels[1][0]})]
        payload="\n".join(map(encoded,payloads))+"\n"
        result=subprocess.run([sys.executable,"-X","utf8",ROOT/"experiments/ai_view/operator_review.py",pkg,
            "--exe",exe,"--rename","연료변환","--out",target_file],input=payload.encode(),capture_output=True,check=True)
        views=list(map(json.loads,result.stdout.splitlines()))
        assert len(views)==3 and views[0]==initial and views[1]["details"]==opened and views[2]==receipt
        assert target_file.read_bytes()==dest.read_bytes()
        return {"fixtures":facts,"sourceRevision":rev,"candidateRevision":receipt["revision"],"actualOwners":labels,
                "nativeAndReferenceGraphAgree":True,"portablePackAndMixedViewMatch":True,
                "staleReadAndWriteRejected":True,"sessionGuards":7,"nativeNegativeCases":4,"stdioCandidateVerified":True}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe",type=Path,default=ROOT/"build/standalone/omnis-build.exe")
    p.add_argument("--out",type=Path,default=ROOT/"output/operator-referrers-0.23")
    args=p.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    result=verify(args.exe,args.out)
    result["toolSha256"]=sha256(args.exe.read_bytes()).hexdigest()
    (args.out/"focused.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS direct uses, stale revisions, references across modules, candidate and stdio")
