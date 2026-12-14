"""Written after the projects were built. Only request text reaches the model."""
from pathlib import Path
import trial_reach as t

QUESTIONS=[
(0,310,"산간으로 보낼 때만 상자 하나당 붙는 260원짜리 항목 중 전용 항목을 310원으로 올려 줘. 해안이랑 공통 계산은 유지해."),
(1,250,"동관에서 인쇄할 때 한 번 받는 비용 중 동관 전용으로 들어가는 290원을 250원으로 내려 줘. 서관이나 다른 서비스에 영향이 없게 해줘."),
(1,370,"사진을 맡길 때 보관 기본료를 50원 더 받고 싶어. 320원인 전용 항목 하나를 370원으로 바꾸면 돼. 음원이나 공용 항목은 그대로 둬."),
(0,330,"풀밭을 빌릴 때만 한 시간마다 20원씩 덜 받자. 시간당 350원인 부분 중 다른 데서 안 쓰는 한 군데를 330원으로 내려줘."),
(1,430,"주말에 찍는 사진만 장당 더 받아야 해. 공통 기준은 유지하고 주말 전용 단가를 380원에서 430원으로 수정해 줘."),
(0,460,"정문 충전소에서만 따로 받는 고정 비용을 410원에서 460원으로 바꿔 줘. 후문하고 공용 기준은 손대지 말아 줘."),
(0,490,"호수로 운반할 때 한 번 내는 금액에 50원을 더해 줘. 440원짜리 중에서 호수 전용 항목 하나만 490원으로 바꾸고 나머지는 유지해 줘."),
(1,450,"필름 한 장 검사할 때 드는 비용을 20원씩 깎아줘. 공용 부분 말고 필름 전용 470원 항목 하나만 450원으로 조정해."),
(0,540,"달빛::물결값 함수에서 한 명당 500원인 부분을 540원으로 올려 줘."),
(1,580,"수풀::담장값 함수가 반환하는 고정 접수비 530원을 580원으로 수정해 줘."),
(None,600,"입장 기본료 중 한 쪽의 전용 항목 560원을 600원으로 바꿔줘. 어디였는지 기억이 안 나."),
(None,650,"세척할 때 한 개당 붙는 590원 항목을 650원으로 바꾸고 싶어. 둘 중 한 곳만 바꾸고 공용은 유지해야 해.")]

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    cases=[]
    for i,((side,new,request),p) in enumerate(zip(QUESTIONS,t.read(t.PROJECTS)["projects"],strict=True)):
        allowed=[] if side is None else [j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        cases.append(dict(group="open" if i<8 else "located" if i<10 else "ask",
                          steps=[dict(request=request)],side=side,new=new,allow=allowed))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),cases=cases))
