"""Fix a preflight naming collision before the first model dispatch.
Only the natural request changes. Preserve the rejected inputs, all source bytes
and the protocol. This one-off migration is not needed for new clean builds."""
from pathlib import Path
import json
import trial_roles as t

def correct():
    assert t.digest(t.LOCK)=="9d6f72456b2aa6e728a16582d4995821c92be051c1ee41c7ad5393bca97c8bf1"
    assert not any(f.exists() for f in [t.RESPONSES,t.LOG,t.BASE/"started.json",t.OUT/"overlap.json"])
    batch=t.read(t.PROJECTS)
    assert batch["builder"]==t.digest(t.DATA)=="9160a79c2cc864d8f15f1cec2ceac178dd203b9f98e578eeb4e9e69c5df657e6"
    saved=t.OUT/"preflight"
    saved.mkdir()
    for file in (t.DATA,t.PROJECTS,t.SUITE):
        (saved/(file.name+".original")).write_bytes(file.read_bytes())
    old,new="두 곳 모두 꼬리표를 달아 줘","두 곳 모두 품목에 표시 문구를 넣어 줘"
    text=t.DATA.read_text("utf8")
    assert text.count(old)==1
    t.DATA.write_bytes(text.replace(old,new).encode())
    batch["builder"]=t.digest(t.DATA)
    doc=t.read(t.SUITE)
    step=doc["cases"][6]["steps"][0]
    assert step["request"].count(old)==1
    step["request"]=step["request"].replace(old,new)
    t.PROJECTS.write_bytes(json.dumps(batch,ensure_ascii=False,separators=(",",":")).encode())
    doc["projects"]=t.digest(t.PROJECTS)
    t.SUITE.write_bytes(json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode())
    import layouts_roles
    for i,(source,p,c) in enumerate(layouts_roles.make()):
        assert (t.BASE/str(i)/"app.omni").read_bytes()==source.encode()
        assert c==doc["cases"][i] and all(batch["projects"][i][k]==v for k,v in p.items())
    t.seal(t.OUT/"overlap.json",t.inspect()[3])

if __name__=="__main__":correct()
