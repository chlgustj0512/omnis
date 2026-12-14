"""Reuse the paired offline report and its mobile interaction tests."""
from unittest.mock import patch
import sys
import trial_temporal as t
import page_clauses as page

VIEW=t.OUT/"OMNIS_시점과조건.html"
INTRO=page.INTRO.split("<header>")[0]+"""<header><div>
<small>OMNIS　 /　 AI 편집 121　 /　 로컬 실험</small>
<h1>‘할 때’가 들어가도<br>바꿀 곳을 정확히 찾았을까?</h1>
<p>‘출발할 때’는 시점을, ‘금액을 변경할 때’는 조건을 가리킬 수 있습니다. 실습판의 시점 구분 규칙만 바꾸고 같은 모델로 비교했습니다. 시간 표현을 집중적으로 시험한 결과입니다.</p></div></header>
<main><nav><a href="#open">직접 찾기</a><a href="#located">위치 지정</a><a href="#ask">되묻기</a></nav>"""


def render():
    with patch.multiple(page,t=t,INTRO=INTRO,LABELS=["기존","시점 구분"]):
        raw=page.render().decode()
    assert raw.count("<th>앞뒤 해석</th>")==5
    return raw.replace("<th>앞뒤 해석</th>","<th>시점 구분</th>").encode()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--screen" in sys.argv:
        import screen_clauses as screen
        from types import SimpleNamespace
        config=SimpleNamespace(**vars(t))
        config.ROOT=t.ROOT/"build/temporal-report"
        (config.ROOT/"build/clauses").mkdir(exist_ok=True,parents=True)
        with patch.multiple(screen,t=config,VIEW=VIEW):
            screen.check()
    else:
        data=render()
        if not VIEW.exists():
            VIEW.write_bytes(data)
        assert data==VIEW.read_bytes()
        print(t.digest(VIEW))
