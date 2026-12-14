"""Regenerate the immutable data constants only. Boundary decisions live in 문자.omni.
Unicode 16.0.0, see ../../../src/bootstrap/lex/UNICODE-LICENSE.txt.
"""
import gzip, hashlib, json, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
DATA=HERE.parents[2]/"tests/data/text16"
TABLE=HERE/"문자표.omni"
SHA={
    "GraphemeBreakTest":"ee2b9354d270ac061b29f09662cafea06341d77e704b8cc6bd72aaeeda363cb5",
    "GraphemeBreakProperty":"c29360bd6f7132811d701d29069541e827eb44bfc4c8fbde8c370d6982689dc1",
    "emoji-data":"f1365a5173eee18e1f98b240cdc492e84a25f1ce7e0c9d1094eb29c41a22696a",
    "DerivedCoreProperties":"39d35161f2954497f69e08bdb9e701493f476a3d30222de20028feda36c1dabd",
}
CLASSES=["Other","CR","LF","Control","L","V","T","LV","LVT","Prepend","Regional_Indicator",
         "Extended_Pictographic","Consonant","SpacingMark","ZWJ","Extend","IndicExtend","Linker"]

def raw(name):
    b=gzip.decompress((DATA/(name+".txt.gz")).read_bytes())
    if hashlib.sha256(b).hexdigest()!=SHA[name]:raise ValueError("Unexpected Unicode data: "+name)
    return b.decode("utf8")

def rows(name):
    for line in raw(name).splitlines():
        fields=[x.strip() for x in line.partition("#")[0].split(";")]
        if len(fields)<2:continue
        span=fields[0].split("..")
        yield range(int(span[0],16),int(span[-1],16)+1),fields[1:]

def properties():
    props=bytearray(0x110000)
    def place(span,value,base):
        for cp in span:
            if props[cp]!=base:raise ValueError((cp,base,props[cp]))
            props[cp]=value
    for span,(kind,) in rows("GraphemeBreakProperty"):
        place(span,CLASSES.index(kind),0)
    for span,(kind,) in rows("emoji-data"):
        if kind=="Extended_Pictographic":place(span,11,0)
    for span,f in rows("DerivedCoreProperties"):
        if f[0]!="InCB":continue
        if f[1]=="Consonant":place(span,12,0)
        elif f[1]=="Linker":place(span,17,15)
        elif f[1]=="Extend":
            for cp in span:
                if cp==0x200d:
                    if props[cp]!=14:raise ValueError(cp)
                else:place([cp],16,15)
        else:raise ValueError(f)
    return props

def make():
    # A UTF-8 lead selects one of three depths. Equal 64-way rows share storage.
    props=properties()
    tree={}
    for cp,prop in enumerate(props):
        if cp<128 or not prop:continue
        word=chr(cp).encode()
        node=tree
        for b in word[:-1]:node=node.setdefault(b,{})
        node[word[-1]]=prop
    buckets=[{}, {}, {}]
    def collect(node,level):
        index=buckets[level]
        row=tuple(collect(node.get(b,{}),level-1) if level else node.get(b,0) for b in range(128,192))
        return index.setdefault(row,len(index))
    lead=[collect(tree.get(b,{}),0 if b<224 else 1 if b<240 else 2) for b in range(194,245)]
    def pointer(i):
        if not 0<=i<43**2:raise ValueError(i)
        return chr(48+i//43)+chr(48+i%43)
    def compact(i):
        if not 0<=i<43:raise ValueError(i)
        return chr(48+i)
    tables=["".join(map(compact,lead))]
    for j,bucket in enumerate(buckets):
        tables.append("".join(pointer(v) if j==1 else compact(v) for row in bucket for v in row))
    def decode(s,i):return (ord(s[2*i])-48)*43+ord(s[2*i+1])-48
    for cp,expected in enumerate(props):
        if 0xd800<=cp<=0xdfff:continue
        bs=chr(cp).encode()
        if len(bs)==1:
            found=1 if cp==13 else 2 if cp==10 else 3 if cp<32 or cp==127 else 0
        else:
            pos=ord(tables[0][bs[0]-194])-48
            for j,b in enumerate(bs[1:-1],1):
                k=len(bs)-j
                pos=decode(tables[2],pos*64+b-128) if k==2 else ord(tables[k][pos*64+b-128])-48
            found=ord(tables[1][pos*64+bs[-1]-128])-48
        if found!=expected:raise ValueError(cp)
    code=[]
    for n,(name,data) in enumerate(zip(["첫표","끝표","중간표","앞표"],tables,strict=True),101):
        code.extend([f"{n} 함수 {name} 모듈:문자",f"{n}-1 출력 글자",f'{n}-2 반환 "{data}"',""])
    return "\n".join(code).encode(),dict(bytes=list(map(len,tables)),rows=list(map(len,buckets)),
        properties={k:props.count(i) for i,k in enumerate(CLASSES)},scalars=len(props)-2048)

if __name__=="__main__":
    data,stats=make()
    if "--create" in sys.argv and not TABLE.exists():
        with TABLE.open("xb") as f:f.write(data)
    if TABLE.read_bytes()!=data:raise ValueError("표가 원본과 다릅니다.")
    print(json.dumps(stats,ensure_ascii=False))
