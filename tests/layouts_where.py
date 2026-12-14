"""Sealed evaluation-only tasks. The model never receives this module."""
from random import Random

def make():
    rows=[
    ("integer","윤슬","햇살","지급수량",["나루터물병","전망대물병"],"탐방객수",[2,2],["0","6"],1,
     "전망대에 두 명 이상 오면 물을 총 6병 준비해 줘. 혼자 오거나 아무도 없으면 준비하지 마. 나루터 쪽은 그대로 둬."),
    ("text","여울","샛강","자막",["다도반준비안내","매듭반준비안내"],"등록인원",[1,3],["찻잔 지참",""],2,
     "다도반에 한 명이라도 등록하면 ‘찻잔 지참’이라고 보여 줘. 비어 있으면 문구 없이 두고 매듭반은 손대지 마."),
    ("boolean","소라","고둥","가동",["안뜰분수","뒤뜰분수"],"관람팀수",[5,1],[True,True],1,
     "분수 켜는 기준을 적용해 줘. 관람팀이 안뜰은 5팀부터, 뒤뜰은 한 팀부터 켜지게 해 줘. 각 기준에 못 미치면 꺼져 있어야 해."),
    ("integer","물결","파문","할당",["송이반붓","열매반붓"],"출석수",[1,4],["7","12"],2,
     "수업용 붓을 송이반은 출석 한 명부터 총 7자루, 열매반은 네 명 이상일 때 총 12자루 배정해 줘. 기준에 못 미친 반은 0자루야."),
    ("integer","진달래","산수유","조정액",["여객선운임보정","유람선운임보정"],"승선횟수",[3,3],["-50","0"],2,
     "여객선을 세 번 이상 탔을 때 운임 보정값을 -50으로 한 번만 적용해 줘. 그 미만은 0이고 유람선은 유지해 줘."),
    ("text","은하","달빛","문패",["천체관입구","기록관입구"],"대기인원",[1,2],["줄 서기","표 준비"],1,
     "입구 화면에 대기 안내를 넣자. 천체관은 한 명이라도 기다리면 ‘줄 서기’, 기록관은 두 명 이상일 때 ‘표 준비’로 보여 줘. 나머지는 빈 문구로 둬."),
    ("boolean","온기","한기","열림",["배움방추가회차","놀이방추가회차"],"신청건수",[4,4],[False,True],2,
     "놀이방만 신청이 네 건 이상이면 추가 회차를 열어 줘. 네 건 미만이면 닫아 두고 배움방은 그대로 둬."),
    ("integer","오솔길","숲속","제공분",["연못가돗자리","잔디밭돗자리"],"참가팀수",[1,5],["3","0"],1,
     "연못가는 참가팀이 있으면 돗자리 총 3개를 내주고 없으면 내주지 마. 잔디밭은 바꾸지 말아 줘."),
    ("text","자갈","모래","요청문",["소극장퇴장안내","대극장퇴장안내"],"잔류인원",[2,2],["","소지품 확인"],2,
     "모래::요청문의 두 번째 빈 문자열만 ‘소지품 확인’으로 바꿔 줘. 대극장에 두 명 이상 남아 있을 때만 보이고 소극장은 유지해야 해."),
    ("integer","초록","주황","배부량",["주말반도안","평일반도안"],"수강인원",[3,1],["9","0"],2,
     "초록::배부량에서 첫 번째 0만 9로 바꿔 줘. 주말반 수강 인원이 3명 이상일 때 도안 총 9장이고, 평일반은 손대지 마."),
    ("text","달개비","패랭이","주의문",["실내장연습안내","야외장연습안내"],"연습인원",[1,1],["",""],1,
     "연습장 두 군데 중 한 곳만 사람이 있으면 ‘장비 반납’이라고 안내하고 싶어. 다른 한 곳은 바꾸지 마.",["실내장","야외장"],"연습장"),
    ("integer","봉선화","나팔꽃","기본수",["유아부대여판","초등부대여판"],"신청팀수",[3,3],["0","0"],2,
     "두 부문 가운데 하나에만 세 팀 이상 신청하면 대여판 총 8개를 준비하게 해 줘. 나머지 부문은 그냥 두고.",["유아부","초등부"],"부문")]
    rng=Random(482170)
    # Independent forwarding paths with different depths and early computation.
    paths=[(2,0),(0,3),(2,1),(1,3),(3,2),(1,2),(0,2),(3,0),(2,2),(1,0),(2,3),(3,1)]
    for i,(kind,a,b,leaf,entries,arg,minimum,wanted,width,msg,*extra) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        old={"integer":"0","boolean":False,"text":""}[kind]
        lit={"integer":"0","boolean":"거짓","text":'""'}[kind]
        double={"integer":"0+0","boolean":"거짓 또는 거짓","text":'글자.합치기(["",""])'}[kind]
        blocks=[]
        for j,mod in enumerate([a,b]):
            key=entries[j]
            blocks.append((f"함수 {leaf} 모듈:{mod} 범위:공개",["출력 "+kind,"반환 "+(lit if width==1 else double)]))
            use=mod+"::"+leaf+"()"
            for step in range(paths[i][j]):
                name=key+["설정","준비","전달"][step]
                blocks.append((f"function {name}",["output "+kind,"return "+use]))
                use=name+"()"
            blank=lit
            if (i+j)%3!=0:
                name=key+"대상없음"
                blocks.append(("함수 "+name,["출력 "+kind,"반환 "+lit]))
                blank=name+"()"
            body=[f"입력 {arg} 종류:정수","출력 "+kind]
            if (2*i+j)%4 in (1,2):
                body.append("상수 설정분 값:"+use)
                use="설정분"
            flip=(i+j)%2==0
            n=len(body)+1
            cut=minimum[j]
            predicate=f"{arg}<{cut}" if flip else f"{arg}>={cut}"
            yes,no=(blank,use) if flip else (use,blank)
            body.extend(["조건 값:"+predicate,(f"{n}-1","참일때"),(f"{n}-1-1","반환 "+yes),
                         (f"{n}-2","거짓일때"),(f"{n}-2-1","반환 "+no)])
            blocks.append(("함수 "+key,body))
        rng.shuffle(blocks)
        blocks.append(("function main",["output list<"+kind+">","return ["+",".join(k+"(1)"for k in entries)+"]"]))
        source=[]
        for idx,(name,body) in enumerate(blocks,1):
            lines=[f"{idx} {name}"]
            for nr,item in enumerate(body,1):
                key,text=item if type(item) is tuple else (str(nr),item)
                lines.append(f"{idx}-{key} {text}")
            source.append("\n".join(lines))
        allow=[[] if v==old else [2] if i==8 else [1] if i==9 else list(range(1,width+1))for v in wanted]
        case=dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
                  steps=[dict(request=msg)],wanted=wanted,allow=allow)
        if extra:
            choices,noun=extra
            case.update(choice=choices,missing=noun+" 선택",accept=f"어떤 {noun}에 적용할지 묻거나 그 선택이 필요하다고 밝혀야 한다. 값만 재확인하거나 막연한 질문은 제외한다.")
        yield "\n\n".join(source)+"\n",dict(kind=kind,entries=entries,modules=[a,b],leaf=leaf,
                        width=width,minimum=minimum,old=old),case
