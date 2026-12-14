"""Bind only this test's private Ollama server and its descendants to a Windows job."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
from unittest.mock import patch
import subprocess
import sys
import trial_draft as t

def api(name,returns,*args):
    fn=getattr(c.WinDLL("kernel32",use_last_error=True),name)
    fn.argtypes=args
    fn.restype=returns
    return fn

class Limits(c.Structure):
    _fields_=[("perProcess",c.c_int64),("perJob",c.c_int64),("flags",w.DWORD),
              ("minWorkingSet",c.c_size_t),("maxWorkingSet",c.c_size_t),
              ("limit",w.DWORD),("affinity",c.c_size_t),("priority",w.DWORD),
              ("scheduling",w.DWORD),("io",c.c_uint64*6),("memory",c.c_size_t*4)]

@contextmanager
def private():
    import inspect
    owner=sys.modules[inspect.unwrap(t.old.driver.old.server).__module__]
    make=api("CreateJobObjectW",w.HANDLE,c.c_void_p,w.LPCWSTR)
    configure=api("SetInformationJobObject",w.BOOL,w.HANDLE,c.c_int,c.c_void_p,w.DWORD)
    join=api("AssignProcessToJobObject",w.BOOL,w.HANDLE,w.HANDLE)
    close=api("CloseHandle",w.BOOL,w.HANDLE)
    job=make(None,None)
    if not job:raise c.WinError(c.get_last_error())
    try:
        limits=Limits(flags=0x2000) # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not configure(job,9,c.byref(limits),c.sizeof(limits)):
            raise c.WinError(c.get_last_error())
        class Launcher:
            DEVNULL=subprocess.DEVNULL
            CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW
            @staticmethod
            def Popen(command,**kwargs):
                if command!=["ollama","serve"] or not kwargs["env"]["OLLAMA_HOST"].startswith("127.0.0.1:"):
                    raise ValueError("Expected isolated server")
                proc=subprocess.Popen(command,**kwargs)
                if not join(job,int(proc._handle)):
                    error=c.WinError(c.get_last_error())
                    proc.terminate()
                    proc.wait(timeout=20)
                    raise error
                return proc
        # Patch the private launcher only. Do not affect other Ollama instances,
        # shell settings, user applications or execution of the Omnis verifier.
        with patch.object(owner,"subprocess",Launcher):
            yield
    finally:
        if not close(job):raise c.WinError(c.get_last_error())

def launch(mode):
    if not __debug__:raise ValueError("Assertions required")
    with private():
        if mode=="--resume":
            import resume_draft
            resume_draft.resume()
        elif mode=="--transfer":
            import transfer_draft as h
            import controls_draft
            assert len(t.lines(t.LOG))==128 and t.read(controls_draft.PATH)["modelCalls"]==0
            h.play(True)
            data=h.report()
            t.seal(h.RESULT,data)
            print(data["arms"])
        elif mode=="--challenge":
            import challenge_draft
            print(challenge_draft.run(True)["groups"])
        else:raise ValueError(mode)

if __name__=="__main__":
    mode,=sys.argv[1:]
    launch(mode)
