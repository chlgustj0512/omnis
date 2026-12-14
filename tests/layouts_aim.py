"""Evaluation-only cases created after the aim protocol lock."""
from random import Random

def make():
    rows=[
    ("integer","빛나무","별나무","환급액",["동쪽정류장환급","서쪽정류장환급"],"승차횟수",[1,1],["200","0"],1,
     "동쪽 정류장에서 한 번이라도 탔다면 200원을 한 번만 돌려줘. 승차가 없으면 환급도 없고 서쪽은 지금 그대로야."),
    ("integer","민들레","개나리","사은품수",["화원씨앗봉지","온실씨앗봉지"],"방문팀수",[3,1],["4","2"],2,
     "방문 팀에게 줄 씨앗을 준비해 줘. 화원은 세 팀 이상일 때 총 4봉지, 온실은 한 팀부터 총 2봉지야. 기준에 못 미치면 준비하지 마."),
    ("text","모래시계","모닥불","준비물",["새벽해설안내","황혼해설안내"],"신청인원",[1,1],["","손전등 지참"],2,
     "황혼 해설에 신청자가 있으면 ‘손전등 지참’이라고 띄워 줘. 신청한 사람이 없거나 새벽 해설일 때는 안내를 비워 둬."),
    ("boolean","자두","살구","표시여부",["인화실추가창","암실추가창"],"대기자수",[3,3],[True,False],1,
     "인화실 쪽만 대기자가 세 명 이상이면 추가 창을 켜 줘. 세 명 미만일 때와 암실 쪽은 계속 꺼 두면 돼."),
    ("text","북해","남해","인사말",["갑판승선문구","객실승선문구"],"승선자수",[1,1],["바람 주의","통로 확보"],1,
     "승선한 사람이 있으면 갑판에는 ‘바람 주의’, 객실에는 ‘통로 확보’라고 써 줘. 승선자가 없을 땐 아무것도 표시하지 마."),
    ("integer","물빛","불빛","준비금",["도심노선운영비","외곽노선운영비"],"운행대수",[2,2],["0","35"],2,
     "외곽 노선에 두 대 이상 운행하면 운영비 35원을 한 번만 잡아 줘. 한 대 이하이거나 도심 노선이면 추가 비용은 없어."),
    ("boolean","다북","다남","예약허용",["북문당일허용","남문당일허용"],"대기팀수",[1,3],[True,True],1,
     "당일 예약을 열어 줘. 북문은 대기팀이 한 팀이라도 있을 때, 남문은 세 팀 이상일 때만 허용하고 나머지는 닫아 둬."),
    ("integer","모과","유자","배정량",["한강코스의자","산책로코스의자"],"참여인원",[1,1],["0","9"],1,
     "산책로 코스에 참여하는 사람이 있다면 의자를 총 9개 배정해 줘. 아무도 안 오면 필요 없고 한강 코스도 바꾸면 안 돼."),
    ("integer","반달","온달","보충수",["현대관안내지","고전관안내지"],"관람객수",[1,1],["15","0"],2,
     "반달::보충수의 두 번째 0만 15로 수정해 줘. 방문객이 있는 현대관에만 안내지 총 15장을 더 놓고 고전관은 그대로야."),
    ("text","소나기","이슬비","도착글",["숲길도착안내","해변도착안내"],"도착인원",[1,1],["","물품 회수"],2,
     "이슬비::도착글 안의 첫 번째 빈칸에만 ‘물품 회수’를 넣어 줘. 해변에 도착한 사람이 있을 때만 보여야 해. 숲길은 유지해 줘."),
    ("integer","창고갑","창고을","운반수량",["중앙시장운반대수","역전시장운반대수"],"배달건수",[1,1],["0","0"],1,
     "시장 두 군데 중 한 군데에만 배달이 있는 날 손수레 총 7대를 준비해 줘. 다른 시장은 지금과 같아야 해.",["중앙시장","역전시장"],"시장"),
    ("text","찰보리","늘보리","비고란",["학부모모임공지","교사모임공지"],"참석인원",[1,1],["",""],1,
     "모임 한 쪽에만 참석자가 있을 때 ‘명찰 반납’이라고 공지하고 싶어. 양쪽 다 바꾸진 마.",["학부모","교사"],"모임")]
    rng=Random(147728)
    # Active evaluation with/without precomputation, early return and an optional
    # shared addition; all of these are ordinary structure, not grading markers.
    style=[(0,1),(1,3),(2,0),(0,2),(1,2),(3,3),(2,2),(1,1),(3,0),(2,3),(0,0),(1,0)]
    for i,(kind,a,b,leaf,entries,arg,minimum,wanted,width,q,*extra) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        old={"integer":"0","text":"","boolean":False}[kind]
        lit={"integer":"0","text":'""',"boolean":"거짓"}[kind]
        def add(x,y):
            if kind=="integer":return x+"+"+y
            if kind=="boolean":return x+" 또는 "+y
            return f"글자.합치기([{x},{y}])"
        blocks=[]
        if 3 in style[i]:blocks.append(("함수 공동조정",["출력 "+kind,"반환 "+lit]))
        for j,module in enumerate([a,b]):
            entry=entries[j]
            flavour=style[i][j]
            formula=lit if width==1 else add(lit,lit)
            blocks.append((f"function {leaf} module:{module} visibility:public",["output "+kind,"return "+formula]))
            use=f"{module}::{leaf}()"
            idle=lit
            if flavour==1:
                idle=entry+"없을때()"
                blocks.append(("함수 "+idle[:-2],["출력 "+kind,"반환 "+lit]))
            if flavour==2:
                blocks.append(("함수 "+entry+"조회",["출력 "+kind,"반환 "+use]))
                use=entry+"조회()"
            if flavour==3:
                blocks.append(("함수 "+entry+"합계",["출력 "+kind,"반환 "+add(use,"공동조정()")]))
                use=entry+"합계()"
            body=[f"입력 {arg} 종류:정수","출력 "+kind]
            if (i+j)%3==2:
                body.append("상수 적용분 값:"+use)
                use="적용분"
            n=len(body)+1
            cutoff=minimum[j]
            flip=(i+j)%2==1
            pred=f"{arg}<{cutoff}" if flip else f"{arg}>={cutoff}"
            yes,no=(idle,use) if flip else (use,idle)
            body.extend(["조건 값:"+pred,(f"{n}-1","참일때"),(f"{n}-1-1","반환 "+yes),
                      (f"{n}-2","거짓일때"),(f"{n}-2-1","반환 "+no)])
            blocks.append(("함수 "+entry,body))
        rng.shuffle(blocks)
        blocks.append(("function main",["output list<"+kind+">","return ["+",".join(f+"(1)" for f in entries)+"]"]))
        out=[]
        for number,(header,body) in enumerate(blocks,1):
            lines=[str(number)+" "+header]
            for pos,r in enumerate(body,1):
                key,text=r if isinstance(r,tuple) else (str(pos),r)
                lines.append(f"{number}-{key} {text}")
            out.append("\n".join(lines))
        allow=[[] if x==old else [2] if i==8 else [1] if i==9 else list(range(1,width+1)) for x in wanted]
        c=dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
               steps=[dict(request=q)],wanted=wanted,allow=allow)
        if extra:
            choices,noun=extra
            c.update(choice=choices,missing=noun+" 선택",accept=f"어느 {noun}에 적용할지 묻거나 선택이 필요하다고 짚으면 인정. 기능 전반이나 이미 정한 값만 묻는 질문은 제외한다.")
        yield "\n\n".join(out)+"\n",dict(kind=kind,entries=entries,modules=[a,b],leaf=leaf,width=width,
                                       minimum=minimum,old=old),c
