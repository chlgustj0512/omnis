"""Instrument two frozen compiler sources in separate build directories only."""
from test_operand import ROOT,EXE,PRIOR as INST,OUT as OPER,Path,read,shutil,digest,json,sys
PROBE=ROOT/"build/wire-profile/probes"
OUT=ROOT/"output/wire-profile-0.23"
VERSIONS={"instruction":INST,"operand":OPER}
def put(p,raw):
    if p.exists():assert p.read_bytes()==raw,p
    else:p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(raw)
HEAD=r"""
#ifdef OMNIS_BOOTSTRAP_NATIVE
static double profile_rows,profile_words,profile_parse,profile_check;
static double profile_clock(void) {
    LARGE_INTEGER t,f;
    QueryPerformanceCounter(&t);QueryPerformanceFrequency(&f);
    return (double)t.QuadPart*1000.0/(double)f.QuadPart;
}
#endif
"""
def inject(k,s):
    def replace(a,b):
        nonlocal s
        assert s.count(a)==1,(k,a,s.count(a))
        s=s.replace(a,b)
    if k=="src/seed/main.c":
        replace("#define MAX_NODES 4096",HEAD+"\n#define MAX_NODES 4096")
    if k=="src/seed/package.inc":
        start=s.index("static char *load_package(const char *original)")
        end=s.index("static char *load_checked(",start)
        body=s[start:end]
        assert body.count("parse_document(source); check_document();")==2
        s=s[:start]+"""
static void profile_check_source(char *source) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    double start=profile_clock();
    parse_document(source);
    double parsed=profile_clock();
    check_document();
    profile_parse+=parsed-start;profile_check+=profile_clock()-parsed;
#else
    parse_document(source);check_document();
#endif
}
"""+body.replace("parse_document(source); check_document();","profile_check_source(source);")+s[end:]
    if k.endswith("/source_rows.inc"):
        replace("    int count=om_source_rows","    double started=profile_clock();\n    int count=om_source_rows")
        replace("    if(count<0) return 0;","    profile_rows+=profile_clock()-started;\n    if(count<0) return 0;")
    if k.endswith("/statement_words.inc"):
        replace("    ++word_reads;","    ++word_reads;\n    double started=profile_clock();")
        replace("    return &entry->scan;","    profile_words+=profile_clock()-started;\n    return &entry->scan;")
    if k.endswith("/standalone.inc"):
        for at,word in [
            ("    open_standalone_checker(checker,generator);","t0"),
            ("    char *source=standalone_source(source_path,","t1"),
            ("    int sites=0,generated=generate_program(source,&sites);","t2"),
            ("    Buffer image=build_output(source_path,","t3"),
            ("    Buffer review={0};","t4")]:
            replace(at,"    double "+word+"=profile_clock();\n"+at)
        replace('    puts("}");',r'''    printf(",\"ms\":[%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f]",
        t1-t0, t2-t1-profile_parse-profile_check,profile_rows,profile_words,
        profile_parse-profile_rows-profile_words,profile_check,t3-t2,t4-t3,profile_clock()-t4);
    puts("}");''')
    return s
def stage(tag):
    dest=PROBE/tag
    binary=ROOT/"build"/tag
    frozen=VERSIONS[tag]
    hashes=read(frozen/"verification.json")["sourceSha256"]
    for k,h in hashes.items():
        if not k.startswith("src/") or not k.endswith((".c",".inc",".h")):continue
        src=ROOT/k
        if digest(src)!=h:
            src=next(p for p in (OPER/"previous"/k,OUT/"previous"/k) if p.exists() and digest(p)==h)
        assert digest(src)==h
        put(dest/k,inject(k,src.read_text("utf8")).encode())
    for name in ("generator.obc","contracts.obc"):
        src=binary/"fresh"/name
        assert digest(src)==hashes[src.relative_to(ROOT).as_posix()]
        put(dest/name,src.read_bytes())
    print("PASS",tag)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for tag in VERSIONS:stage(tag)
