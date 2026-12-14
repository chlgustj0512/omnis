"""Check candidate display only. Never ask the model or offer a synthetic correct edit."""
import sys
from trial_approval import ROOT,OUT,SUITE,PROJECTS,BASE,LOG,read,lines,seal,digest,f,prior,old,literal,on_host

SOURCE=ROOT/"src/tools/clauses/role_spacing.py"
reader=f.module("role_spacing",SOURCE)

def check():
    standard=prior.last.prior.before
    adapter=reader.SpacedRoles(standard.revised)
    revised=old.core(adapter)
    projects=read(PROJECTS)["projects"]
    cases=read(SUITE)["cases"]
    cases_changed=[]
    with on_host():
        for i,c in enumerate(cases[:12]):
            project=projects[i]
            path=BASE/str(i)
            src,lock,*libs=literal.paths(path)
            request=c["steps"][0]["request"]
            outputs=[]
            for cls in (standard.Revised,revised):
                app=cls(src,lock,libs)
                app.request_text=request
                result=app.accept(dict(tool="list"),app.tools())
                assert not any(x["command"]=="save-literals" for x in app.log)
                outputs.append(result)
            before,after=outputs
            assert literal.files(path)==project["files"]
            side=c["side"]
            assert after["변경"]=="앱::"+project["roles"][side]
            assert after["보호"]=="앱::"+project["roles"][1-side]
            assert all(q in request for q in after["요청근거"])
            assert {v["함수"] for v in after["편집후보"]}=={
                project["names"][side]+"::"+project["branches"][side][j][0] for j in c["allow"]}
            if before!=after:
                assert before.get("도구")=="ask"
                assert all(x["target"] in {b["target"] for b in before["목록"]} for x in after["편집후보"])
                sessions=[x for x in lines(LOG) if x["project"]==i]
                assert len(sessions)==4 and all(v["status"]=="ask" and v["turns"][0]["result"].get("확인필요") for v in sessions)
                cases_changed.append(dict(case=i+1,change=after["변경"],keep=after["보호"],quotes=after["요청근거"],
                                         candidates=len(after["편집후보"])))
    assert [q["case"] for q in cases_changed]==[6,10]
    roles=["앱::밤배송","앱::낮배송"]
    def choose(q): return adapter.resolve(q,roles,[])
    past=["밤 배송을 올려 줘.","밤  배송은 올려. 낮 배송은 건드리지 마.","낮 배송을 내려 줘."]
    for q,k in zip(past,[0,0,1]):
        name,_,spans=choose(q)
        assert name==roles[k] and all(q[a:b]==s for a,b,s in spans)
    unclear=["밤만 바꿔.","밤 배송소를 올려 줘.","밤 배송을 바꾸지 마.",
             "밤 배송을 올려. 밤 배송은 건드리지 마.","둘 다 올려. 밤 배송은 건드리지 마.",
             "밤 배송을 올려. 낮 배송은 건드리지 마. 다시 낮 배송도 올려.",
             "밤 배송과 낮 배송을 모두 올려.","밤 배송을 올려 줘?","밤 배송 말고 어느 쪽을 바꿔.",
             "낮 배송은 건드리지 마.","없는이름::경로에서 밤 배송을 올려."]
    for q in unclear: assert not choose(q),q
    return dict(source=digest(SOURCE),caseCount=12,changed=cases_changed,clear=past,unresolved=unclear,
                developmentOnly=True,modelCalls=0,saves=0)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    path=OUT/"spacing.json"
    doc=check()
    if "--record" in sys.argv: seal(path,doc)
    assert doc==read(path)
    print(doc["changed"])
