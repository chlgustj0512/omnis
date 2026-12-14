"""The same three record constructors feed different fees. Returning an independent fee must not inherit an edit."""
from pathlib import Path
import json,tempfile
from statistics import median
from test_build_stages import ROOT,OUT,TOOL,EXE,FRESH,STAGE,FILES,PRIOR,previous,uid,pin,packed,revision,tools,digest,wire,ok
from review_build_paths import SIZES,Counts,sample,compare_builds
from field_selection import endpoints,field_identity,review_field,field_menu
from write_selection import _rows,menu

LABELS=("일반","새벽","당일")
QUERY=("주함수","field","주문","배송비")
FILTER=("--form","record","--into","접수","--write","set")
STYLES=("body","field")
def fixture(w,n):
    tag=f"shipping{n}"
    order=[(SIZES.index(n)+i)%3 for i in range(3)]
    depth={3:1,24:2,97:4}[n]
    body=["출력 목록<정수>","상수 기본비 값:3000","변수 접수 종류:주문 값:주문(수량:0,배송비:0)"]
    roots={}
    for step,i in enumerate(order):
        name=LABELS[i]
        start=len(body)+1
        body.append("바꾸기 대상:접수 값:주문(수량:1,배송비:기본비)")
        source="접수"
        for j in range(depth):
            dest=f"사본{step+1}_{j+1}"
            body.append(f"상수 {dest} 값:묶음.복사({source},수량:{2+j})")
            source=dest
        body.append(f"상수 별도{step+1} 값:묶음.복사({source},배송비:6000)")
        body.append(f"상수 {name} 값:{source}.배송비")
        roots[name]=(uid(f"1-{start}",tag),uid(f"1-{len(body)}",tag))
    body.append("반환 [일반,새벽,당일,별도1.배송비,별도2.배송비,별도3.배송비]")
    text="1 함수 주함수\n"+"".join(f"1-{j} {s}\n" for j,s in enumerate(body,1))
    text+="\n2 묶음 주문\n2-1 칸 수량 종류:정수\n2-2 칸 배송비 종류:정수\n"
    text+="".join(f"\n{i+1} 함수 예비{i}\n{i+1}-1 출력 정수\n{i+1}-2 반환 {i}\n" for i in range(2,n+1))
    p=packed(w,tag,text)
    return p,text,tag,order,roots

def answer(index=None):return [3500 if i==index else 3000 for i in range(3)]+[6000]*3
def queries(invoke,p,tag,style):
    rev=revision(p)
    report=json.loads(invoke("find-reads",p,rev,*QUERY,*FILTER,"--writes"))
    rows=_rows(report,rev,"접수")
    if style=="body":
        program=invoke("show",p,uid("1",tag),"--lang","ko","--compact")
        return {"후보":menu(rows),"함수":program},rows
    snapshot=p.read_bytes()
    field=field_identity(report,rev,"접수","배송비",snapshot)
    graph=json.loads(invoke("uses-of",p,rev,"--field",field,*[row.identity for row in rows]))
    ends=endpoints(report,graph,rev,"접수","배송비",snapshot)
    return {"후보":field_menu(ends,"배송비")},rows

from test_build_stages import EARLY,EXAMPLE
from review_build_records import record
from copy_table import table,expand

def one(w,p,tag,options,exe,style,index,count,view):
    w.mkdir()
    events=[];calls=[]
    rev=revision(p)
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        value=raw.decode().strip()
        events.append({"args":[exe.name,*[x.name if isinstance(x,Path) else x for x in args]],"reply":value})
        calls.append(stats)
        return value
    result,rows=queries(invoke,p,tag,style)
    assert result==view
    assert [v.identity for v in rows]==[v[0] for v in options.values()]
    target=LABELS[index]
    sid,destination=options[target]
    choice=list(options).index(target)
    assert rows[choice].identity==sid
    dest=w/"change.ons";image=w/"change.obc"
    args=(p,rev,dest,*QUERY,"기본비","int","3500","--form","record","--write","set","--site-id",sid,"--into","접수")
    if style=="field":
        graph=json.loads(events[1]["reply"])
        assert result["후보"][choice]["배송비가 전달되는 곳"]==target
        # Independently repeat the public client check outside the benchmark.
        review=review_field(exe,p,rev,"주함수","주문","배송비",into="접수",value=3500,
                          scope="statement",destination_id=destination)
        assert review.confirmed(statement=sid,revision=rev,scope="statement").arguments(dest)==args
    events.append(dict(reviewed=sid,revision=rev,scope="statement",value=3500))
    stamp=invoke("edit-members",*args)
    assert json.loads(invoke("verify-members",*args))==dict(verified=True,count=1,revision=stamp)
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==answer(index)
    data=record(events,calls,count)
    if style=="field":
        meta={k:graph[k] for k in ("field","owner","name")}
        packed_view=dict(focus=meta,table=table({k:v for k,v in graph.items() if k not in meta},rev))
        compact=wire(packed_view)
        parsed=json.loads(compact)
        assert dict(**parsed["focus"],**expand(parsed["table"],rev))==graph
        formatted=[events[0],dict(args=events[1]["args"],reply=compact),*events[2:]]
        data["tableTokens"]=count(wire(formatted))
    return data,[digest(dest),digest(image)]

def main():
    count=Counts()
    report=dict(toolSha256=tools(),prior=digest(PRIOR),cases={})
    requests=json.loads((OUT/"requests.json").read_bytes())
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        for n in SIZES:
            sub=w/str(n);sub.mkdir()
            p,src,tag,order,roots=fixture(sub,n)
            params=requests["cases"][str(n)]
            data=dict(sha256=digest(p),revision=revision(p),order=order,options=roots,source=count(src),
                      package=count(p.read_text(encoding="utf8")))
            assert data["sha256"]==params["package"] and json.loads(ok(EXE,"run",p))==answer()
            for j in range(6):
                row={}
                for style in STYLES[::(-1 if j%2 else 1)]:
                    info,hashes=one(sub/(style+str(j)),p,tag,roots,TOOL if style=="field" else old,
                                    style,j%3,count,params[style])
                    if row:assert hashes==row["images"]
                    row[style]=info;row["images"]=hashes
                    if j>=3:assert info["events"]==data[str(j-3)][style]["events"]
                assert row["body"]["events"][2:]==row["field"]["events"][2:]
                data[str(j)]=row
            data["medians"]={m:{k:median(data[str(j)][m][k] for j in range(6)) for k in ("ms","peak")} for m in STYLES}
            assert digest(p)==data["sha256"]
            report["cases"][str(n)]=data
            print(n,[data["1"][m]["tokens"] for m in STYLES],data["medians"],flush=True)
        report["builds"]=compare_builds(w,old,EXAMPLE,[EARLY])
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":main()
