"""Red-team using two counterexamples where execution alone cannot select an edit."""
from tempfile import TemporaryDirectory
from pathlib import Path
import sys,json
from native_echo import RULE,OUT,read,seal,digest,pack,pin,checked,run,command
from visit_review import VisitReview
from native_echo import EXE

SOURCE=RULE.with_name("식당요금.omni")
P=OUT/"식당요금.ons"
X=OUT/"식당요금.examples"

def challenge(record=False):
    if record and not P.exists():
        pack(SOURCE,P)
        pin(P,X,[(fn,[str(i)]) for i in [0,1,8] for fn in ["안쪽좌석요금","테라스요금"]])
    report=checked(P,X)
    rows=[]
    for kind,position in [("안쪽좌석요금",1),("테라스요금",1),("테라스요금",2)]:
        with TemporaryDirectory(dir=OUT.parent.parent/"tmp") as name:
            h=VisitReview(EXE,*command(P,X),name,roles=True,visits=True,enforce=False,required=1)
            result=h.act(dict(tool="list"))
            names={n["id"]:n for n in read(P)["nodes"]}
            selected=[]
            for row,site in zip(result["값목록"],h.engine.known,strict=True):
                if row["함수"]!=kind or row["순번"]!=position:continue
                node=names[site["statement"]["id"]]
                if (kind=="안쪽좌석요금" and node["kind"]=="const") or (
                    kind=="테라스요금" and node["kind"]=="return" and node["attributes"]["value"][0]=="binary"):
                    selected.append(row["site"])
            site,=selected
            ids,hits,loads=next(r for r in result["문장별예시"]["행"] if site in r[0])
            view=h.act(dict(tool="edit",changes=[dict(site=site,old="0",new="500")]))
            assert view["개수일치"] and view["확정가능"]
            h.act(dict(tool="apply"))
            dest=Path(name)/"reviewed.ons"
            doc=checked(dest,X)
            values=[v["before"] for v in doc["results"] if v["entry"]==kind]
            other=[v["before"] for v in doc["results"] if v["entry"]!=kind]
            assert other==["0"]*3 and values[:2]==["0","500"]
            sourceRows=[v["before"] for v in report["results"] if v["entry"]==kind]
            assert sourceRows==["0"]*3
            required=[3,5] if kind=="안쪽좌석요금" else [4,6]
            rows.append(dict(entry=kind,at=position,sitesInStatement=len(ids),matches=loads==required,
                       loads=loads,required=required,outputs=values,valid=values==["0","500","500"]))
    assert rows[0]["valid"] and not rows[0]["matches"] and rows[0]["loads"]==[1,3,5]
    assert rows[1]["matches"] and rows[2]["matches"] and rows[1]["sitesInStatement"]==rows[2]["sitesInStatement"]==2
    assert not rows[1]["valid"] and rows[1]["outputs"][-1]=="4000" and rows[2]["valid"]
    return dict(source=digest(SOURCE),package=digest(P),examples=digest(X),modelCalls=0,checks=rows)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=challenge(record)
    path=OUT/"counterexamples.json"
    if record and not path.exists():seal(path,doc)
    assert read(path)==doc
    print("PASS",doc["checks"])
