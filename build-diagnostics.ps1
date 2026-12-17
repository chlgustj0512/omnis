#requires -Version 7.0
[CmdletBinding()]
param([string]$Destination, [string]$Prepared,
    [string]$ZigPath = (Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
if (!$Destination) { $Destination=Join-Path $PSScriptRoot ('build/diagnostics/'+[guid]::NewGuid().ToString('N')) }
$dest=[IO.Path]::GetFullPath($Destination,$PWD.Path)
if (Test-Path -LiteralPath $dest) {throw 'E_BUILD_EXISTS 새 출력 폴더를 지정하세요.'}
$null=New-Item -ItemType Directory -Path $dest
if (!$Prepared) {
    $Prepared=Join-Path $dest 'base'
    $null=& (Join-Path $PSScriptRoot 'build-pages.ps1') -Destination $Prepared -ZigPath $ZigPath
}
$source=Join-Path $PSScriptRoot 'src'
$base=(Get-Item -LiteralPath $Prepared).FullName
$meta=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $base 'rebuild.json') | ConvertFrom-Json -AsHashtable
$hash='F9EB69961A49974F0F5840BF08B7C622122A3A0EBFDCAFA78BE1467CB20A00AD'
$entry='#include "doctor.inc"'
$checked='    if(checked>=0) return checked;'
$front=$entry+[char]10+'#include "scalar.inc"'+[char]10+'#include "revision.inc"'+[char]10+'#include "compare.inc"'+[char]10+'#include "examples.inc"'+[char]10+'#include "roles.inc"'+[char]10+'#include "diagnostic.inc"'
$dispatch=$checked+[char]10+'    int diag=diagnostic_command(argc,argv); if(diag>=0) return diag;'+[char]10+'    int roles=roles_command(argc,argv); if(roles>=0) return roles;'+[char]10+'    int examples=examples_command(argc,argv); if(examples>=0) return examples;'+[char]10+'    int compared=compare_command(argc,argv); if(compared>=0) return compared;'+[char]10+'    int revisionStatus=revision_command(argc,argv); if(revisionStatus>=0) return revisionStatus;'+[char]10+'    int scalarStatus=scalar_command(argc,argv); if(scalarStatus>=0) return scalarStatus;'
# Compile the very same checker and planner with optional cursor markers.
# The two inputs are pinned by the preceding release. No edits to frozen sources.
function Add-OmnisMarker([string]$Text,[string]$Search,[string]$Replacement) {
    if ($Text.IndexOf($Search,[StringComparison]::Ordinal) -lt 0 -or
        $Text.IndexOf($Search,[StringComparison]::Ordinal) -ne $Text.LastIndexOf($Search,[StringComparison]::Ordinal)) {
        throw "E_DIAGNOSTIC_MARKER $Search"
    }
    $Text.Replace($Search,$Replacement)
}
function Write-OmnisDiagnosticHeaders([string]$Stage) {
    $argFile=Join-Path $source 'bootstrap/lower/argument_edits.inc'
    $scalarFile=Join-Path $source 'values/scalar.inc'
    if ((Get-FileHash -LiteralPath $argFile).Hash -cne '60363D39EFFB1DC0FFCA6E37340FE69108C35B257A7EC227B0E8A6EC0A70E373' -or
        (Get-FileHash -LiteralPath $scalarFile).Hash -cne 'C5BDAA95E9C657A5D8CA372457A2FFCC2709EBB16844B6439E8EB52A2D6C7F25') {throw 'E_DIAGNOSTIC_BASE'}
    $a=[IO.File]::ReadAllText($argFile)
    $a=Add-OmnisMarker $a 'const char *kind=argument_kind(v,&original);' 'const char *kind=argument_kind(v,&original); diag_kind(kind);'
    $a=Add-OmnisMarker $a 'Number old=edit_integer(before),next=edit_integer(after);' 'diag_step("old","integer"); Number old=edit_integer(before); diag_step("new","integer"); Number next=edit_integer(after);'
    $a=Add-OmnisMarker $a 'int old=arg_boolean(before),next=arg_boolean(after);' 'diag_step("old","boolean"); int old=arg_boolean(before); diag_step("new","boolean"); int next=arg_boolean(after);'
    foreach ($p in @('DUPLICATE:site:duplicate','EXPRESSION:site:expression','TYPE:kind:type','STALE:old:stale','SAME:new:unchanged')) {
        $v=$p.Split(':')
        $label='case OM_ARG_'+$v[0]+':'
        $a=Add-OmnisMarker $a $label ($label+'diag_step("'+$v[1]+'","'+$v[2]+'"); ')
    }
    $s=[IO.File]::ReadAllText($scalarFile)
    $s=Add-OmnisMarker $s 'wchar_t **p=argv+first+5*i;' 'diag_new_item(i+1); wchar_t **p=argv+first+5*i;'
    $s=Add-OmnisMarker $s 'ScalarCursor cursor={.want=item_position(utf8(p[1]))};' 'diag_step("at","ordinal"); ScalarCursor cursor={.want=item_position(utf8(p[1]))}; diag_ordinal(cursor.want);'
    $s=Add-OmnisMarker $s 'const char *type=canonical(identifier(utf8(p[2])));' 'diag_step("kind","type"); const char *type=canonical(identifier(utf8(p[2])));'
    $s=Add-OmnisMarker $s 'if(equal(type,"text")) edits[i]' 'diag_new_item(0); if(equal(type,"text")) edits[i]'
    [IO.File]::WriteAllText((Join-Path $Stage 'argument_edits.inc'),('#define OM_DIAG_ARGUMENT_HOOKS 1'+[char]10+$a),[Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $Stage 'scalar.inc'),('#define OM_DIAG_SCALAR_HOOKS 1'+[char]10+$s),[Text.UTF8Encoding]::new($false))
}
$oldLocal=$env:ZIG_LOCAL_CACHE_DIR
$oldGlobal=$env:ZIG_GLOBAL_CACHE_DIR
try {
    $env:ZIG_GLOBAL_CACHE_DIR=Join-Path $PSScriptRoot '.tools/zig-cache/global'
    $env:ZIG_LOCAL_CACHE_DIR=Join-Path $PSScriptRoot '.tools/zig-cache/local'
    $flags=@('cc','-target','x86_64-windows-gnu','-mcpu=x86_64','-Wall','-Wextra','-Werror','-pedantic','-O2','-g0','-s','-std=c11')
    $headers=foreach ($part in 'values','pages','dense','rom','states','assembly','targets/current','bootstrap/portable','seed','bootstrap/lower','.') { '-I'+(Join-Path $source $part) }
    $units=foreach ($part in 'checker','checker_number','generator_number') { Join-Path $source "bootstrap/portable/$part.c" }
    $results=foreach ($name in 'first','second') {
        $work=Join-Path $base $name
        $stage=Join-Path $dest $name
        $null=New-Item -ItemType Directory -Path $stage
        foreach ($item in $meta.verified.Keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $work $item)).Hash -ne $meta.verified[$item]) {throw "E_INPUT $name $item"}
        }
        Write-OmnisDiagnosticHeaders $stage
        $original=Join-Path $work 'compiler.c'
        if ((Get-FileHash -LiteralPath $original).Hash -ne $hash) {throw 'E_HOST'}
        $text=[IO.File]::ReadAllText($original)
        if ($text.IndexOf($entry) -lt 0 -or $text.IndexOf($entry) -ne $text.LastIndexOf($entry)) {throw 'E_ENTRY'}
        if ($text.IndexOf($checked) -lt $text.IndexOf($entry) -or $text.IndexOf($checked) -ne $text.LastIndexOf($checked)) {throw 'E_DOCTOR'}
        $file=Join-Path $stage 'compiler.c'
        [IO.File]::WriteAllText($file,('#include "diagnostic_state.h"'+[char]10+$text.Replace($entry,$front).Replace($checked,$dispatch)),[Text.UTF8Encoding]::new($false))
        $scope=Join-Path $stage 'scope.obc'
        $null=& (Join-Path $work 'omnis.exe') build (Join-Path $source 'values/관찰범위.omni') $scope
        if ($LASTEXITCODE) {throw "E_SCOPE_BUILD $name"}
        $scopeHash=(Get-FileHash -LiteralPath $scope).Hash.ToLowerInvariant()
        if ($scopeHash -cne 'cf9af99de711907e511c53d21d3c57d33d343c2c8948bfef2c634e1b396763d4') {throw "E_SCOPE_RULE $name"}
        $bytes=[IO.File]::ReadAllBytes($scope)
        $header='#define OM_SCOPE_DIGEST "'+$scopeHash+'"'+[char]10+'static const unsigned char om_scope_program[] = {'+($bytes -join ',')+'};'+[char]10
        [IO.File]::WriteAllText((Join-Path $stage 'scope_rules.h'),$header,[Text.UTF8Encoding]::new($false))
        $exe=Join-Path $stage 'omnis.exe'
        & $ZigPath @flags "-I$stage" "-I$work" @headers '-DOMNIS_PORTABLE=1' $file @units (Join-Path $source 'targets/current/address_vm.c') (Join-Path $source 'seed/number.c') (Join-Path $work 'embedded.o') -municode -lnormaliz -lbcrypt -o $exe
        if ($LASTEXITCODE) {throw "E_COMPILE $name"}
        $doctor=& $exe doctor --json | ConvertFrom-Json
        if ($LASTEXITCODE -or !$doctor.ok -or $doctor.engine -cne 'omnis') {throw "E_ENGINE $name"}
        (Get-FileHash -LiteralPath $exe).Hash
    }
    if ($results.Count -ne 2 -or $results[0] -cne $results[1]) {throw 'E_REPRODUCE'}
    [IO.File]::Copy((Join-Path $dest 'second/omnis.exe'),(Join-Path $dest 'omnis.exe'),$false)
    $summary=[ordered]@{format='omnis-diagnostics-build/1';diagnostic=(Get-FileHash (Join-Path $source 'values/diagnostic.inc')).Hash;state=(Get-FileHash (Join-Path $source 'values/diagnostic_state.h')).Hash;roles=(Get-FileHash (Join-Path $source 'values/roles.inc')).Hash;examples=(Get-FileHash (Join-Path $source 'values/examples.inc')).Hash;scope=$scopeHash;comparison=(Get-FileHash (Join-Path $source 'values/compare.inc')).Hash;host=$meta.verified['omnis.exe'];compiler=$results;revision=(Get-FileHash (Join-Path $source 'values/revision.inc')).Hash;rule=(Get-FileHash (Join-Path $source 'values/scalar.inc')).Hash}
    $report=ConvertTo-Json -InputObject $summary
    [IO.File]::WriteAllText((Join-Path $dest 'rebuild.json'),$report,[Text.UTF8Encoding]::new($false))
    $report
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR=$oldGlobal
    $env:ZIG_LOCAL_CACHE_DIR=$oldLocal
}
