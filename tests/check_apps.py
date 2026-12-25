"""Run independent application checks in their own interpreters and temp directories."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
import subprocess
import sys
from time import perf_counter


# Keep the display order of build-check.ps1. Only checks that write to
# private temporary directories and read the same runner belong here.
CHECKS = ("app_refactor", "app_consumers", "app_explore", "app_inputs", "app_tasks",
          "app_readers", "json", "stream_bytes", "wav_channels", "integer_output", "aligned_streams")


def check(name, exe):
    script = Path(__file__).with_name(f"check_{name}.py")
    return subprocess.run([sys.executable, "-B", "-X", "utf8", "-u", script, "--exe", exe],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8")


def run(exe, workers):
    start = perf_counter()
    pending = iter(CHECKS)
    active, reports = {}, {}
    shown = 0
    failed = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while not failed and len(active) < workers:
                name = next(pending, None)
                if name is None:
                    break
                active[pool.submit(check, name, exe)] = name
            if not active:
                break
            # A fast failure must not wait behind a slower earlier check.
            # Drain running peers so their own cleanup can finish.
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for job in done:
                name = active.pop(job)
                result = job.result()
                if result.returncode:
                    failed = True
                    print(f"E_{name.upper()} check_{name}.py (exit {result.returncode})",
                          result.stdout, sep="\n", file=sys.stderr, flush=True)
                else:
                    reports[name] = result.stdout
            while shown < len(CHECKS) and CHECKS[shown] in reports:
                name = CHECKS[shown]
                print(reports.pop(name), end="")
                shown += 1
                print(f"앱 검사 {shown}/{len(CHECKS)} · {name}까지 경과 {perf_counter()-start:.3f}초", flush=True)
    return not failed and shown == len(CHECKS)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("검사에는 Python의 assert가 필요합니다.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    if not run(args.exe.resolve(), args.workers):
        sys.exit(1)
