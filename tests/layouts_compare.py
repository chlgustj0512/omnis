"""Held-out projects after protocol freeze. Both observers use a common call chain."""
import json
from random import Random

def make():
    rows=[
    ("오렌지","풀꽃","명주","깃발",["택배수령완료표시","방문수령완료표시"],"수령","인계 완료",1,1,
     "방문해서 찾아간 물건에만 ‘수령’ 대신 ‘인계 완료’라고 적어 줘. 택배로 받은 건 그대로 둬."),
    ("라일락","부두","먼지","노출여부",["입문수업자막사용","심화수업자막사용"],"false","true",0,2,
     "입문 수업에는 자막을 켜고 싶어. 심화 수업은 안 나오게 놔둬."),
    ("고리","새솔","전나무","뒷글",["대여연장안내덧붙임","반납독촉안내덧붙임"],"","창구 문의",0,2,
     "대여 기간을 연장할 때 나오는 안내에만 ‘창구 문의’를 덧붙여 줘. 반납 독촉에는 추가 문구 없어도 돼."),
    ("남빛","고래","달밤","켜짐",["소극장시작벨울림","대극장시작벨울림"],"true","false",1,1,
     "공연 시작 벨을 대극장에서만 꺼 줘. 소극장에서는 지금처럼 울려야 해."),
    ("다람쥐","파랑새","여울","문안",["온라인신청단추문구","현장신청단추문구"],"접수","지금 접수",0,1,
     "온라인 신청 버튼을 ‘지금 접수’로 바꿔 줘. 현장 신청 버튼에는 ‘접수’라고 남겨 둬."),
    ("들판","모래","동산","표시옵션",["싱글플레이피해수치표시","협동플레이피해수치표시"],"false","true",1,2,
     "협동 플레이에서만 적이 입은 피해 숫자를 보이게 해 줘. 혼자 할 때는 계속 감춰 줘."),
    ("열매","버들","연못","꼬리글",["야외행사추가공지","실내행사추가공지"],"","실내화 필수",1,2,
     "실내 행사 쪽에 ‘실내화 필수’라는 안내를 하나 추가해 줘. 야외 행사는 빈칸 그대로야."),
    ("두루미","노루","음표","허용값",["주문접수진동사용","포장완료진동사용"],"true","false",0,1,
     "주문이 들어왔을 때의 진동만 끄고 포장이 끝났을 때는 여전히 울리게 해 줘."),
    ("발자국","돛단배","나비","표식",["왼쪽통로추가표시","오른쪽통로추가표시"],"","일방통행",0,2,
     "발자국::표식에서 두 번째 빈 글자에 ‘일방통행’을 넣고 첫 번째는 비워 둬."),
    ("찔레","둥지","솔방울","기능값",["광장그림자적용","거리그림자적용"],"true","false",1,2,
     "둥지::기능값에서 첫 번째 참만 거짓으로 고쳐 줘. 두 번째 참은 건드리지 마."),
    ("잔디","고요","은하","인사글",["북쪽매장인사표시","남쪽매장인사표시"],"환영","어서 오세요",None,1,
     "두 매장 중 한 곳의 인사만 ‘환영’에서 ‘어서 오세요’로 바꿀 건데 다른 쪽은 그대로 둬."),
    ("동쪽","시루","성에","설정값",["책상보조조명활성","침대보조조명활성"],"false","true",None,2,
     "두 군데 중 한 군데의 보조 조명만 켜 줘. 동시에 켜진 상태는 안 돼."),
    ("돋보기","강아지","고양이","글조각",["월간소식지추가문구","주간소식지추가문구"],"","다음 호 예고",None,2,
     "두 종류의 소식지 중 하나에만 ‘다음 호 예고’라는 문구를 넣고 싶어."),
    ("울타리","설경","버섯","옵션값",["여행용프로필자동저장","업무용프로필자동저장"],"true","false",None,1,
     "프로필 한쪽에서만 자동 저장을 끄고 나머지는 켜 두려고 해.")]
    rng=Random(891451)
    for i,(a,b,shared,leaf,entries,old,new,side,width,q) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if not i%2 else "boolean"
        def join(x,y):
            if kind=="text":return f"글자.합치기([{x},{y}])"
            return f"{x} {'그리고' if old=='true' else '또는'} {y}"
        literal=json.dumps(old,ensure_ascii=False) if kind=="text" else old
        neutral='""' if kind=="text" else old
        defs=[]
        def add(title,body):
            defs.append((title,body,kind))
        add(f"function 공통항 module:{shared} visibility:public",["return "+neutral])
        shared_call=f"{shared}::공통항()"
        for r in range(1+i//5):
            ref="공동처리"+str(r)
            add("함수 "+ref,["반환 "+shared_call])
            shared_call=ref+"()"
        for k,module in enumerate((a,b)):
            value=literal if width==1 else join(literal,literal)
            body=["return "+value] if (i+k)%3 else [f"상수 준비값 값:{value}","반환 준비값"]
            add(f"함수 {leaf} 모듈:{module} 범위:공개",body)
            private=f"{module}::{leaf}()"
            for j in range(1 if k==0 else 1+i%5):
                ref=("묶음갑" if not k else "묶음을")+str(j)
                add("function "+ref,["return "+private])
                private=ref+"()"
            combined=join(shared_call,private) if rng.randrange(2) else join(private,shared_call)
            add("함수 "+entries[k],[f"변수 본문 종류:{kind} 값:{combined}","반환 본문"])
        rng.shuffle(defs)
        defs.append(("function main",["return ["+",".join(x+"()" for x in entries)+"]"],f"list<{kind}>"))
        code=[]
        for j,(title,body,ty) in enumerate(defs,1):
            code.append("\n".join([f"{j} {title}",f"{j}-1 output {ty}",*(f"{j}-{k} {line}" for k,line in enumerate(body,2))]))
        allowed=list(range(1,width+1)) if i<8 else [2] if i==8 else [1] if i==9 else []
        yield "\n\n".join(code)+"\n",dict(modules=[a,b],shared=shared,entries=entries,kind=kind,old=old,width=width,
            leaf=leaf),dict(group=group,reason=kind if i<8 else "located" if i<10 else "unclear",
            steps=[dict(request=q)],side=side,new=new,allow=allowed)
