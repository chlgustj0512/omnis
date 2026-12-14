"""Inject read faults and hold the second (unread) input open during the first callback."""
from test_assembly import (OUT,ROOT,TOOL,SEED,PROBE,tempfile,Path,json,sys,subprocess,
                           run,fold_cmd,digest,save,get)
import ctypes
from ctypes import wintypes

def writer(path):
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    f=kernel.CreateFileW
    f.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    f.restype=wintypes.HANDLE
    close=kernel.CloseHandle;close.argtypes=[wintypes.HANDLE]
    h=f(str(path),0x40000000,7,None,3,0x80,None)
    if h==ctypes.c_void_p(-1).value:return ctypes.get_last_error()
    assert close(h)
    return 0
def checks(w):
    sources=[w/"먼저",w/"아직",w/"마지막"]
    for i,f in enumerate(sources):f.write_bytes(("차"*200+str(i)+"\n").encode())
    image=OUT/"첫조립.obc"
    data={}
    for mode,err in [("single-byte",None),("short-chunks",None),("read-second","E_FILE_READ"),
                     ("early-end","E_FILE_READ"),("close","E_FILE_GRANT_CLOSE"),("barrier",None),("absent","E_FILE_GRANT")]:
        out=w/(mode+".txt")
        command=fold_cmd(PROBE,image,"첫","첫",sources if mode!="absent" else [*sources[:2],w/"없는파일"],out)
        command.insert(1,mode)
        if mode=="barrier":
            with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                try:
                    assert proc.stderr.readline().strip()==b"FOLD-READY"
                    assert [writer(f) for f in sources]==[32,32,32] and not out.exists()
                    stdout,stderr=proc.communicate(b"1",timeout=30)
                    assert proc.returncode==0
                finally:
                    if proc.poll() is None:proc.kill()
            assert [writer(f) for f in sources]==[0,0,0]
        else:
            p=subprocess.run(command,capture_output=True,timeout=30)
            assert p.returncode==(2 if err else 0),(p.returncode,p.stderr)
            stdout,stderr=p.stdout,p.stderr
        ob=json.loads(stderr.splitlines()[-1])
        # close is a synthetic OS refusal. The probe retains this handle
        # and explicitly closes it while reporting the event at teardown.
        assert ob["acquired"]==(2 if mode=="absent" else 3)
        assert ob["remaining"]==ob["close_failures"]==int(mode=="close")
        assert ob["closed"]+ob["remaining"]==ob["acquired"]
        if err:
            assert err.encode() in stderr and not stdout and not out.exists()
        else:
            assert json.loads(stdout)["chunks"]==6
            assert out.read_bytes()==b"\n".join(f.read_bytes()for f in sources)
        data[mode]=ob
    assert data["single-byte"]["reads"]==1806 and data["absent"]["reads"]==0
    return dict(probe=digest(PROBE),faults=data,writersDuring=[32]*3,writersAfter=[0]*3)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:result=checks(Path(d))
    if "--record" in sys.argv:save("host",result)
    assert result==get("host")
    print("PASS",len(result["faults"]))
