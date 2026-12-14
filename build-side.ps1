#requires -Version 7.3
[CmdletBinding()]
param([string]$Destination,[string]$Prepared,
    [string]$ZigPath=(Join-Path $PSScriptRoot '.tools/zig-x86_64-windows-0.17.0/zig.exe'))
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
# Reuse the frozen two-generation build, including its checker and scope pins.
# Only the exact byte string checked here can be used as a build template.
$omnisProjectRoot=$PSScriptRoot
$bytes=[IO.File]::ReadAllBytes((Join-Path $PSScriptRoot 'build-diagnostics.ps1'))
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne 'EE9390A4AA1BCD5F5AEC0A426D1EBBCDE137163A1229E673FCBEFD570C67F43A') {throw 'E_STREAM_BASE'}
$script=[Text.Encoding]::UTF8.GetString($bytes).Replace('$PSScriptRoot','$omnisProjectRoot').Replace('build/diagnostics/','build/side/')
$script=$script.Replace('#include "diagnostic.inc"''','#include "diagnostic.inc"''+[char]10+''#include "transform.inc"''')
$script=$script.Replace('int diag=diagnostic_command','int transformed=stream_command(argc,argv); if(transformed>=0) return transformed; int diag=diagnostic_command')
$script=$script.Replace("in 'values','pages'","in 'stream','values','pages'")
$script=$script.Replace("format='omnis-diagnostics-build/1';","format='omnis-stream-build/1';stream=(Get-FileHash (Join-Path "+'$source'+" 'stream/transform.inc')).Hash;")
function Write-OmnisGroupRules([string]$Work,[string]$Stage) {
    $baseFile=Join-Path $source 'values/examples.inc'
    $old=[IO.File]::ReadAllBytes($baseFile)
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($old)) -cne '5170DAE3B7A931DB99EC0AF31B783ECE0DFB3DC003C02D403634E9C5B5C03FB5') {throw 'E_GROUP_BASE'}
    $s=[Text.Encoding]::UTF8.GetString($old)
    $s=Add-OmnisMarker $s 'static int examples_command(' ('#include "side.inc"'+[char]10+'static int examples_command(')
    $from='int compare=argc>1&&!wcscmp(argv[1],L"compare-examples");'
    $to='int grouped=argc>1&&!wcscmp(argv[1],L"group-examples"); int compare=grouped||(argc>1&&!wcscmp(argv[1],L"compare-examples"));'
    $s=Add-OmnisMarker $s $from $to
    $s=Add-OmnisMarker $s 'puts("omnis compare-examples' ('puts("omnis group-examples 원본.ons 원판본 사본.ons 새판본 예시파일 예시지문 [--changed-entries 수]");'+[char]10+'            puts("omnis compare-examples')
    $s=Add-OmnisMarker $s ('    append(&out,"}");'+[char]10+'    if(pin) publish_bytes') ('    if(grouped) example_groups(&out,a,flags,entries,changed);'+[char]10+'    append(&out,"}");'+[char]10+'    if(pin) publish_bytes')
    [IO.File]::WriteAllText((Join-Path $Stage 'examples.inc'),$s,[Text.UTF8Encoding]::new($false))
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
$script=$script.Replace("in 'stream','values'","in 'stdlib/groups','stream','values'")
$script=$script.Replace('Write-OmnisDiagnosticHeaders $stage', 'Write-OmnisDiagnosticHeaders $stage; $groupDigest=Write-OmnisGroupRules $work $stage')
$script=$script.Replace("format='omnis-stream-build/1';","format='omnis-group-build/1';"+'groups=$groupDigest;groupHost=(Get-FileHash (Join-Path $source ''stdlib/groups/side.inc'')).Hash;')
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
