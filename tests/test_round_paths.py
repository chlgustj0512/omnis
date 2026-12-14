"""Explicit occurrence logic lives in an authored program, never inferred from a menu."""
import json
from pathlib import Path
import tempfile
from test_build_paths import (ROOT,OUT,TOOL,STAGE,FILES,EXE,PRIOR,FRESH,QUERY,DEST,ident,previous,packed,
                              compile_case,ok,rejected,digest,revision,pin)
from review_build_paths import review

SOURCE=ROOT/"tests/회차별체력.omni"
TARGET=ident("2-12-2-1-1","rounds")
OTHER=ident("2-12-2-2-1","rounds")

def audit(export=False):
    base_text=SOURCE.read_text(encoding="utf8")
    report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"source":digest(SOURCE),"prior":digest(PRIOR),
            "target":TARGET,"other":OTHER,"cases":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        old=previous(work)
        approved=None
        for n in (2,0,1,3,9):
            sub=work/str(n);sub.mkdir()
            text=base_text.replace("횟수:2",f"횟수:{n}")
            src=packed(sub,"rounds",text); rev=revision(src)
            initial=[[100,v]+[80]*n for v in (40,60)]
            changed=[[100,v]+[90 if k==2 else 80 for k in range(1,n+1)] for v in (40,60)]
            info=compile_case(sub,src,old,initial)
            if n==2:
                assert json.loads(ok(EXE,"run",OUT/"게임체력.ons"))==initial
                assert rev!=revision(OUT/"게임체력.ons")
                # OBC retains the input basename, locations and identities.
                # Repack the unpacked source under the same basename and
                # compare both package bytes and compiled output bytes.
                report["plain"]=compile_case(sub,SOURCE,old,initial)
                unpacked=sub/"unpacked.omni"
                ok(EXE,"unpack",src,unpacked)
                report["unpacked"]=compile_case(sub,unpacked,old,initial)
                restored=sub/"again";restored.mkdir()
                same=restored/src.name
                ok(FRESH,"pack",same,unpacked)
                assert src.read_bytes()==same.read_bytes()
                assert compile_case(restored,same,old,initial)["image"]==info["image"]
            menu=json.loads(ok(TOOL,"find-reads",src,rev,*QUERY,*DEST,"--write","set","--writes"))
            same=[m for m in menu["matches"] if m["from"]=="회복값"]
            assert {m["statement"] for m in same}=={TARGET,OTHER} and all(m["inLoop"] for m in same)
            dst=sub/"second.ons"
            if approved:
                rejected("E_REVISION",TOOL,"edit-members",src,*approved.arguments(dst)[1:])
            rejected("E_MEMBER",TOOL,"edit-members",src,rev,dst,*QUERY,"회복값","int","90",*DEST,"--write","set")
            assert not dst.exists()
            review_site=review(TOOL,src,rev,*QUERY,into="체력",statement=TARGET,scope="statement",value=90)
            assert review_site.selected.in_loop and review_site.selected.source=="회복값"
            command=review_site.confirmed(revision=rev,statement=TARGET,scope="statement")
            if n==2: approved=command
            args=command.arguments(dst)
            stamp=ok(TOOL,"edit-members",*args).decode().strip()
            proof=json.loads(ok(TOOL,"verify-members",*args,"--stats"))
            assert proof["verified"] and proof["revision"]==stamp and proof["count"]==1 and proof["candidateWordReads"]==1
            approved_source=text.replace("2-12-2-1-1 바꾸기 대상:체력 값:설정(회복값)","2-12-2-1-1 바꾸기 대상:체력 값:설정(90)")
            manual=sub/"hand.omni";manual.write_bytes(pin(approved_source,"rounds",0,True).encode())
            direct=sub/"hand.ons";ok(FRESH,"pack",direct,manual)
            assert direct.read_bytes()==dst.read_bytes() and digest(src)==info["sha256"]
            after=compile_case(sub,dst,old,changed)
            wrong=review(TOOL,src,rev,*QUERY,into="체력",statement=OTHER,scope="statement",value=90)
            other=wrong.confirmed(revision=rev,statement=OTHER,scope="statement")
            rejected("E_EDIT_MISMATCH",TOOL,"verify-members",*other.arguments(dst))
            if n==2:
                report["request"]=list(args[3:])
                for path,name in [(src,"회차별체력.ons"),(dst,"두번째회복.ons")]:
                    if export: (OUT/name).write_bytes(path.read_bytes())
                    assert digest(OUT/name)==digest(path)
            report["cases"][str(n)]={"revision":rev,"before":info,"after":after,"proof":proof,"matchingSources":same}
        assert len({r["revision"] for r in report["cases"].values()})==5
    return report

if __name__=="__main__":
    report=audit(True)
    (OUT/"rounds.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(report["target"],report["cases"]["2"]["revision"],report["request"])
    print("PASS",[(n,r["after"]["value"][0]) for n,r in report["cases"].items()])
