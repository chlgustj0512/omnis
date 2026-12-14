# The archived C seed and portable frontend keep separate entry points.
# Adapt the host view only. The current board backend is compiled directly.
function New-OmnisHostView([string]$root, [string]$dir) {
    $src = Join-Path $root 'src/bootstrap/portable'
    # Bind the frozen frontend to the new writer without editing any archived source.
    $stage = Join-Path $dir 'stage'
    foreach ($part in 'bootstrap/portable','bootstrap/lower','seed') {
        $null = [IO.Directory]::CreateDirectory((Join-Path $stage $part))
    }
    foreach ($part in 'bootstrap/portable/board.c','bootstrap/lower/expr_link.c') {
        Copy-Item -LiteralPath (Join-Path $root "src/$part") -Destination (Join-Path $stage $part)
    }
    # Replace the old gate, selector, comparison and adder implementations in
    # a private compilation unit. Frozen seed files are also used by older stages.
    $seed = Join-Path $root 'src/seed'
    $main = Join-Path $seed 'main.c'
    $circuit = Join-Path $seed 'circuit.inc'
    if ((Get-FileHash -LiteralPath $main).Hash -ne '9F30F6474D5700050AE2D4ACB20913A91D60BF7173AD11B890D00CFBAC002B1A' -or
        (Get-FileHash -LiteralPath $circuit).Hash -ne 'FF87F495EFB137B8C27857B2D767833CC20EA02FE27F5079AA975F1A2F3436BB') { throw '초기 조립기 확인 필요' }
    $net = [IO.File]::ReadAllText($circuit)
    $net = $net.Substring(0,$net.IndexOf('static int gate(')) + '#include "gates.inc"' + "`n" +
        $net.Substring($net.IndexOf('static NetWord net_const('))
    $net = $net.Substring(0,$net.IndexOf('/* Build the less-than')) + $net.Substring($net.IndexOf('static NetWord net_shift('))
    $net = $net.Substring(0,$net.IndexOf('        int x=a.pin[k],y=sub?')) +
        "        prev=carry;`n        r.pin[k]=gate_recipe(n,sub?G_SUB:G_ADD,a.pin[k],b.pin[k],prev,&carry);`n" +
        $net.Substring($net.IndexOf('    }', $net.IndexOf('        carry=gate(')))
    $front = [IO.File]::ReadAllText($main).Replace('#include "circuit.inc"','#include "gates_net.inc"')
    # Stage only the host instance. Neither of the private VMs shares
    # allocator state with the host or calls the replay hooks.
    $lower = Join-Path $root 'src/bootstrap/lower'
    $wordsFile = Join-Path $lower 'statement_words.inc'
    $importsFile = Join-Path $seed 'imports.inc'
    $driverFile = Join-Path $lower 'standalone.inc'
    if ((Get-FileHash -LiteralPath $wordsFile).Hash -ne '7716D6F2C9D99532650BB675FB2A9E296407613AF978248AB921E8F67477A3D1' -or
        (Get-FileHash -LiteralPath $importsFile).Hash -ne 'E3F4591D7B0292F284AAFA8EB342FCCC56902A3793E21AADD2D8238FCCBBF537' -or
        (Get-FileHash -LiteralPath $driverFile).Hash -ne 'C5B347157212CCBE7FC8D8207EA61A349EDBAB3C981E86782FCE7F654E285F06') { throw '판독기 원천 확인 필요' }
    $front = $front.Replace('#include "../bootstrap/lower/statement_words.inc"','#include "readback_words.inc"')
    $front = $front.Replace('#include "imports.inc"','#include "readback_imports.inc"')
    $front = $front.Replace('static size_t retained_code_bytes;',@'
static size_t retained_code_bytes,readback_reserved;
static void readback_drop(void);
'@).Replace('MEMORY_LIMIT-allocated-retained_code_bytes;', 'MEMORY_LIMIT-allocated-retained_code_bytes-readback_reserved;')
    $front = $front.Replace('static size_t room_for(size_t required) {',@'
static size_t room_for(size_t required) {
    if(readback_reserved && required>available_bytes()) readback_drop();
'@)
    $words = [IO.File]::ReadAllText($wordsFile)
    $words = $words.Replace('static WordEntry **edit_words;',@'
static WordEntry **edit_words;
#include "readback.inc"
'@).Replace('    WordEntry *entry=om_alloc(sizeof(*entry));',@'
    WordEntry *entry=readback_take(s,bytes);
    if(entry) {
        ++word_reuses;
        entry->next=*slot; *slot=entry;
        return &entry->scan;
    }
    size_t before_scan=allocated;
    entry=om_alloc(sizeof(*entry));
'@).Replace('entry->source=s; entry->next=*slot; *slot=entry;', 'entry->source=s; entry->next=*slot; *slot=entry; readback_note(entry,before_scan);')
    $imports = [IO.File]::ReadAllText($importsFile).Replace('if(!snapshots) lib->source=retain_text(base,bytes,body);', 'if(!snapshots) lib->source=readback_body(base,bytes,body);')
    $driver = [IO.File]::ReadAllText($driverFile).Replace('if(map) { rv_map(&machine);return 0; }',@'
if(map) {
            if(rv_explain) rv_details(&machine);
            rv_map(&machine);
            if(rv_explain) puts("}");
            return 0;
        }
'@).Replace('    custom_generator=generator!=NULL;',@'
    readback_custom=checker!=NULL;
    custom_generator=generator!=NULL;
'@).Replace('    read_libraries(lock,count,libs);',@'
    readback_begin();
    read_libraries(lock,count,libs);
    readback_link();
'@).Replace('    check_link(lock,source,path);',@'
    check_link(lock,source,path);
    readback_drop();
'@).Replace('    if(stats) printf(",\"directRows\":%u",om_direct_rows());',@'
    if(stats) printf(",\"directRows\":%u",om_direct_rows());
    if(stats && lock_path)
        printf(",\"linkedScanReuses\":%u,\"linkedScanDiscards\":%u,\"linkedScanPeakBytes\":%zu",
               readback_hits,readback_freed,readback_peak);
'@)
    [IO.File]::WriteAllText((Join-Path $dir 'readback_words.inc'),$words,[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $dir 'readback_imports.inc'),$imports,[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $stage 'bootstrap/lower/standalone.inc'),$driver,[Text.UTF8Encoding]::new($false))
    $wrapper = [IO.File]::ReadAllText((Join-Path $src 'wiring_seed.h')).Replace('#include "seed/main.c"','#include "gates_front.inc"')
    [IO.File]::WriteAllText((Join-Path $dir 'gates_net.inc'),$net,[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $dir 'gates_front.inc'),$front,[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $stage 'seed/main.c'),$wrapper,[Text.UTF8Encoding]::new($false))
    # Bind the new selector after graph construction. Refuse a changed splice point.
    $source = Join-Path $src 'board.inc'
    if ((Get-FileHash -LiteralPath $source).Hash -ne 'C40C78B6D11948844B992C511DA31230D8B0AB12BBBF46D8F48604FE4417B753') { throw '이전 상태 회로 생성기 확인 필요' }
    $board = [IO.File]::ReadAllText($source)
    $marker = '    n->output=net_call(n,step,n->inputs,NULL,0);'
    $start = $board.IndexOf($marker,[StringComparison]::Ordinal) + $marker.Length
    $end = $board.IndexOf('    return d;', $start,[StringComparison]::Ordinal)
    if ($start -lt $marker.Length -or $end -le $start) { throw '상태 회로 연결 위치 확인 필요' }
    $code = $board.Substring(0,$start) + "`n    wiring_select(n,f,&d);`n" + $board.Substring($end) + "`n#define wmain previous_board_main`n"
    [IO.File]::WriteAllText((Join-Path $stage 'bootstrap/portable/board.inc'),$code,[Text.UTF8Encoding]::new($false))

    $entry = Join-Path $stage 'bootstrap/lower/expr_link.c'
    $usage = [IO.File]::ReadAllText($entry).Replace('omnis-build run-rv64 파일.elf|파일.bin', 'omnis-build inspect-rv64 파일.elf\nomnis-build run-rv64 파일.elf|파일.bin').Replace('omnis-build verify-rv64 파일.elf|파일.bin 원본', 'omnis-build profile-rv64 파일.elf|파일.bin 원본 [시작함수] [연산 옵션] [--lock 잠금 --library 패키지]\nomnis-build verify-rv64 파일.elf|파일.bin 원본')
    [IO.File]::WriteAllText($entry,$usage,[Text.UTF8Encoding]::new($false))
}
