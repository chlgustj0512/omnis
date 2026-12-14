"""Run an unchanged earlier suite in a fresh process against this generation.
The caller selects a suite, never an arbitrary Python module or binary.
The compatibility fixtures in sums and strings use the original RAM-only
writer (18). Other paired comparisons use the immediate predecessor (20).
"""
import runpy,sys
from unittest.mock import patch
import build_pages as build

SUITES="matrix time cost startup doctor check editor paired live sums reject".split()


def main():
    if not __debug__ or len(sys.argv)<2 or sys.argv[1] not in SUITES+["strings","verify","lists","large"]:
        raise SystemExit("Choose an existing suite with assertions enabled")
    suite=sys.argv.pop(1)
    with patch.dict(sys.modules,{"build_rom":build,"build_dense":build}):
        if suite in ("sums","strings"):
            with patch.object(build,"PARENT",build.previous.previous.PARENT):
                runpy.run_module(suite+"_rom",run_name="__main__")
        elif suite=="lists":
            runpy.run_module("lists_dense",run_name="__main__")
        elif suite=="large":
            with patch.object(build,"PARENT",build.previous.PARENT):
                runpy.run_module("large_dense",run_name="__main__")
        elif suite=="verify":
            import sums_rom,strings_rom
            with patch.object(sums_rom,"PARENT",build.previous.previous.PARENT),patch.object(strings_rom,"PARENT",build.previous.previous.PARENT):
                runpy.run_module("verify_pages",run_name="__main__")
        else:
            runpy.run_module(suite+"_rom",run_name="__main__")


if __name__=="__main__":
    main()
