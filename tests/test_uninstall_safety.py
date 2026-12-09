import base64
import json
import os
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt', 'Windows uninstall entry point')
class UninstallSafety(unittest.TestCase):
    def run_case(self, mode):
        runner = (ROOT / 'windows' / 'Runner.ps1').read_text(encoding='utf-8-sig')
        begin = runner.index(" 'uninstall' {") + len(" 'uninstall' {")
        end = runner.index("\n default {", begin)
        body = runner[begin:end].rstrip()
        if not body.endswith('}'):
            raise AssertionError('Uninstall block boundary changed')
        encoded_body = base64.b64encode(body[:-1].encode('utf-8')).decode()
        helper = str(ROOT / 'windows' / 'InstanceSafety.ps1').replace("'", "''")
        script = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
. '__HELPER__'
$testRoot=Join-Path $env:TEMP ('cp-uninstall-test-'+[guid]::NewGuid().ToString('N'))
$directory=Join-Path $testRoot 'installation'
$app=Join-Path $directory 'app'
$InstanceRoot=Join-Path $testRoot 'metadata'
$Name='Claude-Portable-Test-Audit-'+[guid]::NewGuid().ToString('N')
$ManifestPath=Join-Path $InstanceRoot ($Name+'.json')
$DeleteData=$true
$workspace=Join-Path $directory 'workspace'
if('__MODE__' -eq 'nested'){$workspace=Join-Path $app 'userdata'}
$script:UnregisterCalls=0
function Linux {}
function StopHostProcesses {}
function Get-ScheduledTask {}
function Manifest {return $script:FakeManifest}
function GetRegistrations {
 if('__MODE__' -eq 'failed'){
  [pscustomobject]@{DistributionName=$Name;BasePath=$directory}
 }
}
function wsl.exe {
 $script:UnregisterCalls++
 $global:LASTEXITCODE=1
}
try{
 New-Item -ItemType Directory -Force -Path (Join-Path $app 'instances'),$InstanceRoot,$workspace | Out-Null
 [IO.File]::WriteAllText((Join-Path $app ('instances/'+$Name+'.json')),'{}')
 [IO.File]::WriteAllText($ManifestPath,'{}')
 $sentinel=Join-Path $workspace 'keep.txt'
 [IO.File]::WriteAllText($sentinel,'user-file')
 $script:FakeManifest=[pscustomobject]@{directory=$directory;workspacePath=$workspace}
 $body=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__BODY__'))
 $failed=$false
 try{& ([scriptblock]::Create($body)) | Out-Null}catch{$failed=$true}
 [pscustomobject]@{
  failed=$failed
  workspacePreserved=(Test-Path -LiteralPath $sentinel)
  runtimePresent=(Test-Path -LiteralPath $app)
  manifestPresent=(Test-Path -LiteralPath $ManifestPath)
  unregisterCalls=$script:UnregisterCalls
 } | ConvertTo-Json -Compress
}finally{
 $resolved=[IO.Path]::GetFullPath($testRoot)
 $tempPrefix=[IO.Path]::GetFullPath($env:TEMP).TrimEnd('\')+'\'
 if(-not $resolved.StartsWith($tempPrefix,[StringComparison]::OrdinalIgnoreCase)){throw 'Unexpected test cleanup path'}
 if(Test-Path -LiteralPath $resolved){Remove-Item -LiteralPath $resolved -Recurse -Force}
}
"""
        script = script.replace('__HELPER__', helper).replace('__MODE__', mode).replace('__BODY__', encoded_body)
        executable = str(pathlib.Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
        result = subprocess.run([executable, '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                 '-EncodedCommand', base64.b64encode(script.encode('utf-16le')).decode()],
                                capture_output=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_completed_uninstall_preserves_workspace(self):
        result = self.run_case('completed')
        self.assertFalse(result['failed'])
        self.assertTrue(result['workspacePreserved'])
        self.assertFalse(result['runtimePresent'])
        self.assertFalse(result['manifestPresent'])
        self.assertEqual(result['unregisterCalls'], 0)

    def test_failed_unregister_preserves_runtime_and_records(self):
        result = self.run_case('failed')
        self.assertTrue(result['failed'])
        self.assertTrue(result['workspacePreserved'])
        self.assertTrue(result['runtimePresent'])
        self.assertTrue(result['manifestPresent'])
        self.assertEqual(result['unregisterCalls'], 1)

    def test_legacy_workspace_inside_runtime_blocks_deletion(self):
        result = self.run_case('nested')
        self.assertTrue(result['failed'])
        self.assertTrue(result['workspacePreserved'])
        self.assertTrue(result['runtimePresent'])
        self.assertTrue(result['manifestPresent'])
        self.assertEqual(result['unregisterCalls'], 0)
