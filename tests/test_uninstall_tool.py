import base64
import json
import os
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.name == 'nt', 'Windows uninstall engine')
class UninstallTool(unittest.TestCase):
    def run_case(self, mode):
        helper = str(ROOT / 'windows' / 'UninstallCore.ps1').replace("'", "''")
        script = r"""
$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new();$OutputEncoding=[Console]::OutputEncoding
. '__HELPER__'
$testRoot=Join-Path $env:TEMP ('cp-remove-test-'+[guid]::NewGuid().ToString('N'))
$directory=Join-Path $testRoot 'installation';$app=Join-Path $directory 'app';$records=Join-Path $testRoot 'records';$protected=Join-Path $testRoot 'protected';$outside=Join-Path $testRoot 'outside'
$Name='Claude-Portable-Test-'+[guid]::NewGuid().ToString('N')
$workspace=Join-Path $directory 'workspace'
if('__MODE__' -eq 'nested'){$workspace=Join-Path $app 'userdata'}
if('__MODE__' -eq 'appworkspace'){$workspace=$app}
$script:Calls=New-Object Collections.Generic.List[string]
$script:FakeRegistrations=@([pscustomobject]@{DistributionName='Claude-Dev';BasePath=$protected})
if('__MODE__' -notin @('unknown','orphan')){$script:FakeRegistrations+=[pscustomobject]@{DistributionName=$Name;BasePath=$directory}}
function GetPortableRemovalRegistrations {$script:FakeRegistrations}
function GetPortableRemovalProcessList {@()}
function Get-ScheduledTask {}
function InvokePortableRemovalNative([string[]]$Arguments,[int]$TimeoutMs){
 $script:Calls.Add(($Arguments -join ' '))
 if('__MODE__' -eq 'timeout'){return [pscustomobject]@{TimedOut=$true;ExitCode=-1}}
 if($Arguments[0] -eq '--unregister' -and '__MODE__' -ne 'failed'){$script:FakeRegistrations=@($script:FakeRegistrations | Where-Object DistributionName -ne $Name)}
 return [pscustomobject]@{TimedOut=$false;ExitCode=if('__MODE__' -eq 'failed'){1}else{0}}
}
try{
 New-Item -ItemType Directory -Path (Join-Path $app 'instances'),$workspace,$records,$protected,$outside -Force | Out-Null
 [IO.File]::WriteAllText((Join-Path $workspace 'keep.txt'),'workspace-data')
 [IO.File]::WriteAllText((Join-Path $app 'program.bin'),'runtime')
 [IO.File]::WriteAllText((Join-Path $directory 'ext4.vhdx'),'fake-disk')
 [IO.File]::WriteAllText((Join-Path $outside 'outside.txt'),'outside-data')
 [IO.File]::WriteAllText((Join-Path $protected 'keep.txt'),'protected-data')
 $m=@{schema=1;name=$Name;directory=$directory;workspacePath=$workspace}|ConvertTo-Json
 if('__MODE__' -ne 'unknown'){
  [IO.File]::WriteAllText((Join-Path $records ($Name+'.json')),$m)
  [IO.File]::WriteAllText((Join-Path $app ('instances\'+$Name+'.json')),$m)
 }
 if('__MODE__' -eq 'junction'){New-Item -ItemType Junction -Path (Join-Path $app 'linked') -Target $outside | Out-Null}
 if('__MODE__' -eq 'shared'){$script:FakeRegistrations+=[pscustomobject]@{DistributionName='Claude-Portable-Other';BasePath=$directory}}
 $failed=$false
 try{
  $requestedName=if('__MODE__' -eq 'devname'){'Claude-Dev'}else{$Name}
  $requestedDir=if('__MODE__' -eq 'devpath'){$protected}else{$directory}
  $plan=GetPortableRemovalPlan -Name $requestedName -Directory $requestedDir -RecordRoots @($records)
  InvokePortableRemovalPlan $plan | Out-Null
 }catch{$failed=$true}
 [pscustomobject]@{failed=$failed;workspacePreserved=(Test-Path -LiteralPath (Join-Path $workspace 'keep.txt'));runtimePresent=(Test-Path -LiteralPath (Join-Path $app 'program.bin'));diskPresent=(Test-Path -LiteralPath (Join-Path $directory 'ext4.vhdx'));metadataPresent=(Test-Path -LiteralPath (Join-Path $records ($Name+'.json')));workspaceMetadata=(Test-Path -LiteralPath (Join-Path $app ('instances\'+$Name+'.json')));outsidePreserved=(Test-Path -LiteralPath (Join-Path $outside 'outside.txt'));protectedPreserved=(Test-Path -LiteralPath (Join-Path $protected 'keep.txt'));calls=@($script:Calls.ToArray())}|ConvertTo-Json -Compress
}finally{
 $path=[IO.Path]::GetFullPath($testRoot);$prefix=[IO.Path]::GetFullPath($env:TEMP).TrimEnd('\')+'\cp-remove-test-'
 if(-not $path.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)){throw 'Unexpected test directory'}
 $link=Join-Path $app 'linked';if(Test-Path -LiteralPath $link){[IO.Directory]::Delete($link)}
 if(Test-Path -LiteralPath $path){Remove-Item -LiteralPath $path -Recurse -Force}
}
"""
        script = script.replace('__HELPER__', helper).replace('__MODE__', mode)
        encoded = base64.b64encode(script.encode('utf-16-le')).decode()
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded],
                                capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_removes_broken_installation_without_guest_code(self):
        state = self.run_case('normal')
        self.assertFalse(state['failed'])
        self.assertFalse(state['runtimePresent'])
        self.assertFalse(state['diskPresent'])
        self.assertFalse(state['metadataPresent'])
        self.assertTrue(state['workspacePreserved'])
        self.assertEqual(len(state['calls']), 2)
        self.assertTrue(all('--exec' not in call for call in state['calls']))

    def test_failed_unregister_preserves_disk_runtime_and_records(self):
        state = self.run_case('failed')
        self.assertTrue(state['failed'])
        for key in ('workspacePreserved', 'runtimePresent', 'diskPresent', 'metadataPresent'):
            self.assertTrue(state[key], key)

    def test_timeout_does_not_continue_to_unregister_or_delete(self):
        state = self.run_case('timeout')
        self.assertTrue(state['failed'])
        self.assertEqual(len(state['calls']), 1)
        self.assertTrue(state['diskPresent'])
        self.assertTrue(state['metadataPresent'])

    def test_nested_workspace_survives_runtime_cleanup(self):
        state = self.run_case('nested')
        self.assertFalse(state['failed'])
        self.assertTrue(state['workspacePreserved'])
        self.assertFalse(state['runtimePresent'])

    def test_workspace_covering_app_keeps_its_metadata(self):
        state = self.run_case('appworkspace')
        self.assertFalse(state['failed'])
        self.assertTrue(state['workspacePreserved'])
        self.assertTrue(state['workspaceMetadata'])

    def test_junction_is_removed_without_deleting_its_target(self):
        state = self.run_case('junction')
        self.assertFalse(state['failed'])
        self.assertTrue(state['outsidePreserved'])
        self.assertFalse(state['runtimePresent'])

    def test_protected_names_paths_and_reused_directories_are_blocked(self):
        for mode in ('devname', 'devpath', 'shared', 'unknown'):
            with self.subTest(mode=mode):
                state = self.run_case(mode)
                self.assertTrue(state['failed'])
                self.assertEqual(state['calls'], [])
                self.assertTrue(state['protectedPreserved'])
                self.assertTrue(state['runtimePresent'])

    def test_verified_orphan_can_be_cleaned_without_native_commands(self):
        state = self.run_case('orphan')
        self.assertFalse(state['failed'])
        self.assertEqual(state['calls'], [])
        self.assertFalse(state['runtimePresent'])
        self.assertTrue(state['workspacePreserved'])
