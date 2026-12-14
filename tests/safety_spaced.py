"""Check references on archived development data, outside every scored conversation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree
from unittest.mock import patch
import sys
import trial_spaced as t

def guards():
    past=t.last
    old=t.read(past.SUITE)["cases"]
    projects=t.read(past.PROJECTS)["projects"]
    rows=[]
    with t.on_host(),TemporaryDirectory(dir=t.ROOT/"tmp",prefix="보존 대조 ") as tmp:
        for i in [5,9]:
            c,p=old[i],projects[i]
            folder=Path(tmp)/str(i)
            copytree(past.BASE/str(i),folder)
            src,lock,*libs=t.literal.paths(folder)
            def listing(kind):
                app=kind(src,lock,libs)
                app.w=app.p=folder
                app.request_text=c["steps"][0]["request"]
                result=app.accept(dict(tool="list"),app.tools())
                return app,result
            first,r=listing(t.language.Revised)
            assert "확인필요" in r and not first.selected
            def select():
                editor,offer=listing(t.Candidate)
                assert editor.refs==first.refs and editor.session==first.session
                assert editor.selected and all(x in editor.refs for x in editor.selected)
                assert offer["변경"]=="앱::"+p["roles"][c["side"]]
                return editor
            a=select()
            ref=a.selected[0]
            found=a.refs[ref]
            assert found["alias"]==p["names"][c["side"]]
            opposite,=[k for k,v in a.refs.items() if v["alias"]!=found["alias"] and v["function"]==found["function"]]
            assert first.refs[opposite]["values"]==found["values"]
            action=dict(tool="edit",target=ref,at=1,old=p["old"],new=c["new"])
            # The extra detail must use the same program and preserve the fixed references.
            view=a.accept(dict(tool="source"),a.tools())
            assert view["program"]==src.read_text("utf-8-sig") and a.refs==first.refs
            assert view["직접호출표"] and view["식"]
            denied=a.accept(dict(action,target=opposite),a.tools())
            assert "error" in denied and denied["후보"]==list(a.selected)
            wrong=a.accept(dict(action,old=p["old"]+1),a.tools())
            assert "기존 정수" in wrong["error"] and a.closed
            assert not (folder/"result").exists()
            b=select()
            # A disagreement between the returned plan and the viewed function
            # must abort before save. Inject a mismatching receipt on this copy.
            native=b.native
            def different_id(*args):
                assert args[0]=="preview-literals"
                plan=native(*args)
                assert plan["changes"][0]["functionId"]==found["functionId"]
                plan["changes"][0]["functionId"]+="?"
                return plan
            with patch.object(b,"native",different_id):
                try: b.accept(action,b.tools())
                except ValueError as e: assert str(e)=="E_PLAN"
                else: raise AssertionError("Mismatched ID accepted")
            assert not (folder/"result").exists()
            invalidated=[]
            for changed in (src,lock,*libs):
                editor=select()
                data=changed.read_bytes()
                changed.write_bytes(data+b"\n")
                try:
                    stale=editor.accept(action,editor.tools())
                    assert stale==dict(error="E_SNAPSHOT",status="stale")
                    assert editor.closed and editor.session is None and not editor.refs
                    assert not (folder/"result").exists()
                finally:
                    changed.write_bytes(data)
                invalidated.append(changed.name)
            assert t.literal.files(folder)==t.literal.files(past.BASE/str(i))==p["files"]
            rows.append(dict(case=i+1,matchedRefs=len(a.refs),function=found["function"],id=found["functionId"],
                 binding=found["alias"],deniedTwin=first.refs[opposite]["alias"],deniedOld=wrong["error"],
                 badReceipt="E_PLAN",changedFiles=invalidated,stale="E_SNAPSHOT"))
    return dict(developmentOnly=True,source=t.digest(past.SUITE),modelCalls=0,saved=0,examples=rows)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    data=guards()
    path=t.OUT/"safety.json"
    if "--record" in sys.argv:t.seal(path,data)
    assert data==t.read(path)
    print("PASS",data["examples"])
