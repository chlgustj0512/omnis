"""New synthetic requests written after freezing the retry comparison."""
import random

ROWS = [
    ("integer","느티","도토리","준비분",["북관대여바구니","남관대여바구니"],"대여팀수",[3,2],["0","7"],2,
     "남쪽 건물은 대여 팀이 둘 이상인 날에만 바구니 일곱 개를 꺼내 줘. 한 팀 이하면 0개고 북쪽은 지금대로야."),
    ("text","여울","안개","간판문구",["연못가공연안내","매화길공연안내"],"관객수",[4,1],["착석 부탁",""],2,
     "연못 옆 공연에는 관객 네 명부터 ‘착석 부탁’이라고 표시해 줘. 그보다 적으면 비워 두고 매화 길은 바꾸지 마."),
    ("boolean","세모","네모","점등설정",["입구표시등","출구표시등"],"대기열길이",[1,5],[False,True],1,
     "나가는 곳에 다섯 명 이상 줄을 서면 표시등을 켜 줘. 네 명까지는 계속 꺼져 있고 들어오는 곳은 그대로야."),
    ("integer","버터","크림","준비묶음",["오전간식상자","오후간식상자"],"참석자수",[2,3],["3","4"],1,
     "오전 간식은 두 사람부터 총 세 상자, 오후 간식은 세 사람부터 총 네 상자야. 각 시간대에 기준 인원이 안 되면 0상자로 둬."),
    ("integer","은빛","연두","지급값",["전시관엽서","공방엽서"],"방문팀수",[4,5],["8","0"],2,
     "은빛::지급값의 첫 번째 0만 8로 고쳐 줘. 전시관에 네 팀 이상 오면 총 여덟 장이고 그 미만과 공방은 유지해."),
    ("integer","나무","기와","대여분",["서쪽데크의자","동쪽데크의자"],"예약팀수",[2,2],["0","0"],1,
     "두 데크 중 한 곳만 예약이 두 팀 이상일 때 의자를 총 여섯 개 빌려주게 해줘. 어느 곳인지는 아직 못 정했어."),
]


def make():
    for i,(kind,left,right,leaf,entries,arg,minimum,wanted,width,request) in enumerate(ROWS):
        baseline = {"integer":"0","text":"","boolean":False}[kind]
        zero = {"integer":"0","text":'""',"boolean":"거짓"}[kind]
        double = {"integer":"0+0","text":'글자.합치기(["",""])'}[kind] if width==2 else zero
        blocks = []
        for j,module in enumerate([left,right]):
            blocks.append((f"함수 {leaf} 모듈:{module} 범위:공개",["출력 "+kind,"반환 "+double]))
            side = entries[j]
            value = module+"::"+leaf+"()"
            for depth in range((i+2*j)%3):
                name = side+["열기","살피기"][depth]
                blocks.append(("function "+name,["output "+kind,"상수 원본값 값:"+value,"return 원본값"]))
                value = name+"()"
            branch = [f"입력 {arg} 종류:정수","출력 "+kind,f"상수 대상 값:{arg}+0",
                      f"조건 값:대상>={minimum[j]}",("4-1","참일때"),("4-1-1","반환 "+value),
                      ("4-2","거짓일때"),("4-2-1","반환 "+zero)]
            blocks.append(("함수 "+side,branch))
        random.Random(2271+i).shuffle(blocks)
        blocks.append(("function main",[f"output list<{kind}>","return ["+",".join(e+"(1)" for e in entries)+"]"]))
        lines = []
        for n,(title,body) in enumerate(blocks,1):
            lines.append(f"{n} {title}")
            for k,item in enumerate(body,1):
                path,code = item if isinstance(item,tuple) else (str(k),item)
                lines.append(f"{n}-{path} {code}")
        group = "open" if i<4 else "located" if i==4 else "ask"
        allowed = [[] if x==baseline else [1] if i==4 else list(range(1,width+1)) for x in wanted]
        yield "\n".join(lines)+"\n",dict(kind=kind,entries=entries,modules=[left,right],leaf=leaf,
             width=width,minimum=minimum,old=baseline),dict(group=group,steps=[dict(request=request)],
             wanted=wanted,allow=allowed)
