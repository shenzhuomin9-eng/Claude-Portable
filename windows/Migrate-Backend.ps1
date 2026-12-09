param(
 [string]$Name='Claude-Portable',
 [string]$InstallDirectory='',
 [switch]$NoStart
)
$ErrorActionPreference='Stop'
$packageRoot=Split-Path $PSScriptRoot -Parent
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid instance name'}

if(-not $InstallDirectory){
 $registration=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*' -ErrorAction SilentlyContinue | Where-Object DistributionName -eq $Name | Select-Object -First 1
 if($registration){$InstallDirectory=([string]$registration.BasePath -replace '^\\\\\?\\','').TrimEnd('\')}
}
if(-not $InstallDirectory){throw "未找到已安装的 $Name，请用 -InstallDirectory 指定安装目录。"}
$install=[IO.Path]::GetFullPath($InstallDirectory).TrimEnd('\')
$app=Join-Path $install 'app'
$manifest=Join-Path $app ('instances\'+$Name+'.json')
if(-not(Test-Path -LiteralPath $manifest -PathType Leaf)){throw '安装目录中找不到实例清单，已停止迁移。'}
$value=Get-Content -Raw -LiteralPath $manifest -Encoding UTF8|ConvertFrom-Json
if($value.schema -ne 1 -or $value.name -ne $Name){throw '实例清单不匹配，已停止迁移。'}

Write-Output '[1/6] 停止旧后台与专用窗口...'
$oldRunner=Join-Path $app 'windows\Runner.ps1'
if(Test-Path -LiteralPath $oldRunner){
 try{& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $oldRunner -Command stop -Name $Name 2>$null|Out-Null}catch{}
}
$appPrefix=$app.TrimEnd('\')+'\'
foreach($process in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue|Where-Object {$_.ExecutablePath -and ([string]$_.ExecutablePath).StartsWith($appPrefix,[StringComparison]::OrdinalIgnoreCase)})){
 if($process.ProcessId -eq $PID){continue}
 try{Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue}catch{}
}
Start-Sleep -Seconds 1

Write-Output '[2/6] 安装新的后台主管与显示组件...'
$windowsTarget=Join-Path $app 'windows'
$displayTarget=Join-Path $app 'display'
$runtimeTarget=Join-Path $app 'runtime'
$linuxTarget=Join-Path $app 'linux'
foreach($directory in @($windowsTarget,$displayTarget,$runtimeTarget,$linuxTarget)){New-Item -ItemType Directory -Force -Path $directory|Out-Null}
foreach($file in @('Runner.ps1','RegisterInstance.ps1','ConfigureProxy.ps1','InteropProbe.exe','InstanceSafety.ps1','ClaudePortableBackend.exe','Uninstall.ps1','UninstallCore.ps1','UninstallJob.ps1')){
 $source=Join-Path (Join-Path $packageRoot 'windows') $file
 if(Test-Path -LiteralPath $source -PathType Leaf){Copy-Item -Force $source (Join-Path $windowsTarget $file)}
}
foreach($legacy in @('Launcher.ps1','RemoteAccess.ps1','ClaudePortable.exe','Launch.vbs','Wizard.ps1')){
 $target=Join-Path $windowsTarget $legacy
 if(Test-Path -LiteralPath $target){Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue}
}
foreach($file in @('backend.js','local_server.js','control_server.js','pilot-input.js')){
 $source=Join-Path (Join-Path $packageRoot 'display') $file
 if(Test-Path -LiteralPath $source -PathType Leaf){Copy-Item -Force $source (Join-Path $displayTarget $file)}
}
foreach($directory in @('www','www-control')){
 $source=Join-Path (Join-Path $packageRoot 'display') $directory
 if(Test-Path -LiteralPath $source){Copy-Item -Recurse -Force $source $displayTarget}
}
$nodeSource=Join-Path $packageRoot 'runtime\node.exe'
if(Test-Path -LiteralPath $nodeSource){Copy-Item -Force $nodeSource (Join-Path $runtimeTarget 'node.exe')}
$linuxSource=Join-Path $packageRoot 'linux'
if(Test-Path -LiteralPath $linuxSource){
 Get-ChildItem -LiteralPath $linuxSource -File | Where-Object {$_.Extension -in @('.py','.sh')} | ForEach-Object {
  Copy-Item -Force $_.FullName (Join-Path $linuxTarget $_.Name)
 }
}
$lockSource=Join-Path $packageRoot 'components.lock.json'
if(Test-Path -LiteralPath $lockSource){Copy-Item -Force $lockSource (Join-Path $app 'components.lock.json')}
foreach($file in @('shortcut.ico','卸载工具.exe','一键修复卡死服务.exe','一键修复卡死服务(右键管理员运行).bat')){
 $source=Join-Path $packageRoot $file
 if(Test-Path -LiteralPath $source -PathType Leaf){Copy-Item -Force $source (Join-Path $install $file)}
}

Write-Output '[3/6] 重建控制端口、访问密码与快捷方式...'
$register=Join-Path $windowsTarget 'RegisterInstance.ps1'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $register -Name $Name
if($LASTEXITCODE){throw '重建后台入口失败。'}

Write-Output '[4/6] 校验后台控制台...'
$backendConfig=Join-Path $app ('instances\'+$Name+'-backend.json')
$controlPort=$null
if(Test-Path -LiteralPath $backendConfig){try{$controlPort=[int](Get-Content -Raw -LiteralPath $backendConfig -Encoding UTF8|ConvertFrom-Json).controlPort}catch{}}
if($controlPort){
 for($attempt=0;$attempt -lt 40;$attempt++){
  try{
   $health=Invoke-RestMethod -Uri ('http://127.0.0.1:'+$controlPort+'/healthz') -TimeoutSec 2 -ErrorAction Stop
   if($health.ok){break}
  }catch{}
  Start-Sleep -Milliseconds 500
 }
}

Write-Output '[5/6] 清理旧入口...'
foreach($old in @('Launcher.ps1','RemoteAccess.ps1','ClaudePortable.exe','Launch.vbs')){
 $target=Join-Path $windowsTarget $old
 if(Test-Path -LiteralPath $target){Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue}
}

Write-Output '[6/6] 完成'
Write-Output ('安装目录：'+$install)
if($controlPort){Write-Output ('控制台：http://127.0.0.1:'+$controlPort+'/')}
if(-not $NoStart){Write-Output '后台主管进程已由 RegisterInstance 启动；登录后将自动启动。'}
