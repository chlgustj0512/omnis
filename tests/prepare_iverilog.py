"""Project-local independent waveform oracle. Read the MSYS2 repository's
file index and download only packages that own required runtime DLLs."""
from pathlib import Path
import urllib.request, tarfile, hashlib, re
from io import BytesIO

dest=Path(__file__).resolve().parents[1]/".tools/iverilog"
dest.mkdir(parents=True,exist_ok=True)
host="https://repo.msys2.org/mingw/ucrt64/"
def fetch(name):
    with urllib.request.urlopen(host+name,timeout=60) as response: return response.read()
def fields(raw):
    return {parts[0].strip("%"):parts[1:] for group in raw.decode().split("\n\n") if (parts:=group.strip().splitlines())}
meta={}; owners={}
with tarfile.open(fileobj=BytesIO(fetch("ucrt64.files")),mode="r:*") as db:
    for member in db:
        pkg,_,name=member.name.partition("/")
        if name=="desc": meta[pkg]=fields(db.extractfile(member).read())
        if name=="files":
            for path in fields(db.extractfile(member).read()).get("FILES",[]):
                if path.startswith("ucrt64/bin/") and path.lower().endswith(".dll"): owners[path.rsplit("/",1)[-1].lower()]=pkg
todo=[next(k for k,d in meta.items() if d["NAME"]==["mingw-w64-ucrt-x86_64-iverilog"])]
seen=set()
while todo:
    pkg=todo.pop()
    if pkg in seen: continue
    seen.add(pkg)
    d=meta[pkg]; name=d["FILENAME"][0]
    raw=fetch(name)
    assert hashlib.sha256(raw).hexdigest()==d["SHA256SUM"][0]
    print(name,flush=True)
    with tarfile.open(fileobj=BytesIO(raw),mode="r:*") as archive:
        for member in archive:
            p=Path(member.name)
            if (member.isfile() or member.issym() or member.islnk()) and len(p.parts)>=3 and p.parts[0]=="ucrt64" and p.parts[1] in ("bin","lib","share") and ".." not in p.parts and p.suffix.lower() in (".dll",".exe",".vpi",".conf",".tgt"):
                data=archive.extractfile(member).read()
                target=dest/p;target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(data)
                if data[:2]==b"MZ":
                    for dll in set(re.findall(rb"(?i)(?<![.a-z0-9_+-])[a-z0-9_+-]+\.dll\x00",data)):
                        dep=owners.get(dll[:-1].decode().lower())
                        if dep and dep not in seen:todo.append(dep)
