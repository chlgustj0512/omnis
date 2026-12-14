"""An offline UI regression on an archived trial for which accounting is already known."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import trace_approval as trace
import page_approval as page
import trial_condition as old
from trial_approval import ROOT,read,seal,HOST

def run():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        folder=Path(tmp)
        seal(folder/"accounting.json",read(old.OUT/"accounting.json"))
        seal(folder/"acceptance.json",read(HOST/"acceptance.json"))
        with patch.multiple(trace,OUT=folder,SUITE=old.SUITE,PROJECTS=old.PROJECTS,LOG=old.LOG,guard=old.guard),\
            patch.multiple(page,OUT=folder,SUITE=old.SUITE,VIEW=folder/"trial.html"):
            data=trace.build()
            seal(folder/"trace.json",data)
            page.VIEW.write_bytes(page.render())
            print(page.check())

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    run()
