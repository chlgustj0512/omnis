#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,[switch]$RegionFaultTests,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))

$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$traceRoot=$PSScriptRoot
if (!$Destination) { $Destination=Join-Path $traceRoot ('build/sources/'+[guid]::NewGuid().ToString('N')) }

function Set-OmnisSourceHook([string]$Text,[string]$Search,[string]$Replacement) {
    $start=$Text.IndexOf($Search,[StringComparison]::Ordinal)
    if ($start -lt 0 -or $start -ne $Text.LastIndexOf($Search,[StringComparison]::Ordinal)) {
        throw "E_SOURCES_HOOK $Search"
    }
    $Text.Replace($Search,$Replacement)
}

# Keep the sealed trace release reproducible. Inherit its checks and extend
# the build instructions in memory before generating either compiler.
$bytes=[IO.File]::ReadAllBytes((Join-Path $traceRoot 'build-trace.ps1'))
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne 'DCBE60097AE24279494B49A2732C63EEE3FDDB975BEF103F04531D3749549212') {
    throw 'E_SOURCES_HOST'
}
$base=[Text.Encoding]::UTF8.GetString($bytes)
$begin=$base.IndexOf('function Write-OmnisVisitHeaders(', [StringComparison]::Ordinal)
$end=$base.LastIndexOf('& ([scriptblock]::Create($script))', [StringComparison]::Ordinal)
if ($begin -lt 0 -or $end -le $begin) { throw 'E_SOURCES_SCRIPT' }
. ([scriptblock]::Create($base.Substring($begin,$end-$begin)))

