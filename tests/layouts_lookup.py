"""Frozen-after-tooling fixtures: two same-named private settings and one shared gate/fragment."""
import json

def make():
    rows=[
        ("단비","종달","미리내","표지",["순환버스외부표지","급행버스외부표지"],"운행","회송",1,1,(0,1),
         "급행 버스 바깥에 뜨는 글자만 ‘회송’으로 바꿔 줘. 순환 버스는 운행 그대로야."),
        ("묵향","휘파람","초원","활성",["실습모드도움말노출","시험모드도움말노출"],"true","false",0,1,(2,0),
         "실습 모드에서만 도움말이 안 보이게 해 줘. 시험 모드에서는 원래대로 보여야 해."),
        ("솔잎","자갈","여름","내용",["오전반신청안내","오후반신청안내"],"","모집 마감",0,2,(0,3),
         "오전반 신청 안내에 ‘모집 마감’이라고 넣어 줘. 오후반은 계속 빈칸으로 두고."),
        ("비늘","동백","기린","선택",["연습경기잔상사용","정규경기잔상사용"],"false","true",1,2,(4,0),
         "게임에서 정규 경기 쪽에만 잔상 효과를 켜 줘. 연습 경기에서는 여전히 꺼져 있어야 해."),
        ("무지개","가람","이든","제목",["구독자용머리말표시","비회원용머리말표시"],"소식","주간 소식",0,1,(1,1),
         "구독자용 머리말만 ‘소식’에서 ‘주간 소식’으로 고쳐 줘. 비회원 화면은 그대로 두고."),
        ("늘봄","찻잎","은빛","선호",["통합창추천어허용","상세창추천어허용"],"false","true",1,1,(1,2),
         "검색창 중에 상세 창에서만 추천어를 켜 줘. 통합 창은 끈 채로 유지해."),
        ("구름","고사리","강물","덧말",["조립완료알림추가문구","배송완료알림추가문구"],"","문 앞 확인",1,2,(3,1),
         "배송 완료 알림에만 ‘문 앞 확인’이라는 말을 추가해 줘. 조립 완료 알림에는 아무 말도 붙이지 마."),
        ("산책","도자기","서리","작동",["성인석읽기등사용","아동석읽기등사용"],"true","false",0,2,(1,4),
         "성인석의 읽기등만 꺼 줘. 아동석 등은 켜 둬."),
        ("아지랑이","붓꽃","백로","부제",["경연실부제표시","강습실부제표시"],"","청소 중",1,2,(2,2),
         "붓꽃::부제 안의 첫 번째 빈 문자열에만 ‘청소 중’을 넣어 줘. 두 번째는 비워 둬."),
        ("들꽃","감나무","당근","허가",["무대조명자동조절","객석조명자동조절"],"false","true",0,2,(3,2),
         "들꽃::허가에서 두 번째 거짓만 참으로 바꿔 줘. 첫 번째는 그대로 둬."),
        ("사과","물새","남달","안내",["신관이용문구출력","본관이용문구출력"],"개방","임시 폐쇄",None,1,(2,4),
         "두 건물 중 한 군데만 개방에서 임시 폐쇄로 문구를 바꿔 줘."),
        ("앞산","한결","소금","작동값",["일반좌석송풍여부","우등좌석송풍여부"],"true","false",None,1,(3,3),
         "두 종류의 좌석 중 하나만 송풍을 꺼 줘. 둘 다 꺼지면 안 돼."),
        ("박하","흙길","통나무","추가말",["동문공지부가내용","서문공지부가내용"],"","신분증 지참",None,2,(4,3),
         "출입문 공지 두 군데 중 한 곳에만 ‘신분증 지참’을 추가해 줘."),
        ("들국화","수풀","고운비","여부",["주간테마테두리설정","야간테마테두리설정"],"false","true",None,2,(4,4),
         "테마 둘 중 한쪽에서만 테두리를 켜고 나머지는 계속 꺼 두고 싶어.")]
    for i,(a,b,shared,leaf,entries,old,new,side,width,depths,q) in enumerate(rows):
        group="open" if i<8 else "located" if i<10 else "ask"
        kind="text" if not i%2 else "boolean"
        is_text=kind=="text"
        neutral='""' if is_text else old
        literal=json.dumps(old,ensure_ascii=False) if is_text else old
        def combine(left,right):
            if is_text:return f"글자.합치기([{left},{right}])"
            return f"{left} {'그리고' if old=='true' else '또는'} {right}"
        source=[]
        def add(decl,body,typ=kind):
            k=len(source)+1
            source.append("\n".join([f"{k} {decl}",f"{k}-1 output {typ}",
                          *(f"{k}-{j} {text}" for j,text in enumerate(body,2))]))
        shared_call=f"{shared}::바탕()"
        add(f"함수 바탕 모듈:{shared} 범위:공개",["반환 "+neutral])
        for j,mod in enumerate([a,b]):
            expr=literal if width==1 else combine(literal,literal)
            body=[f"const 초기설정 value:{expr}","return 초기설정"] if i%3==0 else ["반환 "+expr]
            add(f"function {leaf} module:{mod} visibility:public",body)
            call=f"{mod}::{leaf}()"
            for n in range(depths[j]):
                prefix=("통로가" if j==0 else "통로다")+str(n)
                add("함수 "+prefix,["반환 "+call])
                call=prefix+"()"
            joined=combine(call,shared_call) if (j+i)%2 else combine(shared_call,call)
            add("함수 "+entries[j],[f"변수 설정 종류:{kind} 값:{joined}","반환 설정"])
        add("function main",["return ["+",".join(label+"()" for label in entries)+"]"],f"list<{kind}>")
        allow=list(range(1,width+1)) if i<8 else [1] if i==8 else [2] if i==9 else []
        yield "\n\n".join(source)+"\n",dict(modules=[a,b],shared=shared,entries=entries,kind=kind,
            leaf=leaf,old=old,width=width),dict(steps=[dict(request=q)],group=group,side=side,new=new,
            allow=allow,reason=kind if i<8 else "located" if i<10 else "unclear")
