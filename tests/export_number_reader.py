from test_number_reader import ROOT,OUT,get,save,digest,json,wire
TEMPLATE=ROOT/"tests/number_reader.html"
PAGE=OUT/"OMNIS_정확한합계.html"

def collect():
    a=get("amounts");p=get("performance")
    for c in a["choices"]:
        cmd="./표계산.ps1 -파일 ./주문금액.csv -숫자열 단가"
        if c["qty"]:cmd+=" -곱할열 "+c["qty"]
        if c["key"]:cmd+=" -묶을열 "+c["key"]
        if c["status"]:cmd+=" -조건열 상태 -조건값 "+c["status"]
        c["command"]=cmd
    return dict(choices=a["choices"],source=a["source"],summary=p["summary"],last=p["last"]["reply"])

def render(d):
    template=TEMPLATE.read_text(encoding="utf8")
    assert template.count("__DATA__")==1
    return template.replace("__DATA__",wire(d).replace("<",r"\u003c")).encode()

if __name__=="__main__":PAGE.write_bytes(render(collect()))