function Write-OmnisInputHeaders([string]$Stage) {
    # The original executor is a sealed input of the previous generation.
    # Extend just the stage-local copy after the visit hooks have been checked.
    $target=Join-Path $Stage 'core_execute.inc'
    $s=[IO.File]::ReadAllText($target)
    # Only the virt channel compiler keeps the verified operand types until
    # it has copied the live endpoints. Other consumers release them as usual.
    $where='static void verify_depths(CoreFunction *f,int *depths) {'
    $s=Set-OmnisSourceHook $s $where 'static void verify_entries(CoreFunction *f,int *depths,CoreStackType ***keep) {'
    $where='    release_since(base,base_bytes);
}
static void verify_core(CoreFunction *f)'
    $s=Set-OmnisSourceHook $s $where '    if(keep) *keep=v.entry; else release_since(base,base_bytes);
}
static void verify_depths(CoreFunction *f,int *depths) { verify_entries(f,depths,NULL); }
static void verify_core(CoreFunction *f)'
    $where='static int core_turn(CoreMachine *m,unsigned budget) {'
    $s=Set-OmnisSourceHook $s $where ('#include "value_inputs.inc"'+[char]10+$where)
    $where='case IR_MAKE_LIST: case IR_MAKE_RECORD: case IR_MAKE_COPY: {'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'                if(om_inputs_active && i->op==IR_MAKE_RECORD && sp>0 && om_input_pack(f,pc,i,&stack[sp-1])) break;')
    $where='case IR_FIELD: stack[sp-1]=stack[sp-1].storage->items[i->b]; break;'
    $s=Set-OmnisSourceHook $s $where 'case IR_FIELD: stack[sp-1]=om_input_field(stack[sp-1],i); break;'
    [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
}
$script=Set-OmnisSourceHook $script 'Write-OmnisVisitHeaders $work $stage' 'Write-OmnisVisitHeaders $work $stage; Write-OmnisInputHeaders $stage'
$script=Set-OmnisSourceHook $script '#include "transform.inc"''' '#include "transform.inc"''+[char]10+''#include "value_sources.inc"'''
$script=Set-OmnisSourceHook $script 'int transformed=stream_command' 'int sources=value_sources_command(argc,argv); if(sources>=0) return sources; int transformed=stream_command'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'sources=(Get-FileHash (Join-Path $source ''trace/value_sources.inc'')).Hash;')
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'inputs=(Get-FileHash (Join-Path $source ''trace/value_inputs.inc'')).Hash;')
function Write-OmnisMemoryHeaders([string]$Work,[string]$Stage) {
    # run .obc uses a separate C unit. Keep the original executor for this
    # unit and never change the inputs shared by the two compiler builds.
    $vm=Join-Path $Stage 'vm'
    $null=New-Item -ItemType Directory -Path $vm
    foreach ($part in 'address_vm.c','wiring_generator.c','core_execute.inc') {
        [IO.File]::Copy((Join-Path $Work $part),(Join-Path $vm $part))
    }
    $s=[IO.File]::ReadAllText((Join-Path $Work 'dense_vm.c'))
    $where='return generator_image_driver(argc,argv);'
    $s=Set-OmnisSourceHook $s $where ('if(om_memory.enabled) om_policy=&om_memory;'+[char]10+'    '+$where)
    [IO.File]::WriteAllText((Join-Path $vm 'dense_vm.c'),$s,[Text.UTF8Encoding]::new($false))

    # Keep append_bytes as one routine. After the heap checks changed, Zig
    # inlined this capacity check and copy at thousands of output sites.
    $json=[IO.File]::ReadAllText((Join-Path $traceRoot 'src/seed/ons_json.inc'))
    $json=Set-OmnisSourceHook $json 'static void append_bytes(' 'static __declspec(noinline) void append_bytes('
    [IO.File]::WriteAllText((Join-Path $Stage 'ons_json.inc'),$json,[Text.UTF8Encoding]::new($false))
    foreach ($front in $true,$false) {
        if ($front) {
            $target=Join-Path $Stage 'gates_front.inc'
            $s=[IO.File]::ReadAllText($target)
            $reserved='retained_code_bytes+readback_reserved'
        } else {
            $target=Join-Path $vm 'dense_main.c'
            $s=[IO.File]::ReadAllText((Join-Path $Work 'dense_main.c'))
            $reserved='retained_code_bytes'
        }
        $where='static size_t available_bytes(void) { return MEMORY_LIMIT-allocated-'+$reserved.Replace('+','-')+'; }'
        $s=Set-OmnisSourceHook $s $where ('#include "memory_budget.inc"'+[char]10+'static size_t available_bytes(void) { return om_available('+$reserved+'); }')
        $s=Set-OmnisSourceHook $s 'bytes>MEMORY_LIMIT-sizeof(Allocation)' 'bytes>SIZE_MAX-sizeof(Allocation)'
        $where='allocated+=p->bytes;'
        $s=Set-OmnisSourceHook $s $where ($where+' om_memory_sample(p->bytes);')
        $s=Set-OmnisSourceHook $s '    gc_begin();' ('    om_memory_begin();'+[char]10+'    gc_begin();')
        foreach ($guard in 'if(bytes>SIZE_MAX-sizeof(Allocation))','if(bytes+sizeof(Allocation)>room_for(bytes+sizeof(Allocation)))') {
            $legacy='"씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다."'
            $s=Set-OmnisSourceHook $s ($guard+[char]10+'        allocation_failure('+$legacy+');') ($guard+[char]10+'        allocation_failure(om_memory_reason('+$legacy+'));')
        }
        $s=Set-OmnisSourceHook $s 'if(required>limit) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");' 'if(required>limit) om_fail("E_RESOURCE","%s",om_memory_reason("목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));'
        [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
    }
    $s=[IO.File]::ReadAllText((Join-Path $Work 'flat_list.inc'))
    $s=Set-OmnisSourceHook $s 'om_fail("E_RESOURCE","정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산).");' 'om_fail("E_RESOURCE","%s",om_memory_reason("정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));'
    $where='if(!s->packed) return s->items[index];'
    $s=Set-OmnisSourceHook $s $where ($where+'
#ifdef OM_REGION_CELLS
    if(s==om_region_result) return om_region_unpack(list,index);
#endif')
    [IO.File]::WriteAllText((Join-Path $Stage 'flat_list.inc'),$s,[Text.UTF8Encoding]::new($false))
    $target=Join-Path $Stage 'dense_probes.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='discard_between(gc_base,gc_base_bytes,end,end_bytes);'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'        om_memory_finish_case();')
    [IO.File]::WriteAllText($target,$s,[Text.UTF8Encoding]::new($false))
}
$script=Set-OmnisSourceHook $script 'Write-OmnisInputHeaders $stage' 'Write-OmnisInputHeaders $stage; Write-OmnisMemoryHeaders $work $stage'
$script=Set-OmnisSourceHook $script '(Join-Path $work ''address_vm.c'')' '(Join-Path $stage ''vm/address_vm.c'')'
$script=Set-OmnisSourceHook $script '#include "value_sources.inc"''' '#include "value_sources.inc"''+[char]10+''#include "memory_cli.inc"'''
$script=Set-OmnisSourceHook $script '$dispatch=$checked+' '$dispatch=$checked+[char]10+''    om_memory_cli(&argc,argv);''+'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'memory=(Get-FileHash (Join-Path $source ''trace/memory_budget.inc'')).Hash;memoryCli=(Get-FileHash (Join-Path $source ''trace/memory_cli.inc'')).Hash;')
function Write-OmnisVirtHeaders([string]$Work,[string]$Stage) {
    # Extend the same verified emitter used by --rv64. Keep both the sealed
    # input and its independently reproducible board target intact.
    $encoding=[Text.UTF8Encoding]::new($false)
    # Extend the existing reachability queue with explicit entry points.
    # Keep unrelated declarations out of the machine image.
    $s=[IO.File]::ReadAllText((Join-Path $omnisProjectRoot 'src/seed/core_ir.inc'))
    $where='static void compile_core(int entry) {'
    $s=Set-OmnisSourceHook $s $where 'static void compile_core_roots(int entry,const int *roots,int count) {'
    $where='    else core_enqueue(entry,queue);'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    for(int i=0;i<count;i++) core_enqueue(roots[i],queue);')
    $s+=[char]10+'static void compile_core(int entry) { compile_core_roots(entry,NULL,0); }'+[char]10
    [IO.File]::WriteAllText((Join-Path $Stage 'core_ir.inc'),$s,$encoding)
    $s=[IO.File]::ReadAllText((Join-Path $Work 'rv64.inc'))
    # A wait failure has its own variant (execution error or stop).
    # Reuse the ordinary checked calling convention and nested flag bits.
    $fixed=[IO.File]::ReadAllText((Join-Path $Work 'rv_fixed.inc'))
    $fixed=Set-OmnisSourceHook $fixed 'kind==F_OBSERVATION||kind==F_RESULT;' 'kind==F_OBSERVATION||kind==F_RESULT||kind==F_TASK_REASON;'
    [IO.File]::WriteAllText((Join-Path $Stage 'virt_fixed.inc'),$fixed,$encoding)
    $s=Set-OmnisSourceHook $s '#include "rv_fixed.inc"' '#include "virt_fixed.inc"'
    $where='typedef struct RxLink RxLink;'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'#include "targets/virt/options.inc"')
    $where='RvLayout *functions,*layout;'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    VirtBoot *boot; int resume;')
    # Capture the actual return PC, independent of how many reloads follow it.
    $frames=[IO.File]::ReadAllText((Join-Path $omnisProjectRoot 'src/targets/frames/frames.inc'))
    $where='rv_j(e,RA,target->start);'
    $frames=Set-OmnisSourceHook $frames $where ($where+' e->resume=e->pc;')
    [IO.File]::WriteAllText((Join-Path $Stage 'virt_frames.inc'),$frames,$encoding)
    $s=Set-OmnisSourceHook $s '#include "targets/frames/frames.inc"' '#include "virt_frames.inc"'
    $where='rv_addi(e,A1,0,reason); rv_fields(e,FORM_I,115,0,0,0,0,1);'
    $s=Set-OmnisSourceHook $s $where 'rv_addi(e,A1,0,reason); if(e->boot) rv_j(e,VT_LINK,e->boot->fault); else rv_fields(e,FORM_I,115,0,0,0,0,1);'
    $where='static void rv_pass(RvEmit *e,int entry) {'
    $s=Set-OmnisSourceHook $s $where ('#include "targets/virt/boot.inc"'+[char]10+'static void rv_board_start(RvEmit *e,int entry) {')
    $where='    state_stop(e,result);'
    $s=Set-OmnisSourceHook $s $where ($where+'
}
static void rv_pass(RvEmit *e,int entry) {
    e->pc=0;
    if(e->boot) virt_start(e,entry);
    else rv_board_start(e,entry);')
    $emit='static RvEmit rv_emit_entry(int entry,unsigned prefix,int exact) {'
    $s=Set-OmnisSourceHook $s $emit 'static RvEmit rv_emit_target(int entry,unsigned prefix,int exact,VirtBoot *boot) {'
    $where='    compile_core(entry);'
    $s=Set-OmnisSourceHook $s $where ('    if(boot && boot->tasks) compile_core_roots(entry,boot->tasks->roots,boot->tasks->count);
    else compile_core(entry);')
    $where='RvEmit e={.functions=om_alloc((size_t)function_count*sizeof(RvLayout))};'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    e.boot=boot;
    if(boot && boot->tasks) vc_prepare(boot->tasks);')
    $where='static void rv_inst(RvEmit *e,CoreFunction *f,int pc) {'
    $s=Set-OmnisSourceHook $s $where ('#include "targets/virt/channel_ir.inc"'+[char]10+$where)
    $where='    if(e->rx&&t) (void)rx_type(t);'
    $s=Set-OmnisSourceHook $s $where ('    if(vc_active(e)) { if(vc_instruction(e,i,h)) return; }
    else if(e->rx&&t) (void)rx_type(t);')
    $where='            (void)rv_type(f->result);'
    $s=Set-OmnisSourceHook $s $where ('            if(vc_active(&e)) vc_contract(boot->tasks->io,f);
            else {
    '+$where)
    $where='            for(int j=0;j<f->params;++j) (void)rv_type(f->locals[j]);'
    $s=Set-OmnisSourceHook $s $where ('    '+$where+[char]10+'            }')
    $where='        rv_frame_inputs(e,f->params);'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'        if(vc_active(e)) vr_inputs(e,f);')
    $s=Set-OmnisSourceHook $s 'verify_depths(f,l->depth);' 'if(vc_active(&e)) vc_collect(boot->tasks->io,f,l); else verify_depths(f,l->depth);'
    $s=Set-OmnisSourceHook $s 'state_collect(&e,f,l);' 'if(!vc_active(&e)) state_collect(&e,f,l);'
    $s=Set-OmnisSourceHook $s 'state_range(e,i,h);' 'if(vc_active(e)) vc_range(e,i,h); else state_range(e,i,h);'
    $where='    rv_branch_check(!fixups.pending);'
    $s=Set-OmnisSourceHook $s $where ('    if(vc_active(&e)) core_require(!boot->tasks->io->cursor && !boot->tasks->io->pending);'+[char]10+$where)
    $s=Set-OmnisSourceHook $s 'rom_file(&e,prefix,size);' 'rom_file(&e,prefix,boot && boot->tasks?vt_end(size):size);'
    $where='static RvEmit rv_make('
    $s=Set-OmnisSourceHook $s $where ($emit+' return rv_emit_target(entry,prefix,exact,NULL); }'+[char]10+$where)
    [IO.File]::WriteAllText((Join-Path $Stage 'rv64.inc'),$s,$encoding)

    $target=Join-Path $Stage 'stage/bootstrap/lower/standalone.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='static int standalone_build(int argc,wchar_t **argv) {'
    $s=Set-OmnisSourceHook $s $where ('#include "targets/virt/build.inc"'+[char]10+$where+[char]10+'    int uart_block=0; VirtTasks virt_tasks={0};')
    $where='if(!wcscmp(arg,L"--rv64") && !circuit && !rv64) {'
    $s=Set-OmnisSourceHook $s $where ('if(rv64==5 && !wcscmp(arg,L"--trace-switches") && !virt_tasks.trace) { virt_tasks.trace=1; continue; }
        if(!wcscmp(arg,L"--rv64-virt") && !wcscmp(argv[1],L"build") && !circuit && !rv64) {
            rv64=5;
            if(i+1<argc && wcsncmp(argv[i+1],L"--",2)) entry=utf8(argv[++i]);
            continue;
        }
        '+$where)
    $where='else if(!wcscmp(arg,L"--library")) libs[lib_count++]=v;'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'        else if(!wcscmp(arg,L"--uart-block") && !uart_block && rv64==5) uart_block=virt_block_size(v);
        else if(rv64==5 && !wcscmp(arg,L"--task")) vt_option(&virt_tasks,v);
        else if(rv64==5 && !wcscmp(arg,L"--file-in")) vt_file(&virt_tasks,v,0);
        else if(rv64==5 && !wcscmp(arg,L"--disk-in")) vt_file(&virt_tasks,v,1);
        else if(rv64==5 && !wcscmp(arg,L"--uart-in")) vt_port(&virt_tasks,v,1,0);
        else if(rv64==5 && !wcscmp(arg,L"--uart-out")) vt_port(&virt_tasks,v,0,1);
        else if(rv64==5 && !wcscmp(arg,L"--uart-io")) vt_port(&virt_tasks,v,1,1);
        else if(rv64==5 && !wcscmp(arg,L"--list-reserve") && !virt_tasks.list_reserve) virt_tasks.list_reserve=vt_list_reserve(v);
        else if(rv64==5 && !wcscmp(arg,L"--slice-us") && !virt_tasks.slice_us) virt_tasks.slice_us=vt_slice(v);')
    $where='    Net *net=NULL;'
    $s=Set-OmnisSourceHook $s $where ('    if(rv64==5) return virt_build(output,*entry?entry:NULL,uart_block,stats,sites,generated,&virt_tasks);'+[char]10+$where)
    [IO.File]::WriteAllText($target,$s,$encoding)
}
function Write-OmnisRegionHeaders([string]$Work,[string]$Stage) {
    # Preserve relative includes within the sealed release. The new gate is
    # installed only in this stage and runs before publication of the image.
    foreach ($path in 'seed/main.c','bootstrap/portable/board.c','bootstrap/portable/board.inc',
                       'bootstrap/lower/expr_link.c','bootstrap/lower/standalone.inc') {
        $inputFile=Join-Path $Work "stage/$path"
        $outputFile=Join-Path $Stage "stage/$path"
        $null=[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($outputFile))
        [IO.File]::Copy($inputFile,$outputFile)
    }
    $encoding=[Text.UTF8Encoding]::new($false)
    # A bare unknown token stays a name until the checker resolves shadowing.
    # Lower only its checked literal form. Keep the sealed release unchanged.
    $target=Join-Path $Stage 'stage/bootstrap/lower/expr_link.c'
    $s=[IO.File]::ReadAllText($target)
    $where='else if(equal(op,"constant")) {'
    $s=Set-OmnisSourceHook $s $where 'else if(equal(op,"constant") ||
                (equal(op,"read.name") && e->kind==EX_VALUE && e->keyword_candidate &&
                 !e->ref.id && e->name && variant_word(canonical(e->name))==V_UNCONFIRMED &&
                 e->value.type==TY_LOGIC && e->value.boolean==LOGIC_UNKNOWN)) {'
    [IO.File]::WriteAllText($target,$s,$encoding)
    $target=Join-Path $Stage 'stage/bootstrap/lower/standalone.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='static int standalone_build(int argc,wchar_t **argv) {'
    $s=Set-OmnisSourceHook $s $where ('#include "region.inc"'+[char]10+$where+[char]10+'    int region_count=0; char **regions=NULL;')
    $where='else if(!wcscmp(arg,L"--task-entry") && !task_entry) task_entry=v;'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'        else if(!wcscmp(arg,L"--require-region") && *v && !wcscmp(argv[1],L"build")) {
            if(!regions) regions=om_alloc((size_t)argc*sizeof(*regions));
            regions[region_count++]=v;
        }')
    $where='if((flow&&(circuit||rv64))||(task_entry&&!flow))'
    $s=Set-OmnisSourceHook $s $where ('if(region_count && (circuit||rv64)) om_fail("E_ARGUMENT","--require-region은 .obc 빌드에만 쓸 수 있습니다.");'+[char]10+'    '+$where)
    $where='publish_bytes(output,image.data,(DWORD)image.length,0,0);'
    $s=Set-OmnisSourceHook $s $where ('Buffer region_report={0};'+[char]10+'    if(region_count) region_report=om_region_build(image,source_path,region_count,regions);'+[char]10+'    '+$where)
    $where='if(flow) printf(",\"taskFlow\":%s",review.data);'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    if(region_count) printf(",\"region\":%s",region_report.data);')
    [IO.File]::WriteAllText($target,$s,$encoding)

    $s=[IO.File]::ReadAllText((Join-Path $Work 'gc.inc'))
    $where='static void gc_collect(void) {'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    if(om_region_running) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 회수를 요청했습니다.");')
    # The reused list lives before gc_base. Register its ordinary allocation
    # header for tracing child values after return, never for sweeping.
    $where='    for(Allocation *a=allocations;a!=gc_base;a=a->next) {
        unsigned h=gc_hash(a+1);
        a->bucket=gc_buckets[h]; gc_buckets[h]=a;
        a->mark=a->queued=a->visible=a->scanned=0;
    }'
    $s=Set-OmnisSourceHook $s $where '    for(Allocation *a=allocations;a!=gc_base;a=a->next) om_gc_index(a);
    if(om_region_result) om_gc_index((Allocation *)om_region_result-1);'
    $s=Set-OmnisSourceHook $s 'static void gc_collect(void) {' 'static void om_gc_index(Allocation *a) {
    unsigned h=gc_hash(a+1);
    a->bucket=gc_buckets[h]; gc_buckets[h]=a;
    a->mark=a->queued=a->visible=a->scanned=0;
}
static void gc_collect(void) {'
    [IO.File]::WriteAllText((Join-Path $Stage 'region_gc.inc'),$s,$encoding)
    $target=Join-Path $Stage 'gates_front.inc'
    $s=[IO.File]::ReadAllText($target)
    $s=Set-OmnisSourceHook $s '#include "gc.inc"' '#include "region_gc.inc"'
    $s=Set-OmnisSourceHook $s '#include "flat_list.inc"' '#define OM_REGION_CELLS 1
static ListStorage *om_region_result;
static Value om_region_unpack(Value list,unsigned index);
#include "flat_list.inc"'
    $where='void *om_alloc(size_t bytes) {'
    $s=Set-OmnisSourceHook $s $where ($where+[char]10+'    if(om_region_running) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 할당을 요청했습니다.");')
    [IO.File]::WriteAllText($target,$s,$encoding)

    $target=Join-Path $Stage 'core_execute.inc'
    $s=[IO.File]::ReadAllText($target)
    $where='static int core_turn(CoreMachine *m,unsigned budget) {'
    $s=Set-OmnisSourceHook $s $where ('static Value om_region_append(Value list,Value item);'+[char]10+$where)
    $where='stack[sp-1]=binary_value((ExprKind)i->c,i->primitive,t,stack[sp-1],right);'
    $s=Set-OmnisSourceHook $s $where ('if(om_region_running && i->c==EX_APPEND) stack[sp-1]=om_region_append(stack[sp-1],right);
                else '+$where)
    $where='static Value run_core_args(int fn,const Value *args,const int *slots) {'
    $s=Set-OmnisSourceHook $s $where ('#include "region_frames.inc"'+[char]10+$where)
    $where='    core_enter(&main_machine,fn,args,slots);'
    $s=Set-OmnisSourceHook $s $where ('    if(om_region_reserved) om_region_enter(args,core_functions[fn].params);'+[char]10+$where)
    $where='    Value result=main_machine.result;'
    $s=Set-OmnisSourceHook $s $where ('    if(om_region_reserved) om_region_leave();'+[char]10+$where)
    [IO.File]::WriteAllText($target,$s,$encoding)

    $target=Join-Path $Stage 'dense_probes.inc'
    $s=[IO.File]::ReadAllText($target)
    $s=Set-OmnisSourceHook $s 'literals[i]=entry_data(r->args[i],f->inputs[i]->declared);' 'literals[i]=om_region_cases && om_region_cases[k].input ? om_region_literal(k,i) :
                        entry_data(r->args[i],f->inputs[i]->declared);'
    [IO.File]::WriteAllText($target,$s,$encoding)
}
$script=Set-OmnisSourceHook $script 'Write-OmnisMemoryHeaders $work $stage' 'Write-OmnisMemoryHeaders $work $stage; Write-OmnisRegionHeaders $work $stage; Write-OmnisVirtHeaders $work $stage'
$script=Set-OmnisSourceHook $script 'om_memory_cli(&argc,argv);' 'om_memory_cli(&argc,argv); if(argc>=2 && !wcscmp(argv[1],L"inspect-region")) return om_region_inspect(argc,argv); if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) puts("omnis inspect-region 실행파일.obc 함수 [--expect 파일지문]\nomnis build 원본 새파일.obc [--require-region 함수 ...]\nomnis run-many 파일.obc [--expect 파일지문] [--usage] --region --case 함수 [--arg 값 ...]");'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'region=(Get-FileHash (Join-Path $source ''trace/region.inc'')).Hash;frames=(Get-FileHash (Join-Path $source ''trace/region_frames.inc'')).Hash;output=(Get-FileHash (Join-Path $source ''trace/region_output.inc'')).Hash;')
$script=Set-OmnisSourceHook $script 'omnis inspect-region 실행파일.obc 함수' 'omnis build 원본 새파일.elf --rv64-virt [함수] [--uart-block 바이트수] [--stats]\nomnis build 원본 새파일.elf --rv64-virt (--task 함수 | --file-in 파일함수 | --disk-in 파일함수 | --uart-in 입력함수 | --uart-out 출력함수 | --uart-io 입출력함수) ... [--slice-us 마이크로초] [--list-reserve 칸수] [--trace-switches] [--stats]\nomnis inspect-region 실행파일.obc 함수'
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'virtOptions=(Get-FileHash (Join-Path $source ''targets/virt/options.inc'')).Hash;virtTasks=(Get-FileHash (Join-Path $source ''targets/virt/tasks.inc'')).Hash;virtChannelIR=(Get-FileHash (Join-Path $source ''targets/virt/channel_ir.inc'')).Hash;virtChannels=(Get-FileHash (Join-Path $source ''targets/virt/channels.inc'')).Hash;virtRecords=(Get-FileHash (Join-Path $source ''targets/virt/records.inc'')).Hash;virtRecordFrames=(Get-FileHash (Join-Path $source ''targets/virt/record_frames.inc'')).Hash;virtRecordBits=(Get-FileHash (Join-Path $source ''targets/virt/record_bits.inc'')).Hash;virtRecordTransfer=(Get-FileHash (Join-Path $source ''targets/virt/record_transfer.inc'')).Hash;virtFile=(Get-FileHash (Join-Path $source ''targets/virt/file.inc'')).Hash;virtDisk=(Get-FileHash (Join-Path $source ''targets/virt/disk.inc'')).Hash;virtListIR=(Get-FileHash (Join-Path $source ''targets/virt/list_ir.inc'')).Hash;virtListCode=(Get-FileHash (Join-Path $source ''targets/virt/list_code.inc'')).Hash;virtListMemory=(Get-FileHash (Join-Path $source ''targets/virt/list_memory.inc'')).Hash;virtListReserve=(Get-FileHash (Join-Path $source ''targets/virt/list_reserve.inc'')).Hash;virtListScan=(Get-FileHash (Join-Path $source ''targets/virt/list_scan.inc'')).Hash;virtLists=(Get-FileHash (Join-Path $source ''targets/virt/lists.inc'')).Hash;virtOutput=(Get-FileHash (Join-Path $source ''targets/virt/output.inc'')).Hash;virtInput=(Get-FileHash (Join-Path $source ''targets/virt/input.inc'')).Hash;virtHistory=(Get-FileHash (Join-Path $source ''targets/virt/history.inc'')).Hash;virtIssues=(Get-FileHash (Join-Path $source ''targets/virt/issues.inc'')).Hash;virtScopes=(Get-FileHash (Join-Path $source ''targets/virt/scopes.inc'')).Hash;virtTickets=(Get-FileHash (Join-Path $source ''targets/virt/tickets.inc'')).Hash;virtRoots=(Get-FileHash (Join-Path $source ''targets/virt/roots.inc'')).Hash;virtReuse=(Get-FileHash (Join-Path $source ''targets/virt/reuse.inc'')).Hash;')
$script=Set-OmnisSourceHook $script "format='omnis-trace-build/1';" ("format='omnis-trace-build/1';"+'virtBoot=(Get-FileHash (Join-Path $source ''targets/virt/boot.inc'')).Hash;virtBuild=(Get-FileHash (Join-Path $source ''targets/virt/build.inc'')).Hash;')
if ($RegionFaultTests) {
    # Compile a separate fault-injection binary using exactly the same inputs
    # except for the test wrapper of the prepared frame entry.
    $where='if ($LASTEXITCODE) {throw "E_COMPILE $name"}'
    $line=@($script.Split([char]10) | Where-Object { $_.TrimStart().StartsWith('& $ZigPath @flags ') })
    if ($line.Count -ne 1) { throw 'E_REGION_TEST_COMMAND' }
    $test=Set-OmnisSourceHook $line[0] '"-I$stage"' '"-I$faults" "-I$stage"'
    $test=Set-OmnisSourceHook $test '-o $exe' '-o (Join-Path $dest ''region-faults.exe'')'
    $script=Set-OmnisSourceHook $script $where ($where+[char]10+'        if ($name -eq ''second'') {
            $faults=Join-Path $omnisProjectRoot ''tests/region-faults''
    '+$test+'
            if ($LASTEXITCODE) { throw "E_REGION_TEST_COMPILE" }
        }')
}
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
