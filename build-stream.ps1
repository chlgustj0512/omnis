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
$script=[Text.Encoding]::UTF8.GetString($bytes).Replace('$PSScriptRoot','$omnisProjectRoot').Replace('build/diagnostics/','build/stream/')
$script=$script.Replace('#include "diagnostic.inc"''','#include "diagnostic.inc"''+[char]10+''#include "transform.inc"''')
$script=$script.Replace('int diag=diagnostic_command','int transformed=stream_command(argc,argv); if(transformed>=0) return transformed; int diag=diagnostic_command')
$script=$script.Replace("in 'values','pages'","in 'stream','values','pages'")
$script=$script.Replace("format='omnis-diagnostics-build/1';","format='omnis-stream-build/1';stream=(Get-FileHash (Join-Path "+'$source'+" 'stream/transform.inc')).Hash;")
& ([scriptblock]::Create($script)) -Destination $Destination -Prepared $Prepared -ZigPath $ZigPath
