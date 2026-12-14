"""Development-only test. Does not read any responses or questions from trial 133."""
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json,subprocess,sys
import test_reach
import trial_consent as t
from gate_consent import guard,reader,compile_rule,BIN

def check():
    cfg=t.protocol()
    for key in ["prompt","split","schema","seeds","turns","edits","hash","options"]:
        assert cfg[key]==t.read(t.last.LOCK)[key]
    old=[]
    for suite in (t.last.last.SUITE,t.last.SUITE):
        rows=t.read(suite)["cases"]
        for c in rows:
            result=guard.inspect(c["steps"][0]["request"])
            assert result["code"]!=4 and bool(result["question"])==(c["group"]=="ask"),(c,result)
        old.append(t.digest(suite))
    clear=["사용자가 동의하는 경우에만 할인되는 기능의 금액을 지금 수정해 줘.",
           "지금 회원이 승인하면 작동하는 기능의 기본값을 고쳐 줘.",
           "동의할 때에만 적용되는 할인을 바로 올려 줘.",
           "승인이 나면 계산되는 비용을 지금 낮춰 줘.",
           "고객이 동의하면 붙는 요금을 즉시 바꿔 줘."]
    hold=["고객이 동의하면 그때 비용을 올려 줘.","고객이 동의하면 적용해 줘.",
          "동의하면 붙는 요금을 올려 줘.","승인되면 바로 고쳐 줘.",
          "동의하면 붙는 요금을 지금 바꿔 줘. 하지만 결재가 아직 안 났어.",
          "검토만 해 줘. 동의받으면 수정해 줘.","승인되면. 지금 고쳐 줘.",
          "동의하면 붙는 금액이야. 지금 바꿔 줘.","승인되면 고객이 동의하면 붙는 금액을 지금 바꿔 줘.",
          "위원회에서 동의할 때에만 복도 좌석 기본료를 조정해 줘.",
          "동의서를 받은 다음에만 수정해 줘.","아직 승인 전이야.",
          "허가가 떨어지면 그때 화면을 수정해 줘.","결재를 받기 전에 적용하지 마."]
    for q in clear: assert guard.inspect(q)["code"]==1,q
    for q in hold: assert guard.inspect(q)["code"] in (2,3),q
    with TemporaryDirectory(dir=t.ROOT/"tmp") as folder,t.on_host():
        w=Path(folder)
        image=w/"scope.obc"
        compile_rule(image)
        probes=[([],0),(["조건","기능","수정"],2),(["조건","현재","수정"],2),
                (["현재","조건","기능","수정"],1),(["현재","조건","기능","경계","수정"],2),
                (["조건","기능","현재","수정","경계","조건"],2),(["기능"],4),
                (["허용"],4),(["조건","기능","현재","수정","보류"],3)]
        for events,expected in probes:
            data=json.dumps(events,ensure_ascii=False)
            assert int(subprocess.check_output([BIN,"run",image,"변경조건::구분","--arg",data]))==expected
        image.write_bytes(image.read_bytes()+b"!")
        broken=reader.Reader(BIN,image,guard.approval,guard.future)
        assert broken.inspect(clear[0])["code"]==4 and broken.question(clear[0])
        dev=test_reach.dev()
        dev.update(roles=["낮배송","밤배송"],condition="수령동의")
        p=w/"dev"
        files=t.f.build(p,dev)
        src,lock,*libs=t.literal.paths(p)
        def refuse(*a):raise AssertionError("Model access")
        for stale in (False,True):
            app=t.Candidate(src,lock,libs)
            with patch.object(app,"hashes",return_value=[] if stale else app.initial):
                result=app.run(hold[0],refuse,t.f.view.PROMPT)
            assert result["status"]==("stale" if stale else "ask")
            assert app.closed and not app.refs and not app.session and not app.selected
            assert not result["commands"] and not result["turns"]
            try:app.run(hold[0],refuse,t.f.view.PROMPT)
            except ValueError as e: assert str(e)=="E_CLOSED"
            else: raise AssertionError("Closed review reopened")
        assert t.literal.files(p)==files
        # A real write on a disposable development copy passes only after both branches are tested.
        case=dict(group="open",side=0,allow=[1,2],new=21,steps=[dict(request="고객이 동의하면 붙는 낮 배송 비용을 지금 21원으로 바꿔 줘.")])
        dev["files"]=files
        def edit(msg,schema,j):
            if j==0: op=dict(tool="list")
            elif j==1:
                sel=json.loads(msg[-1]["content"])["편집후보"][0]
                op=dict(tool="edit",target=sel["target"],old=9,new=21,at=1)
            else: raise AssertionError(msg)
            return dict(answer=json.dumps(op),input=1,output=1)
        actual=t.execute(p,w,dev,case,"split",edit)
        assert actual["verdict"]["complete"] and len(actual["verdict"]["observed"]["conditional"])==6
        assert actual["policy"]["code"]==1
    return dict(developmentOnly=True,sources=old,clear=clear,hold=hold,native=len(probes),
                archived=64,corruptImage="ask",stale="stale",reopened=False,branches=6,modelCalls=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if not t.gate.IMAGE.exists():compile_rule(t.gate.IMAGE)
    data=check()
    print("PASS",data["archived"],data["native"],data["branches"])
