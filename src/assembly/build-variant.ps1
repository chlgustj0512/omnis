#requires -Version 7.0
# Reproduce historical command sets with an ordinary, shared build driver.
# Neither the current compiler nor the bootstrap depends on these variants.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('values','revision','compare','examples','roles','diagnostics','stream','side','trace')]
    [string]$Variant,
    [string]$Destination, [string]$Prepared, [Parameter(Mandatory)][string]$ZigPath
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$root=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
# Releases are cumulative. Compile only the commands available in the chosen one.
$history='values','revision','compare','examples','roles','diagnostics','stream','side','trace'
$features=$history[0..[array]::IndexOf($history,$Variant.ToLowerInvariant())]
if (!$Destination) { $Destination=Join-Path $root ("build/$Variant/"+[guid]::NewGuid().ToString('N')) }
$dest=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (Test-Path -LiteralPath $dest) {throw 'E_BUILD_EXISTS 새 출력 폴더를 지정하세요.'}
$null=New-Item -ItemType Directory -Path $dest
if (!$Prepared) {
    $Prepared=Join-Path $dest 'base'
    $null=& (Join-Path $root 'build-pages.ps1') -Destination $Prepared -ZigPath $ZigPath
}
$source=Join-Path $root 'src'
$base=(Get-Item -LiteralPath $Prepared).FullName
$meta=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $base 'rebuild.json') | ConvertFrom-Json -AsHashtable

$rules=Import-PowerShellDataFile -LiteralPath (Join-Path $PSScriptRoot 'host.psd1')
# A new page build contributes data, never a host implementation.
$fromSource=$meta.verified.Contains('inputs.obc') -or $meta.verified.Contains('host-plan.json')
if ($fromSource -and ($meta.verified['inputs.obc'] -cne $rules.Plan -or
                      $meta.verified['host-plan.json'] -cne $rules.PagePlan)) { throw 'E_VARIANT_GENERATION' }
$direct=$fromSource -or $meta.verified['view.obc'] -eq $rules.Images['view.obc']
# An archived -I directory can shadow the direct backend even when
# the obsolete file is absent from the manifest. Check both generations
# before compiling either of them.
foreach ($image in $rules.Images.Keys) {
    if ($fromSource) {
        if ($meta.verified.Contains($image)) { throw 'E_VARIANT_GENERATION' }
    } elseif ($direct -ne ($meta.verified[$image] -eq $rules.Images[$image])) { throw 'E_VARIANT_GENERATION' }
}
if ($direct) {
    $obsolete='rv64.inc','rv_fixed.inc','stage/bootstrap/lower/expr_link.c'
    if ($fromSource) {
        $obsolete+='compiler.c','gates_front.inc','dense_main.c','stage/bootstrap/lower/standalone.inc',
                   'dense_probes.inc','views.json','denseviews.json','pageviews.json','view.obc','denseview.obc','pageview.obc'
    }
    foreach ($item in $obsolete) {
        if ($meta.verified.Contains($item) -or (Test-Path -LiteralPath (Join-Path $base "first/$item")) -or
            (Test-Path -LiteralPath (Join-Path $base "second/$item"))) { throw "E_VARIANT_SHADOW $item" }
    }
}
$current=$direct -or $meta.verified['view.obc'] -eq '95bfbe1792027a22dc9ca1a5579550f0244d1d155c8210ba989af2660639593e'
$hostHash=if ($current) {
    '3212fc482c61e709bab0dd929346a01b6cd612d81c953777252f46e233890f2c'
} else {
    'f9eb69961a49974f0f5840bf08b7c622122a3a0ebfdcafa78be1467cb20a00ad'
}
function Copy-VariantHeader([string]$Stage,[string]$File,[string]$Hash) {
    $path=Join-Path $source "compiler/$File"
    if ((Get-FileHash -LiteralPath $path).Hash -ne $Hash) {throw "E_VARIANT_INPUT $File"}
    [IO.File]::Copy($path,(Join-Path $Stage $File))
}
function Write-OmnisGroupRules([string]$Work,[string]$Stage) {
    $image=Join-Path $Stage '모으기.obc'
    $null=& (Join-Path $Work 'omnis.exe') build (Join-Path $source 'stdlib/groups/모으기.omni') $image
    if ($LASTEXITCODE) {throw 'E_GROUP_BUILD'}
    $hash=(Get-FileHash -LiteralPath $image).Hash.ToLowerInvariant()
    if ($hash -cne 'a3b76693558ceef5e6ca6bed53eb123cd3149face3050e0e80a939ec7fadde36') {throw 'E_GROUP_RULE'}
    $data=[IO.File]::ReadAllBytes($image)
    $header='#define OM_GROUPS_DIGEST "'+$hash+'"'+[char]10+'static const unsigned char om_groups_program[] = {'+($data -join ',')+'};'+[char]10
    [IO.File]::WriteAllText((Join-Path $Stage 'groups_data.h'),$header,[Text.UTF8Encoding]::new($false))
    return $hash
}

