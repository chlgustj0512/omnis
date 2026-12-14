"""Generate a fully offline paired inspector. No model output becomes HTML."""
import opt_release as rel
rel.setup()
from test_build_routes import read,tools,Path,json,digest
PATH=rel.OUT/"OMNIS_AI조건비교.html"

def render():
    data=read("local")
    assert data["toolSha256"]==tools()
    entries={}
    for t in data["trials"]:
        i=t["question"];n,title=data["questions"][i]
        key=(i,t["model"],t["seed"])
        record=entries.setdefault(key,dict(question=i+1,title=title,model=t["model"],seed=t["seed"],
            size=n,gold=data["intent"][i],expected=t["expected"]))
        assert t["arm"] not in record
        record[t["arm"]]=dict(card=t["details"][-1]["review"],outcome=t["outcome"],match=t["intentMatched"],
            chosen=t["chosen"],tokens=t["tokens"],expanded=t["expanded"],model=t["reply"],
            rule=t["trace"][1]["request"]["messages"][0]["content"],receipt=t["trace"][2])
    assert len(entries)==48 and all(k in v for v in entries.values() for k in ("standard","brief"))
    rows=[entries[k] for k in sorted(entries,key=lambda k:(k[0],not k[1].startswith("qwen"),k[2]))]
    out=dict(rows=rows,summary=data["summary"])
    page=Path(__file__).with_name("slot_local.html").read_text(encoding="utf8")
    return page.replace("/*DATA*/",json.dumps(out,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c"))
if __name__=="__main__":
    PATH.write_bytes(render().encode())
    print(PATH.name,digest(PATH))
