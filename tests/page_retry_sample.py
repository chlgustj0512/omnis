"""Retain the offline viewer and its checks. Compare independent 110 and 109 tabs."""
import json
import sys
from unittest.mock import patch

import page_reconsider as view
import trial_retry_sample as trial
from trial_retry_sample import OUT, read, driver, labels

PAGE=OUT/"OMNIS_편집완료.html"


def render():
    payload=[view.study(t) for t in (trial,labels)]
    pair=read(OUT/"paired.json")
    counts=pair["summary"]["paired"]
    retries=pair["matchingRetries"]
    note=(f'이번 12건에서 둘 다 완료 {len(counts["both"])}건, 이름만 보여 준 방식만 완료 '
          f'{len(counts["baselineOnly"])}건, 예시를 추가한 방식만 완료 {len(counts["candidateOnly"])}건, '
          f'둘 다 실패 {len(counts["neither"])}건입니다. 같은 첫 선택 뒤 양쪽 모두 재선택한 과제는 '
          f'{len(retries)}건입니다. 두 방식 모두 짧은 이름을 읽습니다.')
    s=view.TEMPLATE.read_text("utf8")
    def swap(a,b):
        nonlocal s
        assert s.count(a)==1,a
        s=s.replace(a,b)
    swap("109 · 사용처 이름 인식","110 · 다시 고를 때 예시 하나")
    swap("108 · 해석이 다를 때 재확인","109 · 사용처 이름 인식")
    swap("names=n===0?", "names=n===1?")
    swap("n===0?'새 요청 8건", "n===1?'새 요청 8건")
    swap("두 방식 모두 편집기가 사용처를 다시 물었습니다. 계산 기준을 재확인할 기회가 없어 추가 설명의 효과는 확인할 수 없습니다.",note)
    swap("모델 예열과 사후 재현은 별도입니다.","조회는 실행기 호출에 포함됩니다. 모델 예열과 사후 재현은 별도입니다.")
    swap("html(JSON.stringify(ex))",
         """html(Object.entries(ex['수량']).map(([k,v])=>k+' '+v).join(', '))+'<br>단가를 1 올리면<br>'+html(Object.entries(ex['단가를 1 올릴 때 증가량']).map(([k,v])=>k+' → +'+v).join(' / '))""")
    swap("__PAYLOAD__",json.dumps(payload,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c"))
    return s.encode()


def check():
    with patch.multiple(view,PAGE=PAGE,second=trial,first=labels,render=render):
        result=view.check()
    assert result["tasks"]==sum(len(read(t.SUITE)["cases"]) for t in (trial,labels))
    return result


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if not PAGE.exists():
        PAGE.write_bytes(render())
    assert PAGE.read_bytes()==render()
    if "--test" in sys.argv:
        report=check()
        driver.sealed(OUT/"screen.json",report)
        print(report)
