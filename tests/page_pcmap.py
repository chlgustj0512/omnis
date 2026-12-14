"""Offline report from the actual profile. No source is read outside the supplied examples."""
from collections import defaultdict
from html import escape
from pathlib import Path
import sys
from check_pcmap import read,BASE,SAMPLE,digest

VIEW=BASE/"OMNIS_명령분포.html"
HEAD="""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>옴니스 · 원문으로 본 명령 분포</title>
<style>
*{box-sizing:border-box}body{background:#f2f5f6;color:#142e40;margin:0;font:16px/1.6 "Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header{background:#113044;color:white}main,header div{max-width:970px;margin:auto;padding:25px}
h1{font-size:clamp(23px,4vw,34px);margin:8px 0;line-height:1.4}h2{font-size:20px;margin:24px 0 6px}
header small{color:#87e7d0;letter-spacing:1px}p{margin:4px 0 13px}header p{color:#dcecf6;margin-bottom:0}
main>input{position:absolute;opacity:0}label{display:inline-block;cursor:pointer;border:1px solid #c2ccd3;
border-radius:20px;padding:7px 15px;margin:4px 6px 4px 0;font-weight:bold;background:white}
input:checked+label{background:#00655e;color:#fff;border-color:#00655e}input:focus-visible+label{outline:3px solid #ebab48}
section{display:none}#m0:checked~#s0,#m1:checked~#s1,#m2:checked~#s2,#m3:checked~#s3{display:block}
.cards{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin:17px 0}
.cards div,details{border:1px solid #dbe4e9;border-radius:12px;padding:12px 16px;background:white}
.cards strong{display:block;color:#005f58;font-size:24px;font-variant-numeric:tabular-nums}
.bar{display:flex;overflow:hidden;height:16px;border-radius:4px;margin-bottom:8px}
.keys{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:14px}
.keys b{padding-left:8px;border-left:7px solid}
summary{cursor:pointer;position:relative;padding-bottom:7px}
details{margin:8px 0}summary strong{color:#005f58;float:right}summary em{display:block;clear:both;font-style:normal;color:#3b5569;font-size:14px}
summary span{position:absolute;left:0;bottom:0;height:4px;background:#148276;border-radius:3px}
details p{font-size:14px;color:#426078;margin:8px 0 0}code{white-space:pre-wrap;font:14px/1.6 Consolas,"Malgun Gothic",monospace}
footer{font-size:14px;color:#476277;padding-top:16px}
@media(max-width:620px){main,header div{padding:15px}body{font-size:14px}.cards{gap:5px}
.cards div,details{padding:10px}.cards strong{font-size:19px}label{padding:5px 10px}h2{font-size:18px}}
</style><header><div><small>OMNIS　/　10-2-2-11　/　OM-RV1</small>
<h1>연속득점에서 어느 문장이<br>명령을 많이 실행했을까?</h1>
<p>같은 게임 점수 계산을 네 방식으로 실행했습니다. 실행한 명령 수와 파일에 들어간 기계어 크기를 따로 볼 수 있습니다.</p></div></header><main>"""
NAMES=["기본","정확 연산 전체","필요한 연산만","정수 최적화"]
KINDS={"statement":("원문","#108579"),"frame":("함수 준비","#4774be"),
       "startup":("시작 준비","#cb8125"),"arithmetic":("공통 연산","#774e9d")}


def render():
    source=SAMPLE.read_text("utf8").splitlines()
    examples=read(BASE/"profiles.json")["examples"][:4]
    parts=[HEAD]
    for j,label in enumerate(NAMES):
        parts.append(f'<input name="mode" type="radio" id="m{j}" {"checked" if not j else ""}><label for="m{j}">{label}</label>')
    for j,item in enumerate(examples):
        assert item["source"]==digest(SAMPLE)
        d=item["report"]
        total=d["instructions"]
        rows=defaultdict(list)
        sums=defaultdict(int)
        for r in d["ranges"]:
            sums[r["kind"]]+=r["instructions"]
            loc=r.get("origin",{})
            if loc:
                assert source[loc["line"]-1].split()[0]==loc["path"]
                rows[loc["line"]].append(r)
        assert sum(sums.values())==total
        bar="".join(f'<span style="width:{sums[k]*100/total}%;background:{color}"></span>' for k,(_,color) in KINDS.items())
        legend="".join(f'<b style="border-color:{color}">{name} {sums[k]:,}개</b>' for k,(name,color) in KINDS.items())
        parts.append(f"""<section id="s{j}"><div class="cards">
        <div>실행 명령<strong>{total:,}개</strong></div><div>기계어 크기<strong>{d["bytes"]:,} B</strong></div><div>점수<strong>{escape(d["value"])}</strong></div></div>
        <div class="bar">{bar}</div><div class="keys">{legend}</div>
        <h2>원문에 연결된 명령</h2><p>많이 실행된 순서입니다. 각 줄을 누르면 주소와 명령 수가 나옵니다. 막대 길이는 원문 중 가장 많이 실행한 문장을 기준으로 합니다.</p>""")
        totals={line:sum(r["instructions"] for r in rr) for line,rr in rows.items()}
        for line in sorted(rows,key=lambda x:(-totals[x],x)):
            rr=rows[line]
            ranges="<br>".join(f'주소 {x["start"]:,} 이상 {x["end"]:,} 미만　·　{x["instructions"]:,}개' for x in rr)
            parts.append(f"""<details><summary><strong>{totals[line]:,}개</strong>{escape(rr[0]["function"])} · {line}행
            <em><code>{escape(source[line-1])}</code></em><span style="width:{totals[line]*100/max(totals.values())}%"></span></summary>
            <p>{ranges}</p></details>""")
        parts.append("</section>")
    parts.append("""<footer>🔴T3 [AI 생성] 로컬 시험 보드의 측정 예제입니다. 명령 수는 실행 시간과 다릅니다. B는 바이트이며 머리 부분은 기계어 크기에서 제외했습니다. 원문에 연결되지 않는 공통 연산은 별도로 집계했습니다.</footer></main></html>""")
    return "\n".join(parts).encode()


if __name__=="__main__":
    data=render()
    if not VIEW.exists():
        VIEW.write_bytes(data)
    assert VIEW.read_bytes()==data
    print(digest(VIEW))
