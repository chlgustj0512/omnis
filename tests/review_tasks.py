"""Paired, alternating runs of the same pure kitchen calculation."""
from pathlib import Path
import hashlib, json, statistics, subprocess, tempfile
ROOT=Path(__file__).resolve().parents[1]
EXE=ROOT/"build/omnis.exe"
BENCH=ROOT/"build/omnis-bench-core.exe"
def sha(raw): return hashlib.sha256(raw).hexdigest()
def run(*cmd): return subprocess.check_output(cmd,encoding="utf8",timeout=20).strip()
def main(tmp):
    original=(ROOT/"examples/tasks/저녁준비.omni").read_text(encoding="utf8")
    worker=original.split("\n2 함수 요리")[0]
    cases={}
    for name,left,right in [("example",2,10),("integer-loop",1500,3000)]:
        concurrent=original.replace("분량:2)",f"분량:{left})").replace("분량:10)",f"분량:{right})")
        sequential=worker+f"""

2 함수 요리
2-1 출력 결과<정수,작업사유<글자>>
2-2 대조 값:삶기(분량:{left})
2-2-1 경우 패턴:실패(e)
2-2-1-1 반환 실패(작업사유<글자>.실행실패(e))
2-2-2 경우 패턴:성공(라면)
2-2-2-1 상수 부대찌개 값:라면 + 1
2-2-2-2 대조 값:삶기(분량:{right})
2-2-2-2-1 경우 패턴:실패(e)
2-2-2-2-1-1 반환 실패(작업사유<글자>.실행실패(e))
2-2-2-2-2 경우 패턴:성공(파스타)
2-2-2-2-2-1 반환 성공(부대찌개 + 파스타)

3 함수 주함수
3-1 출력 결과<결과<정수,작업사유<글자>>,작업.시작실패>
3-2 반환 성공(요리())
"""
        programs={"sequential":sequential,"cooperative":concurrent}
        rows={}; paths={};want=f"성공(성공({left+right+1}))"
        for mode,text in programs.items():
            base=tmp/name/mode;base.mkdir(parents=True)
            src=base/"kitchen.omni";src.write_bytes(text.encode())
            image=src.with_suffix(".obc");run(EXE,"build",src,image); paths[mode]=image
            assert run(EXE,"run",image)==run(EXE,"run",src)==want
            rows[mode]=dict(source_utf8=text,source_bytes=src.stat().st_size,image_bytes=image.stat().st_size,
                            image_sha256=sha(image.read_bytes()),samples=[])
        for i in range(15):
            modes=list(rows)
            if i%2: modes.reverse()
            for mode in modes:
                sample=json.loads(run(BENCH,paths[mode],"주함수","--obc"))
                assert sample["value"]==want
                rows[mode]["samples"].append(sample)
        for r in rows.values():
            r["median"]={k:statistics.median(v[k] for v in r["samples"]) for k in r["samples"][0] if k!="value"}
        cases[name]=rows
    return dict(executable_sha256=sha(EXE.read_bytes()),bench_sha256=sha(BENCH.read_bytes()),cases=cases,
                protocol="각 프로그램 15회, 순서를 교대하고 매회 새 프로세스로 저장 실행 명령을 읽음. 동작 비교용이며 코어 병렬 속도 측정이 아님.")
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: data=main(Path(tmp))
    (ROOT/"build/task-costs.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    for name,case in data["cases"].items():
        print(name,{k:v["median"] for k,v in case.items()})
