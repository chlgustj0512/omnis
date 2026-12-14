"""The Omnis position planner and a linked asynchronous caller."""
from test_project_items import EXE,BEFORE,ROOT,OUT,PRIOR,save,get,checked,json,Path,sys,digest,tempfile
from source_fixture import pin
def run(w):
    image=EXE.parent/"profile.obc"
    def row(site=1,want=0,size=3,hits=1,chosen=2,same="거짓"):
        return f"목록수정::칸조건(site:{site},want:{want},size:{size},hits:{hits},chosen:{chosen},same:{same})"
    results=[]
    for rows,expected in [([],("E_COUNT",0)),([row()],"성공([2])"),([row(),row(site=2)],"성공([2, 2])"),
           ([row(),row(chosen=3)],"성공([2, 3])"),([row(),row()],("E_OVERLAP",2)),
           ([row(same="참")],("E_SAME",1)),([row(want=4)],("E_INDEX",1)),([row(hits=2)],("E_MULTIPLE",1)),
           ([row(hits=0)],("E_MISSING",1)),([row(hits=0,want=1)],("E_PRIOR",1)),([row(site=0)],("E_ROW",1)),
           ([row(),row(hits=4)],("E_ROW",2)),([row(want=3)],("E_ROW",1)),([row(chosen=4)],("E_ROW",1))]:
        s="["+",".join(rows)+"]"
        if type(expected)==tuple:expected=f'실패(목록수정::거절(ordinal: {expected[1]}, reason: "{expected[0]}"))'
        for tool in (EXE,BEFORE):
            assert checked(tool,"run",image,"목록수정::위치계획","--arg",s).stdout.decode().strip()==expected
        results.append(expected)
    spec=(PRIOR/"발주수량.omni").read_text("utf8").split("\n2 함수 주함수")
    f=w/"producer.omni";p=w/"producer.ons";consumer=w/"consumer.omni";lock=w/"omnis.lock"
    f.write_bytes(pin(spec[0].replace("1 함수 발주","1 함수 발주 모듈:발주처 범위:공개"),"발주예시",1,True).encode())
    consumer.write_bytes(("2 함수 주함수 모듈:앱 범위:공개"+spec[1].replace("발주()","수량표::발주()")).encode())
    checked(BEFORE,"pack",p,f);checked(BEFORE,"lock",lock,p,"발주처","수량표")
    args=["--lock",lock,"--library",p]
    start=checked(EXE,"go",consumer,"앱::주함수",*args).stdout.decode().strip()
    assert start=="성공(성공(15))"
    view=json.loads(checked(EXE,"items",consumer,*args).stdout)
    item,=view["rows"]
    transitions={}
    for n,result in [("0","성공(성공(8))"),("-7",'성공(실패(실행실패("음수 수량")))')]:
        flags=[consumer,*args,"--session",view["session"],"--set",str(item["site"]),"7",n]
        plan=json.loads(checked(EXE,"preview-items",*flags).stdout)
        out=w/n
        assert json.loads(checked(EXE,"save-items",*flags,"--expect",plan["ticket"],"--out",out).stdout)==plan
        for tool in (EXE,BEFORE):
            assert checked(tool,"run",out/"program.obc","앱::주함수").stdout.decode().strip()==result
        transitions[n]=result
    assert checked(EXE,"go",consumer,"앱::주함수",*args).stdout.decode().strip()==start
    return dict(binary=digest(EXE),profile=digest(image),cases=results,original=start,linked=transitions)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("policy",r)
    print("PASS",len(r["cases"]),r["linked"])
