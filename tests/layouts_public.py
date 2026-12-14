"""New projects written after protocol 7927d501. No development task is included."""
from random import Random

def make():
    rows=[
    ("청동","매실","달력","짧은글",["도서관신착도서스티커","도서관인기도서스티커"],["신간",""],2,
     "책이 한 권 이상이면 새로 들어온 책 쪽 한 곳만 ‘신간’ 스티커를 붙여 줘. 인기 도서는 빈칸으로 두고 책이 없을 때도 계속 비워 둬."),
    ("은방울","단풍","도화지","지급분",["도보완주추가점수","자전거완주추가점수"],["0","15"],1,
     "완주한 사람이 있으면 자전거 종목 한 곳만 보너스를 15점으로 해 줘. 도보 쪽이나 아무도 완주하지 않았을 때는 0점이야."),
    ("항구","연필","오솔길","설명글",["실습반대기자문구","이론반대기자문구"],["","추가 모집"],1,
     "수강 대기자가 있으면 이론 수업 한 곳만 ‘추가 모집’이라고 띄워 줘. 실습 수업과 대기자가 없을 때는 계속 빈칸이야."),
    ("감나무","소라","갈대","추가액",["새벽배송할증금","오전배송할증금"],["900","0"],2,
     "보낼 물건이 있을 때 새벽 배달 한 곳만 추가 요금을 900원으로 올려 줘. 오전 배달은 계속 무료고 물건이 없을 때도 0원이야."),
    ("채송화","언덕","화음","알림글",["숲길남은표안내","해변남은표안내"],["","산책 가능"],2,
     "표가 남았을 때 해변 코스 한 곳만 ‘산책 가능’이라고 표시해 줘. 숲길 코스 또는 매진일 때는 글자를 넣지 마."),
    ("물총새","풍선","두부","수량값",["촬영팀여분배터리","음향팀여분배터리"],["4","0"],1,
     "참여 인원이 있을 때 촬영 팀 한 곳만 예비 배터리를 4개로 맞춰 줘. 음향 팀과 인원 없는 경우는 계속 0개로 두면 돼."),
    ("단추","풍경","바구니","표지글",["야간반개강공지","오후반개강공지"],["저녁 개강","낮 개강"],1,
     "등록자가 있으면 두 곳 모두 개강 안내를 넣어 줘. 야간은 ‘저녁 개강’, 오후는 ‘낮 개강’이야. 등록자가 없을 때와 공통 문구는 그대로 둬."),
    ("보름","호두","풍차","간격값",["일반열차정차분","급행열차정차분"],["5","2"],2,
     "승객이 있는 경우 두 곳 모두 정차 시간을 지정해 줘. 일반 열차는 5분, 급행은 2분이야. 공통 설정과 승객이 없을 때의 값은 건드리지 마."),
    ("개울","목도리","구슬","장식",["벽화전시강조문구","조각전시강조문구"],["추천작",""],2,
     "개울::장식의 두 번째 빈 문자열 한 곳만 ‘추천작’으로 바꿔 줘. 첫 번째 칸은 비워 둬."),
    ("호박","피아노","유리창","추가량",["학교텃밭추가급수량","공원텃밭추가급수량"],["0","12"],2,
     "피아노::추가량에서 첫 번째 0 한 곳만 12로 바꿔 줘. 뒤의 0은 놔둬."),
    ("손수건","누각","벼루","별칭",["서쪽선착장임시표지","동쪽선착장임시표지"],["",""],1,
     "배가 들어와 있을 때 두 선착장 중 한 곳만 ‘승선 중’이라고 표시하려고 해. 배가 없으면 빈칸으로 유지해 줘."),
    ("달개비","코스모스","귤껍질","가산분",["탁구대예약연장분","당구대예약연장분"],["0","0"],2,
     "예약이 있을 때 시설 한 곳만 이용 시간을 20분 더 주고 싶어. 나머지 시설은 연장하지 마."),
    ("민트","기러기","안개","머릿글",["오전공방추가안내","저녁공방추가안내"],["",""],2,
     "신청자가 있는 시간대 중 한 곳만 ‘앞치마 지참’ 문구를 띄우고 싶은데, 다른 쪽은 빈칸으로 남겨 줘."),
    ("하모니카","초원","기차역","개수값",["북관전시추가의자","남관전시추가의자"],["0","0"],1,
     "관람객이 오면 건물 한 곳만 의자 6개를 더 놓게 해 줘. 두 건물에 다 추가하진 말고.")]
    rng=Random(831452)
    for i,(a,b,shared,leaf,names,wanted,width,q) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if not i%2 else "integer"
        old="" if kind=="text" else "0"
        lit='""' if kind=="text" else "0"
        def join(x,y):return f"글자.합치기([{x},{y}])" if kind=="text" else f"{x}+{y}"
        defs=[]
        def add(label,value):
            defs.append((label,["output "+kind,"return "+value]))
        add(f"function 공통항 module:{shared} visibility:public",lit)
        common=f"{shared}::공통항()"
        for j in range(1+i//5):
            ref="공동처리"+str(j)
            add("함수 "+ref,common)
            common=ref+"()"
        for k,module in enumerate((a,b)):
            add(f"함수 {leaf} 모듈:{module} 범위:공개",lit if width==1 else join(lit,lit))
            private=f"{module}::{leaf}()"
            for j in range(1 if k==0 else 1+i%5):
                ref=("묶음갑" if not k else "묶음을")+str(j)
                add("function "+ref,private)
                private=ref+"()"
            pair="계산항"+str(k)
            add("함수 "+pair,join(common,private) if rng.randrange(2) else join(private,common))
            defs.append(("함수 "+names[k],["입력 개수 종류:정수","출력 "+kind,"조건 값:개수>0",
                ("3-1","참일때"),("3-1-1","반환 "+pair+"()"),("3-2","거짓일때"),("3-2-1","반환 "+lit)]))
        rng.shuffle(defs)
        defs.append(("function main",["output list<"+kind+">","return ["+",".join(n+"(1)" for n in names)+"]"]))
        code=[]
        for j,(label,body) in enumerate(defs,1):
            chunk=[f"{j} {label}"]
            for at,item in enumerate(body,1):
                key,line=item if type(item)==tuple else (str(at),item)
                chunk.append(f"{j}-{key} {line}")
            code.append("\n".join(chunk))
        allow=[[] if x==old else [2] if i==8 else [1] if i==9 else list(range(1,width+1)) for x in wanted]
        yield "\n\n".join(code)+"\n",dict(modules=[a,b],shared=shared,entries=names,kind=kind,old=old,width=width,
            leaf=leaf),dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
            steps=[dict(request=q)],wanted=wanted,allow=allow)
