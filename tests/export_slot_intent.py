"""Export synthetic read-only reviews with their independent answer key. No network or editing."""
from test_slot_intent import rel,QUESTIONS,INTENT,read,digest,json,tools
from test_build_routes import save
from pathlib import Path

PATH=rel.OUT/"OMNIS_AI위치검토.html"
def render():
    data=read("intent")
    assert data["toolSha256"]==tools()
    slots=read("slots")["cases"];items=[]
    for row in data["trials"]:
        i=row["question"];n,q=QUESTIONS[i]
        menu=slots[f"{n}-1"]["traces"]["menu"][1]["rows"]
        card,=[x["review"] for x in row["trace"] if "review" in x]
        items.append(dict(title=q,size=n,menu=menu,card=card,want=INTENT[i],key=i,
                      trial=row["seed"],model="Qwen 7B" if row["model"].startswith("qwen") else "Llama 8B",
                      outcome=row["outcome"],same=row["intentMatched"],expected=row["expected"],
                      chosen=row["chosen"],after=row["tokens"]["o200k_base"],before=row["original"]["o200k_base"]))
    assert len(items)==48 and data["edits"]==26 and sum(not i["same"] for i in items)==16
    assert data["perEdit"]["tokens"]["o200k_base"]==1310.62 and data["perEdit"]["original"]["o200k_base"]==1252.81
    content=Path(__file__).with_name("slot_intent.html").read_text(encoding="utf8")
    return content.replace("/*ROWS*/",json.dumps(items,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c"))
if __name__=="__main__":
    PATH.write_bytes(render().encode())
    print(PATH.name,digest(PATH))
