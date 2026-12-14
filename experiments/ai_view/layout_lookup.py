"""A read-only client of a locally captured 'layout' response.
Only a trusted caller supplies raw and key. No model input goes to a command line."""
from dataclasses import dataclass
from launch_edit import digest,parse,check

@dataclass(frozen=True)
class LayoutLookup:
    raw:str
    key:str

    def read(self,key):
        check(type(key)is str and key==self.key==digest(self.raw.encode()))
        doc=parse(self.raw)
        check(doc["format"]=="omnis-layout/1")
        rows=doc["functions"]
        check(len(rows)==doc["kept"]+doc["omitted"])
        for i,r in enumerate(rows,1):
            check(type(r["declaration"])is int and r["declaration"]==i)
        return doc

    def menu(self):
        return [[r["declaration"],r.get("module",""),r["function"]]for r in self.read(self.key)["functions"]]

    def lookup(self,key,mode,text):
        doc=self.read(key)
        check(type(text)is str and len(text)<=2048)
        data=parse(text)
        check(type(data)is dict)
        rows=doc.pop("functions")
        if mode=="menu":
            check(set(data)=={"pick"} and type(data["pick"])is int)
            j=data["pick"]
            check(0<=j<=len(rows))
            matches=[] if not j else [rows[j-1]]
        else:
            check(mode=="name" and set(data)=={"module","name"} and all(type(v)is str for v in data.values()))
            name,mod=data["name"],data["module"]
            check(name or not mod)
            matches=[r for r in rows if r["function"]==name and (not mod or r.get("module")==mod)]
        if len(matches)!=1:return {"status":"unresolved"}
        row=matches[0]
        # Without a unique stable ID no selection is promoted to a trace.
        if not row.get("id") or sum(r.get("id")==row["id"] for r in rows)!=1:
            return {"status":"unresolved"}
        path=[row]
        while "via" in row:
            j=row["via"]["from"]
            check(type(j)is int and 1<=j<=len(rows) and len(path)<len(rows))
            row=rows[j-1]
            check("slot"in row)
            path.append(row)
        return dict(doc,target=path[0]["id"],path=list(reversed(path)))

def grouped(view):
    """Preserve *all* numbers, including colliding names and unqualified entries."""
    groups={}
    for j,mod,name in view.menu():groups.setdefault(mod,[]).append([j,name])
    return [[mod,pairs]for mod,pairs in groups.items()]

def restore(view,key,menu):
    from json import dumps
    view.read(key)
    check(dumps(menu,ensure_ascii=False,allow_nan=False)==dumps(grouped(view),ensure_ascii=False,allow_nan=False))
    rows=sorted([j,mod,name]for mod,pairs in menu for j,name in pairs)
    check(rows==view.menu())
    return rows
