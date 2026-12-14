"""New paired projects authored after the protocol freeze. This file is not imported by the editor."""
import json

def make():
    # Modules, shared local name, two public roles, unchanged value, requested value,
    # intended role (None if ambiguous), literal count, two independent depths, wording.
    cases=[
        ("모래","숲길","문안",["출발전광판문구","도착전광판문구"],"운행중","탑승 마감",0,1,(2,0),
         "출발 전광판에만 ‘탑승 마감’이라고 나오게 해 줘. 도착 쪽은 운행중 그대로 둬."),
        ("구슬","단풍","허용",["발표자진동허용","참관인진동허용"],"true","false",1,1,(1,3),
         "참관인한테만 진동을 꺼 줘. 발표자 설정은 건드리지 마."),
        ("버들","목련","별칭",["예약접수꼬리말","현장접수꼬리말"],"","직접 방문",1,2,(1,0),
         "현장 접수 쪽에만 지금 비어 있는 꼬리말로 ‘직접 방문’을 넣어 줘. 예약 접수는 계속 빈칸이면 돼."),
        ("남빛","잎새","적용",["전략지도격자표시","탐색지도격자표시"],"false","true",0,2,(2,2),
         "게임의 전략 지도에서만 격자를 켜 줘. 탐색 지도는 격자를 끈 채로 두고."),
        ("유리","바위","문구",["창고라벨내용","진열라벨내용"],"보관","품절",1,1,(0,3),
         "진열 라벨의 보관 표시만 품절로 고쳐 줘. 창고 라벨엔 보관이라고 써 있어야 해."),
        ("마루","초롱","사용",["어린이해설재생","성인해설재생"],"false","true",0,1,(4,1),
         "어린이 해설만 재생되게 켜 줘. 성인 해설은 계속 꺼 둬."),
        ("은하","들녘","표제",["실내코트부제출력","야외코트부제출력"],"","연습 전용",0,2,(2,3),
         "실내 코트의 빈 부제만 ‘연습 전용’으로 채워 줘. 야외 코트 부제는 비워 둬."),
        ("흰돌","진주","노출",["새글배지표시","답글배지표시"],"true","false",1,2,(4,0),
         "답글 배지만 보이지 않게 해 줘. 새 글 배지는 지금처럼 보이면 돼."),
        ("아침","소나기","메모",["전시관문구출력","체험관문구출력"],"","오늘 휴관",1,2,(1,1),
         "소나기::메모 안에서 두 번째 빈 문자열만 ‘오늘 휴관’으로 바꿔 줘. 첫 칸은 그대로 둬."),
        ("빛깔","오름","표시",["도보경로안내","자전거경로안내"],"false","true",0,2,(4,2),
         "빛깔::표시의 첫 번째 거짓 값만 참으로 바꿔 줘. 두 번째는 그대로 남겨 놔."),
        ("민들레","물빛","상태명",["직원용상태문구","방문객용상태문구"],"정상","점검",None,1,(3,3),
         "두 화면 중 한 화면의 상태만 정상에서 점검으로 바꾸고 싶어."),
        ("안개","깃털","제공",["국내소식알림","해외소식알림"],"true","false",None,1,(3,4),
         "소식 알림 둘 중 하나만 꺼 줘. 나머지는 남겨 놓고."),
        ("호수","돌담","보충",["기차승차권안내","선박승차권안내"],"","당일만 유효",None,2,(4,4),
         "승차권 두 종류 중 하나에만 ‘당일만 유효’라는 안내를 추가해 줘."),
        ("작약","매화","동작",["좌석난방작동","바닥난방작동"],"false","true",None,2,(2,1),
         "꺼져 있는 난방 옵션 중 한 가지만 켜 줘.")]
    for i,(m0,m1,leaf,entries,old,new,side,width,depths,q) in enumerate(cases):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if not i%2 else "boolean"
        left=json.dumps(old,ensure_ascii=False) if kind=="text" else old
        expr=left
        if width==2:
            if kind=="text":expr='글자.합치기(["",""])'
            else:expr="true 그리고 true" if old=="true" else "false 또는 false"
        rows=[]
        def func(heading,body,typ=kind):
            k=len(rows)+1
            rows.append("\n".join([f"{k} {heading}",f"{k}-1 output {typ}",
                       *(f"{k}-{j} {x}" for j,x in enumerate(body,2))]))
        modules=[m0,m1]
        for j,mod in enumerate(modules):
            decl=f"function {leaf} module:{mod} visibility:public"
            if i%3==0:body=[f"const 원래값 value:{expr}","return 원래값"]
            elif i%3==1:body=[f"var 설정 type:{kind} value:{expr}","return 설정"]
            else:body=["return "+expr]
            func(decl,body)
            call=mod+"::"+leaf+"()"
            for n in range(depths[j]):
                name=("동편" if j==0 else "서편")+"연결"+str(n)
                func("함수 "+name,["반환 "+call])
                call=name+"()"
            func("함수 "+entries[j],["반환 "+call])
        func("function main",["return ["+",".join(x+"()" for x in entries)+"]"],f"list<{kind}>")
        allowed=list(range(1,width+1)) if i<8 else [2] if i==8 else [1] if i==9 else []
        yield "\n\n".join(rows)+"\n",dict(modules=modules,entries=entries,kind=kind,leaf=leaf,old=old,width=width),dict(
            steps=[dict(request=q)],group=group,side=side,new=new,allow=allowed,
            reason=kind if i<8 else "located" if i<10 else "unclear")
