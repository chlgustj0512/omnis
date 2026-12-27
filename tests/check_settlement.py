"""Rebuild the existing Omnis reader and verify its usable output on real files."""
import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT/"src/tools/정산.ps1"
EXAMPLE = TOOL.with_name("주문금액.csv")


def settlement_report(exe, work):
    import csv
    from io import StringIO
    from check_refactor import run
    from check_stream_bytes import check as publish

    image = work/"정산표.obc"
    run(exe,"build","--inputs",ROOT/"정산표.omapp",image,"--recheck-libraries")
    def report(source, state, count, groups, *, maximum=None, memory=None, indexed=False, ranked=False):
        total = sum((amount for _,_,amount in groups), Fraction()) if groups else ""
        out = StringIO(newline="")
        table = csv.writer(out,quoting=csv.QUOTE_ALL)
        table.writerow(["구분","상품","건수","합계"])
        if ranked:
            groups = sorted(groups, key=lambda g: g[2], reverse=True)
        for group in groups:
            table.writerow(["상품",*group])
        table.writerow(["총합","",sum(n for _,n,_ in groups),total])
        mode = "합계순" if ranked else "넓은" if indexed else "큰" if maximum is not None else ""
        entry = mode if ranked else mode+"정산"
        entries = ["--tsv" if source.suffix==".tsv" else "--csv", *(entry+s for s in ("시작","처리","완료"))]
        args = ["--arg", json.dumps(state,ensure_ascii=False)]
        if mode:
            args += ["--arg", maximum]
        if ranked:
            args += ["--arg", "false"]
        dest = work/f"{source.stem}-{state}{mode}.csv"
        ticket = publish(exe,image,source,dest,out.getvalue().encode(),
                         entries,args,limit=memory or ("8MiB" if mode else "1MiB"),summary=(count,str(total)))
        return dest, ticket

    saved, ticket = report(EXAMPLE,"확정",6,[("차",3,Fraction(3,10)),("우유",1,1),("물",1,0)])
    # The last package loaded by this image is the number reader. Neither
    # opening an input nor refusing an existing output belongs to its code.
    prior = saved.read_bytes()
    start = [image,"--csv","정산시작","정산처리","정산완료","--read-file"]
    run(exe,"save-stream",*start,EXAMPLE,"--out",saved,"--expect",ticket,"--arg",'"확정"',
        error="<사본 준비>:1 [-] E_STREAM_EXISTS")
    run(exe,"plan-stream",*start,work/"없는.csv","--out",saved,"--arg",'"확정"',
        error="<원본 열기>:1 [-] E_FILE_GRANT")
    assert saved.read_bytes() == prior
    report(EXAMPLE,"보류",6,[("우유",1,Fraction(1,2))])
    report(EXAMPLE,"예약",6,[])
    exact = ('"구분","상품","건수","합계"\r\n"상품","차","3","0.3"\r\n'
             '"상품","우유","1","1"\r\n"상품","물","1","0"\r\n"총합","","5","1.3"\r\n')
    for prefix, extra in [("", []), ("큰", ["--arg", 3]), ("넓은", ["--arg", 3])]:
        publish(exe,image,EXAMPLE,work/f"{prefix}십진.csv",exact.encode(),
                ["--csv",prefix+"정산시작",prefix+"정산처리",prefix+"십진정산완료"],
                ["--arg",'"확정"',*extra],limit="1MiB",summary=(6,"1.3"))
    print("십진 표기 · 기본·큰 정산의 환불, 0원과 유한소수, 기존 분수 표기 보존")
    # Monetary order is exact, even when binary floating point would tie.
    keys = ["1", "9007199254740993/9007199254740992", "0.5", "1/2", "2/4", "-1/7", "0"]
    for entry, descending in [("정렬위치", True), ("orderByNumber", False)]:
        order = sorted(range(1, len(keys)+1), key=lambda i: Fraction(keys[i-1]), reverse=descending)
        got = run(exe, "run", image, "수정렬::"+entry, "--arg", "["+",".join(keys)+"]",
                  "--arg", json.dumps(descending))
        assert got == f"성공({order})"
    empty = run(exe, "run", image, "수정렬::시작", "--arg", "true")
    for invalid in (0, 2):
        assert run(exe, "run", image, "수정렬::반영", "--arg", empty, "--arg", invalid,
                   "--arg", "1/2") == '실패("E_ORDER_INDEX")'
    report(EXAMPLE, "예약", 6, [], maximum=8, ranked=True)
    ranked = ["--csv", "합계순시작", "합계순처리", "합계순완료"]
    ordered = ('"구분","상품","건수","합계"\r\n"상품","우유","1","1"\r\n'
               '"상품","차","3","0.3"\r\n"상품","물","1","0"\r\n"총합","","5","1.3"\r\n')
    publish(exe, image, EXAMPLE, work/"합계순십진.csv", ordered.encode(), ranked,
            ["--arg", '"확정"', "--arg", 3, "--arg", "true"], limit="1MiB", summary=(6,"1.3"))
    # Compare the two ways of binding columns, including a table where a forced
    # header index would exhaust 128 KiB. Only matching rows need numeric parsing.
    for width in (300, 1024):
        wide = work / f"넓은{width}.tsv"
        cols = [f"c{i}" for i in range(width)]
        values = [""] * width
        for i, name, field in [(0, "상품", "컵"), (width//2, "상태", "확정"),
                               (width-2, "단가", "0.03"), (width-1, "수량", "3")]:
            cols[i], values[i] = name, field
        skip = values.copy()
        skip[width//2], skip[-2] = "취소", "1/0"
        with wide.open("w", encoding="utf8", newline="") as handle:
            csv.writer(handle, delimiter="\t").writerows([cols, values, skip])
        groups = [("컵", 1, Fraction(9, 100))]
        if width == 300:
            report(wide, "확정", 2, groups, memory="128KiB")
        report(wide, "확정", 2, groups, maximum=16, memory="1MiB", indexed=True)
    before = set(work.iterdir())
    for k, title in [(1, ""), (1, cols[2]), (-2, "누락"), (width//2, "누락")]:
        bad = cols.copy()
        bad[k] = title
        raw = "\t".join(bad).encode()
        wide.write_bytes(raw)
        run(exe, "--run-memory", "1MiB", "plan-stream", image, "--tsv",
            "넓은정산시작", "넓은정산처리", "넓은정산완료", "--read-file", wide,
            "--out", work/"실패.csv", "--arg", '"확정"', "--arg", 16, error="E_SCHEMA")
        assert set(work.iterdir()) == before and wide.read_bytes() == raw

    source = work/"별도.tsv"
    text = '상태\t수량\t상품\t단가\n확정\t2\t"큰 ""차""\n잔"\t-1/6\n확정\t1\t접시\t1/3\n취소\t1\t컵\t1/0'
    source.write_bytes(text.encode())
    report(source,"확정",3,[('큰 "차"\n잔',1,Fraction(-1,3)),("접시",1,Fraction(1,3))])
    report(source,"확정",3,[('큰 "차"\n잔',1,Fraction(-1,3)),("접시",1,Fraction(1,3))],maximum=2,ranked=True)
    before = set(work.iterdir())
    run(exe,"plan-stream",image,"--tsv","정산시작","정산처리","정산완료","--read-file",source,
        "--out",work/"미완성.csv","--arg",'"취소"',error="정산표.omni:36 [35-4-1-1] E_STREAM_RESULT: 표의 4번째 기록. E_ZERO_DIVIDE · 단가")
    assert source.read_bytes()==text.encode() and set(work.iterdir())==before
    print("정산표 · 상품별 분수·환불, 선택 없음과 0원, CSV·TSV 입력과 저장 사본 대조")

    report(source,"확정",3,[('큰 "차"\n잔',1,Fraction(-1,3)),("접시",1,Fraction(1,3))],maximum=2)
    report(EXAMPLE,"예약",6,[],maximum=1)
    # The first two names share a bucket. Composed and decomposed text,
    # quotes, newlines and an empty key must all keep distinct positions.
    names = ["초코우유","우유음료","가","가",'컵, "큰"\n잔',"","A","a"]
    names.extend(f"종류{i}" for i in reversed(range(4096-len(names))))
    orders = work/"섞인주문.csv"
    with orders.open("w",encoding="utf8",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["상품","단가","수량","상태"])
        writer.writerows((name,"1/3",i,"확정") for i,name in enumerate(names))
        writer.writerow(["제외","1/0",1,"보류"])
        writer.writerows((name,"1/6",-1,"확정") for name in reversed(names))
    report(orders,"확정",8193,[(name,2,Fraction(2*i-1,6)) for i,name in enumerate(names)],maximum=4096)

    before = set(work.iterdir())
    original = orders.read_bytes()
    for mode,extra,error in [
            ("", [], "표의 258번째 기록. E_SUM_GROUPS"),
            ("큰", ["--arg",256], "표의 258번째 기록. E_SUM_GROUPS"),
            ("큰", ["--arg",4095], "표의 4097번째 기록. E_SUM_GROUPS"),
            ("큰", ["--arg",0], "E_SUM_LIMIT")]:
        run(exe,"plan-stream",image,"--csv",*(mode+"정산"+s for s in ("시작","처리","완료")),
            "--read-file",orders,"--out",work/"미완성.csv","--arg",'"확정"',*extra,error=error)
        assert orders.read_bytes()==original and set(work.iterdir())==before
    run(exe,"plan-stream",image,"--tsv","큰정산시작","큰정산처리","큰정산완료","--read-file",source,
        "--out",work/"미완성.csv","--arg",'"취소"',"--arg",1,error="표의 4번째 기록. E_ZERO_DIVIDE · 단가")
    assert source.read_bytes()==text.encode() and set(work.iterdir())==before
    print("큰정산표 · 상품 4,096종과 역순 환불, 이름 충돌과 순서, 256종 기본 한도와 별도 한도 대조")

    # Move entries across page boundaries. An unchanged total
    # still increments the count. Equal totals keep first selected order.
    ranking = work/"순서변경.csv"
    with ranking.open("w",encoding="utf8",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["상품","단가","수량","상태"])
        writer.writerow([names[17],"1/0",1,"보류"])
        writer.writerows((name,"1/3",i,"확정") for i,name in enumerate(names))
        writer.writerows((names[i],"1/3",i%19-i,"확정") for i in reversed(range(len(names))))
    tied = [(name,2,Fraction(i%19,3)) for i,name in enumerate(names)]
    report(ranking,"확정",8193,tied,maximum=4096,ranked=True)
    raw = ranking.read_bytes()
    before = set(work.iterdir())
    for state, limit, error in [("보류",4096,"표의 2번째 기록. E_ZERO_DIVIDE · 단가"),
                                ("확정",4095,"표의 4098번째 기록. E_SUM_GROUPS")]:
        run(exe,"--run-memory","8MiB","plan-stream",image,*ranked,"--read-file",ranking,
            "--out",work/"미완성.csv","--arg",json.dumps(state,ensure_ascii=False),
            "--arg",limit,"--arg","false",error=error)
        assert ranking.read_bytes()==raw and set(work.iterdir())==before
    print("합계순 · 정확한 분수 비교, 상품 4,096종의 동액·순위 변경, 첫 선택 순서와 원본 보존")

    # Include both a partial block and a full last block. Use signed amounts
    # and fields containing quotes and newlines across every block boundary.
    for size, budget in [(129,"1MiB"), (16384,"16MiB")]:
        orders = work/f"마감{size}.csv"
        groups = []
        with orders.open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["상품","수량","단가","상태"])
            for i in range(size):
                name = f'"분류,{i}"\r\n세트' if i % 128 in (0,126,127) else f"물품{i}"
                qty = i % 13 - 6
                writer.writerow([name,qty,"1/3","확정"])
                groups.append((name,1,Fraction(qty,3)))
        report(orders,"확정",size,groups,maximum=size,memory=budget)
    print("큰정산 마감 · 129종과 16,384종의 인용·줄바꿈·분수, 저장한 전체 CSV를 독립 계산과 대조")
    # Converting one place per pass exhausted the finish budget here.
    # All 16,384 groups have an exact sixteen-place fractional part.
    count = 16384
    amount = "0.0000152587890625"
    assert Fraction(amount) == Fraction(1,65536) and count*Fraction(amount) == Fraction(1,4)
    orders = work/"십진주문.csv"
    orders.write_bytes(("상품,수량,단가,상태\n"+"".join(f"상품{i},1,1/65536,확정\n" for i in range(count))).encode())
    out = StringIO(newline="")
    writer = csv.writer(out,quoting=csv.QUOTE_ALL)
    writer.writerow(["구분","상품","건수","합계"])
    writer.writerows(["상품",f"상품{i}",1,amount] for i in range(count))
    writer.writerow(["총합","",count,"0.25"])
    publish(exe,image,orders,work/"십진마감.csv",out.getvalue().encode(),
            ["--csv","큰정산시작","큰정산처리","큰십진정산완료"],
            ["--arg",'"확정"',"--arg",count],limit="16MiB",summary=(count,"0.25"))
    print("십진 마감 · 16,384종의 1/65536을 열여섯 자리로 저장하고 총합 0.25와 대조")


def check(exe):
    if not __debug__: raise ValueError("Assertions required")
    initial = EXAMPLE.read_bytes()
    with TemporaryDirectory(prefix="정산 파일 ") as tmp:
        work = Path(tmp)
        settlement_report(exe, work)
        dest = work/"결과 1.json"
        def invoke(*args, error=None):
            p = subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",TOOL,"-Exe",exe,*args],
                               capture_output=True,cwd=work,timeout=90)
            out,err = p.stdout.decode(),p.stderr.decode()
            if error:
                assert p.returncode and error in err and not out,(p.returncode,out,err)
            else:
                assert not p.returncode and not err,(p.returncode,out,err)
            return out
        def receipt(path):
            doc=json.loads(path.read_bytes())
            assert doc["phase"]=="finish" and doc["root"]["tag"]=="ok"
            return doc["root"]["payload"]["fields"]
        assert "13/10" in invoke("-결과",dest.name)
        summary=receipt(dest)
        assert summary["읽은행"]["value"]=="6" and summary["선택행"]["value"]=="5"
        grouped={r["fields"]["이름"]["value"]:Fraction(r["fields"]["합계"]["value"])
                 for r in summary["항목들"]["list"]}
        assert grouped=={"차":Fraction(3,10),"우유":1,"물":0}
        assert sum(grouped.values())==Fraction(summary["총합"]["payload"]["value"])==Fraction(13,10)
        saved=dest.read_bytes()
        invoke("-Output",dest,error="E_OUTPUT_EXISTS")
        assert saved==dest.read_bytes()
        assert "총합   1/2" in invoke("-Column","상태","-Value","보류")

        source=work/"다른 자료.tsv"
        text='재료\t가격\t개수\t상태\n"큰\n잔"\t1/3\t3\t확정\n접시\t-1\t1\t확정\n컵\t1/0\t1\t반품\n'
        source.write_bytes(text.encode())
        opts=["-File",source.name,"-Amount","가격","-Quantity","개수","-Group","재료","-Column","상태"]
        for match,tag in [("확정","some"),("예약","none")]:
            result=work/(match+".json")
            invoke(*opts,"-Value",match,"-Output",result.name)
            total=receipt(result)["총합"]
            assert total["tag"]==tag
            if tag=="some": assert total["payload"]["value"]=="0"
        errors=work/"실패.json"
        invoke(*opts,"-Value","반품","-Output",errors,error="E_ZERO_DIVIDE")
        assert not errors.exists() and source.read_bytes()==text.encode()
        for i,(suffix,bad,code) in enumerate([
                ("csv","a,b\n1,2\n3,4,5","E_ROWS_WIDTH"),
                ("csv","a,b\n1,2\nx,3","E_NUM_SYNTAX"),
                ("csv","a,b\n,1","E_NUM_EMPTY"),
                ("csv","a,a\n1,2","E_QUERY_HEADER"),
                ("xlsx","a\n1","E_INPUT_FORMAT")]):
            f=work/(str(i)+"."+suffix)
            f.write_bytes(bad.encode())
            invoke("-파일",f,"-숫자열","a","-결과",errors,error=code)
            assert not errors.exists() and f.read_bytes()==bad.encode()
        assert saved==dest.read_bytes() and initial==EXAMPLE.read_bytes()
    print("파일 정산 통과 · 확정 13/10, 보류 1/2, 0과 없음 구별, 실패 시 결과 미작성 및 원본 보존")


if __name__=="__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