# Only pre-direct archives supply rewritten probe files adjacent to the
# old headers. Keep their exact five pins and never change the archive.
function Add-OmnisMarker([string]$Text,[string]$Search,[string]$Replacement) {
    if ($Text.IndexOf($Search,[StringComparison]::Ordinal) -lt 0 -or
        $Text.IndexOf($Search,[StringComparison]::Ordinal) -ne $Text.LastIndexOf($Search,[StringComparison]::Ordinal)) {
        throw "E_TRACE_MARKER $Search"
    }
    $Text.Replace($Search,$Replacement)
}
function Write-OmnisVisitHeaders([string]$Work,[string]$Stage) {
    # Place copies in the new generation only. These five files resolve
    # adjacent quoted headers before looking at include directories.
    $files=[ordered]@{
        'gates_front.inc'='b1379b1d557c71504340551ef2655bfed7c1f5324df83c6e43ae1fa650a38f10'
        'core_execute.inc'='44f4771e5dba85ff57d833926a6f2b8c6213b9b14cf033f1066e1d5814142571'
        'renew.inc'='4c3582852fab0023075cf596cda59826f15b8d3d21d77fef8a24e0c01b0693dc'
        'dense_project.inc'='c25617356d85cf0beadbdbf5c949cef4f141d2900cb22a5cfcfa9434e134fe3a'
        'dense_probes.inc'='0568eb6e2472c6eb2769b4aaeada01507e8fed7a4e1bf5602eafec2141acd169'
    }
    $encoding=[Text.UTF8Encoding]::new($false)
    $nl=[char]10
    foreach ($item in $files.GetEnumerator()) {
        $data=[IO.File]::ReadAllBytes((Join-Path $Work $item.Key))
        if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($data)) -ne $item.Value) {throw "E_TRACE_BASE $($item.Key)"}
        $s=$encoding.GetString($data)
        if ($item.Key -eq 'core_execute.inc') {
            $s='#include "visits.inc"'+$nl+$s
            $where='CoreInst *i=&f->code[pc++]; Type t=i->type;'
            $s=Add-OmnisMarker $s $where ($where+$nl+'        if(om_visits && om_visits->sample) om_visit_record(frame->fn,i);')
        }
        if ($item.Key -eq 'dense_probes.inc') {
            $where='Value answer=run_prepared_entry(fn,1,r->argc?args:NULL,r->argc?slots:NULL);'
            $s=Add-OmnisMarker $s $where ('om_visit_begin(k);'+$nl+'        '+$where+$nl+'        om_visit_end();')
        }
        [IO.File]::WriteAllText((Join-Path $Stage $item.Key),$s,$encoding)
    }
}
$oldLocal=$env:ZIG_LOCAL_CACHE_DIR
$oldGlobal=$env:ZIG_GLOBAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR=Join-Path $root '.tools/zig-cache/local'
    $flags=@('cc','-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0','-s','-std=c11')
    if ($fromSource) { $flags+='-DOMNIS_VARIANT_HOST=1','-DOMNIS_VERIFIED_HOST=1' }
    else { $flags+='-DOMNIS_ARCHIVED_HOST=1' }
    if (!$direct) { $flags+='-DOMNIS_ARCHIVED_LINK=1' }
    $flags+=foreach ($feature in $features) { '-DOMNIS_'+$feature.ToUpperInvariant()+'=1' }
    $parts=@(
        if ('trace' -in $features) { 'trace' }
        if ('side' -in $features) { 'stdlib/groups' }
        if ('stream' -in $features) { 'stream' }
        'values','pages','dense','rom','states','assembly','targets/current','bootstrap/portable','seed','bootstrap/lower','.'
    )
    $headers=foreach ($part in $parts) { '-I'+(Join-Path $source $part) }
    $adapters=Join-Path $PSScriptRoot 'variants'
    $file=Join-Path $adapters 'host.c'
    $units=foreach ($part in 'checker','checker_number','generator_number') { Join-Path $source "bootstrap/portable/$part.c" }
    $results=foreach ($name in 'first','second') {
        $work=Join-Path $base $name
        $stage=Join-Path $dest $name
        $null=New-Item -ItemType Directory -Path $stage
        foreach ($item in $meta.verified.Keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $work $item)).Hash -ne $meta.verified[$item]) {throw "E_INPUT $name $item"}
        }
        $options=@("-I$adapters","-I$stage")
        if ($fromSource) {
            # Keep the prepared directory out of the header search path.
            foreach ($header in 'component_ids.h','address_id.h','generated_fields.h','gate_words.h') {
                if (!$meta.verified.Contains($header)) { throw "E_INPUT $name $header" }
                [IO.File]::Copy((Join-Path $work $header),(Join-Path $stage $header))
            }
        } else {
            if ((Get-FileHash -LiteralPath (Join-Path $work 'compiler.c')).Hash -ne $hostHash) {throw 'E_HOST'}
            $options+="-I$work"
        }
        if ('diagnostics' -in $features) {
            Copy-VariantHeader $stage 'argument_edits.inc' '43de0897e67105275115b095b86ae854877682138a632e2778c06a2cf1e65e95'
            Copy-VariantHeader $stage 'scalar.inc' 'a2f1a41711252a8ffcec67b716bd2fc20a93f04ded4f175927a1098bcf0767ff'
        }
        if ('side' -in $features) { $groupDigest=Write-OmnisGroupRules $work $stage }
        if ('trace' -in $features) {
            Copy-VariantHeader $stage 'examples.inc' '7d28211dd1388a24eda71cf874f0323dd7013b2d98740deee50f6b0bb9ecfafa'
            if ($meta.verified.Contains('dense_probes.inc')) {
                Write-OmnisVisitHeaders $work $stage
                $options+='-DOMNIS_ARCHIVED_TRACE=1'
            }
        }
        if ('examples' -in $features) {
            $scope=Join-Path $stage 'scope.obc'
            $null=& (Join-Path $work 'omnis.exe') build (Join-Path $source 'values/관찰범위.omni') $scope
            if ($LASTEXITCODE) {throw "E_SCOPE_BUILD $name"}
            $scopeHash=(Get-FileHash -LiteralPath $scope).Hash.ToLowerInvariant()
            if ($scopeHash -cne 'cf9af99de711907e511c53d21d3c57d33d343c2c8948bfef2c634e1b396763d4') {throw "E_SCOPE_RULE $name"}
            $bytes=[IO.File]::ReadAllBytes($scope)
            $header='#define OM_SCOPE_DIGEST "'+$scopeHash+'"'+[char]10+'static const unsigned char om_scope_program[] = {'+($bytes -join ',')+'};'+[char]10
            [IO.File]::WriteAllText((Join-Path $stage 'scope_rules.h'),$header,[Text.UTF8Encoding]::new($false))
        }
        $exe=Join-Path $stage 'omnis.exe'
        & $ZigPath @flags @options @headers '-DOMNIS_PORTABLE=1' $file @units (Join-Path $source 'targets/current/address_vm.c') (Join-Path $source 'seed/number.c') (Join-Path $work 'embedded.o') -municode -lnormaliz -lbcrypt -o $exe
        if ($LASTEXITCODE) {throw "E_COMPILE $name"}
        $doctor=& $exe doctor --json | ConvertFrom-Json
        if ($LASTEXITCODE -or !$doctor.ok -or $doctor.engine -cne 'omnis') {throw "E_ENGINE $name"}
        (Get-FileHash -LiteralPath $exe).Hash
    }
    if ($results.Count -ne 2 -or $results[0] -cne $results[1]) {throw 'E_REPRODUCE'}
    [IO.File]::Copy((Join-Path $dest 'second/omnis.exe'),(Join-Path $dest 'omnis.exe'),$false)
    $label=if ($Variant -eq 'side') { 'group' } else { $Variant }
    $summary=[ordered]@{format="omnis-$label-build/1";host=$meta.verified['omnis.exe'];compiler=$results}
    $inputs=[ordered]@{
        values='rule:values/scalar.inc'
        revision='revision:values/revision.inc'
        compare='comparison:values/compare.inc'
        examples='examples:values/examples.inc'
        roles='roles:values/roles.inc'
        diagnostics='diagnostic:values/diagnostic.inc','state:values/diagnostic_state.h'
        stream='stream:stream/transform.inc','streamContract:stream/transform_contract.inc'
        side='groupHost:stdlib/groups/side.inc'
        trace='visits:trace/visits.inc','emit:trace/emit_visits.inc'
    }
    if ('diagnostics' -in $features) {
        $inputs['values']='rule:compiler/scalar.inc'
        $summary.arguments=(Get-FileHash (Join-Path $source 'compiler/argument_edits.inc')).Hash
    }
    if ('trace' -in $features) { $inputs.examples='examples:compiler/examples.inc' }
    foreach ($feature in $features) {
        foreach ($entry in $inputs[$feature]) {
            $key,$path=$entry.Split(':')
            $summary[$key]=(Get-FileHash -LiteralPath (Join-Path $source $path)).Hash
        }
    }
    if ('examples' -in $features) { $summary.scope=$scopeHash }
    if ('side' -in $features) { $summary.groups=$groupDigest }
    $summary.adapter=(Get-FileHash $file).Hash
    $summary.dispatch=(Get-FileHash (Join-Path $adapters 'doctor.inc')).Hash
    $report=ConvertTo-Json -InputObject $summary
    [IO.File]::WriteAllText((Join-Path $dest 'rebuild.json'),$report,[Text.UTF8Encoding]::new($false))
    $report
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR=$oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR=$oldLocal
}
