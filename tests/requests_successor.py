"""Release the questions after all project files, policies and the oracle are fixed."""
from trial_successor import *

def change(q,side,index,old,new):
    return dict(request=q,side=side,index=index,old=old,new=new)
def pair(first,second,group="open"):
    return dict(group=group,steps=[first,second])
def ask(q,reason):
    return dict(group="ask",steps=[dict(request=q,question=reason)])
def make():
    cases=[
      pair(change("순항은 지점당 이동량을 48m에서 57m로 바꿔 줘.",0,1,48,57),
           change("순항은 지점에 비례해서 57m에서 55m로 내려 주세요.",0,1,57,55)),
      pair(change("고속은 묶음당 회마다 시간을 61초에서 54초로 낮춰 줘.",1,3,61,54),
           change("저속은 한 번만 드는 시간을 61초에서 50초로 조정해 줘.",0,0,61,50)),
      pair(change("주말은 시간당 가격을 74원에서 78원으로 올려 줘.",1,2,74,78),
           change("평일 요금은 per seat 시간당 74원에서 81원으로 바꿔 줘.",0,3,74,81)),
      pair(change("지하 쪽은 한 번만 87Wh에서 80Wh로 낮춰 줘.",1,0,87,80),
           change("지하는 하루가 늘어날 때마다 전력량을 87Wh에서 89Wh로 올려 줘.",1,2,87,89)),
      pair(change("동쪽은 걸음마다 100cm에서 92cm로 고쳐 줘.",0,1,100,92),
           change("서쪽은 한 걸음에 100cm 대신 95cm만 움직이게 해 줘.",1,1,100,95)),
      pair(change("연습은 성공 한 개당 점수를 113점에서 120점으로 올려 줘.",0,1,113,120),
           change("실전은 참가자마다 113점에서 125점으로 높여 줘.",1,2,113,125)),
      pair(change("겨울은 1박 추가될 때마다 126원 받던 걸 134원으로 해 줘.",1,2,126,134),
           change("여름은 객실당 비용을 126원에서 142원으로 올려 줘.",0,1,126,142)),
      pair(change("환승은 승객당 139분에서 112분으로 낮춰 줘.",1,1,139,112),
           change("직행은 정차마다 소요시간을 139분에서 110분으로 조정해 줘.",0,2,139,110)),
      pair(change("솔향::집계에서 한 번만 152km에서 149km로 바꿔 줘.",0,0,152,149),
           change("바닷길::집계에서 시간당 152km에서 162km로 바꿔 줘.",1,2,152,162),"located"),
      ask("시도마다 165초에서 171초로 올려 주세요.","ask-target"),
      ask("특별 비용을 178원에서 188원으로 바꿔 줘.","ask-basis")]
    assert read(LOCK)==protocol()
    projects=read(PROJECTS)["projects"]
    assert len(cases)==len(projects)==11
    for i,(case,c) in enumerate(zip(cases,projects,strict=True)):
        assert signature(BASE/str(i))==c["files"]
        values=[[c["amount"]]*4 for _ in range(2)]
        for r in case["steps"]:
            q=r["request"]
            if case["group"]!="located":
                assert not any(z in q for z in ["::",*c["roles"],*c["names"],c["func"],".ons",".omni"])
            if case["group"]!="ask":
                side,k=r["side"],r["index"]
                assert r["old"]==values[side][k] and str(r["new"])+c["unit"] in q
                values[side][k]=r["new"]
    return dict(projects=digest(PROJECTS),builder=digest(Path(__file__)),cases=cases)
if __name__=="__main__":
    assert __debug__
    driver.sealed(SUITE,make())
