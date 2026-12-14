"""Re-use paired cards and allow a direct jump to the conditional request."""
from types import SimpleNamespace
from unittest.mock import patch
import sys
import trial_repeat as t
import page_recall as old

VIEW=t.OUT/"OMNIS_변경조건.html"
INTRO=old.INTRO.split("<header>")[0].replace('width:40%','width:34%')+"""<header><div>
<small>OMNIS　 /　 AI 편집 123　 /　 새 과제 재검증</small>
<h1>수정할 곳을 찾았다면<br>지금 바꿔도 될까?</h1>
<p>원문을 읽은 뒤 후보와 현재 값을 다시 보여 줬을 때 정확히 끝낸 수정이 늘었는지 확인했습니다. 20번은 조건이 미정인데도 두 방식이 두 번씩 잘못 저장했습니다. 모두 시험용 사본입니다.</p>
</div></header><main><nav><a href="#open">직접 찾기</a><a href="#located">위치 지정</a><a href="#ask">되묻기</a><a href="#hold">20번 오류</a></nav>"""


def render():
    with patch.multiple(old,INTRO=INTRO,t=t):
        raw=old.render().decode()
    pos="<details><summary><b>20</b>"
    assert raw.count(pos)==1
    raw=raw.replace(pos,'<details id="hold"><summary><b>20</b>')
    raw=raw.replace('<footer>',"""<aside>실험 뒤 개발판에서는 ‘개정할 때’와 ‘미정’ 같은 표현을 먼저 검사하고 적용 시점을 묻도록 바꿨습니다. 위 표는 보완하기 전의 실제 결과입니다. 개발 시험에서 차단한 경우를 모델의 성공 수에 더하지 않았습니다.</aside><footer>""")
    return raw.encode()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--screen" in sys.argv:
        import screen_clauses as screen
        config=SimpleNamespace(**vars(t))
        config.ROOT=t.ROOT/"build/repeat-report"
        (config.ROOT/"build/clauses").mkdir(exist_ok=True,parents=True)
        with patch.multiple(screen,t=config,VIEW=VIEW):
            screen.check()
    else:
        data=render()
        if not VIEW.exists():
            VIEW.write_bytes(data)
        assert data==VIEW.read_bytes()
        print(t.digest(VIEW))
