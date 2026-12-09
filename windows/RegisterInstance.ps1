param([Parameter(Mandatory=$true)][string]$Name)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'InstanceSafety.ps1')
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid instance name'}

$project=Split-Path $PSScriptRoot -Parent
$manifestPath=Join-Path $project ('instances\'+$Name+'.json')
if(-not(Test-Path -LiteralPath $manifestPath)){throw "Instance manifest not found: $manifestPath"}
$m=Get-Content -Raw -LiteralPath $manifestPath|ConvertFrom-Json
if($m.schema -ne 1 -or $m.name -ne $Name -or -not $m.configured){throw 'Complete instance configuration first'}

$installDir=[string]$m.directory
if(-not $installDir -or -not(Test-Path -LiteralPath $installDir)){$installDir=Join-Path $project ('instances\'+$Name)}
$appDir=Join-Path $installDir 'app'
$appWindows=Join-Path $appDir 'windows'
$appRuntime=Join-Path $appDir 'runtime'
$appDisplay=Join-Path $appDir 'display'
$appInstances=Join-Path $appDir 'instances'
$appLinux=Join-Path $appDir 'linux'
foreach($directory in @($appWindows,$appRuntime,$appDisplay,$appInstances,$appLinux)){New-Item -ItemType Directory -Force -Path $directory|Out-Null}

function Copy-FileIfNeeded([string]$Source,[string]$Destination){
 if(-not(Test-Path -LiteralPath $Source -PathType Leaf)){return}
 if([IO.Path]::GetFullPath($Source) -eq [IO.Path]::GetFullPath($Destination)){return}
 Copy-Item -Force $Source $Destination
}
function Copy-DirectoryIfNeeded([string]$Source,[string]$Destination){
 if(-not(Test-Path -LiteralPath $Source)){return}
 if([IO.Path]::GetFullPath($Source).TrimEnd('\') -eq [IO.Path]::GetFullPath($Destination).TrimEnd('\')){return}
 Copy-Item -Recurse -Force $Source $Destination
}
function New-RandomHex {
 $bytes=New-Object byte[] 32
 $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
 try{$rng.GetBytes($bytes)}finally{$rng.Dispose()}
 return (($bytes|ForEach-Object {$_.ToString('x2')}) -join '')
}
function Test-PortFree([int]$Port){
 try{
  $listener=New-Object Net.Sockets.TcpListener -ArgumentList ([Net.IPAddress]::Loopback),$Port
  $listener.Start();$listener.Stop();return $true
 }catch{return $false}
}
function Get-FreeControlPort {
 $used=New-Object 'System.Collections.Generic.HashSet[int]'
 $instanceRoot=Join-Path $project 'instances'
 foreach($file in Get-ChildItem -LiteralPath $instanceRoot -Filter '*.json' -File -ErrorAction SilentlyContinue){
  try{$value=Get-Content -Raw -LiteralPath $file.FullName -Encoding UTF8|ConvertFrom-Json;if($value.port){[void]$used.Add([int]$value.port)};if($value.controlPort){[void]$used.Add([int]$value.controlPort)}}catch{}
 }
 $listeners=@([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()|ForEach-Object {$_.Port})
 for($port=19776;$port -le 20775;$port++){
  if(-not $used.Contains($port) -and $port -notin $listeners){return $port}
 }
 throw 'No free control port in 19776..20775'
}
function Ensure-BackendConfig {
 $path=Join-Path $appInstances ($Name+'-backend.json')
 $value=$null
 if(Test-Path -LiteralPath $path){try{$value=Get-Content -Raw -LiteralPath $path -Encoding UTF8|ConvertFrom-Json}catch{}}
 if(-not $value -or $value.schema -ne 1){$value=[pscustomobject]@{schema=1;name=$Name}}
 if(-not $value.controlPort -or [int]$value.controlPort -lt 19776 -or [int]$value.controlPort -gt 20775 -or -not(Test-PortFree ([int]$value.controlPort))){
  $value|Add-Member -Force NoteProperty controlPort (Get-FreeControlPort)
 }
 if($null -eq $value.autoStartApp){$value|Add-Member -Force NoteProperty autoStartApp $true}
 if(-not $value.tunnel){$value|Add-Member -Force NoteProperty tunnel ([pscustomobject]@{enabled=$false;command='';args=@();cwd=''})}
 $value.schema=1;$value.name=$Name
 $value|Add-Member -Force NoteProperty updatedAt ((Get-Date).ToUniversalTime().ToString('o'))
 $value|ConvertTo-Json -Depth 8|Set-Content -LiteralPath $path -Encoding UTF8
 return $value
}
function Ensure-WebConfig {
 $path=Join-Path $appInstances ($Name+'-web.json')
 $value=$null
 if(Test-Path -LiteralPath $path){try{$value=Get-Content -Raw -LiteralPath $path -Encoding UTF8|ConvertFrom-Json}catch{}}
 if(-not $value -or $value.schema -ne 1){$value=[pscustomobject]@{schema=1;name=$Name}}
 if(-not $value.publicOrigin){$value|Add-Member -Force NoteProperty publicOrigin ('http://127.0.0.1:'+[int]$m.port)}
 if(-not $value.bindHost){$value|Add-Member -Force NoteProperty bindHost '127.0.0.1'}
 if(-not $value.mode){$value|Add-Member -Force NoteProperty mode 'local'}
 if(-not $value.accessToken -or ([string]$value.accessToken).Length -lt 16){$value|Add-Member -Force NoteProperty accessToken (New-RandomHex)}
 if(-not $value.localBootstrap -or ([string]$value.localBootstrap).Length -lt 16){$value|Add-Member -Force NoteProperty localBootstrap (New-RandomHex)}
 if(-not $value.sessionKey -or ([string]$value.sessionKey).Length -ne 64){$value|Add-Member -Force NoteProperty sessionKey (New-RandomHex)}
 $value|Add-Member -Force NoteProperty trustProxy $true
 $value.schema=1;$value.name=$Name
 $value|ConvertTo-Json -Depth 8|Set-Content -LiteralPath $path -Encoding UTF8
 return $value
}

# 1. 部署独立运行环境；旧的 WPF 控制中心和启动器不再复制
foreach($runtimeFile in @('Runner.ps1','ConfigureProxy.ps1','InteropProbe.exe','InstanceSafety.ps1','ClaudePortableBackend.exe')){
 Copy-FileIfNeeded (Join-Path $PSScriptRoot $runtimeFile) (Join-Path $appWindows $runtimeFile)
}
foreach($removalScript in @('Uninstall.ps1','UninstallCore.ps1','UninstallJob.ps1')){
 Copy-FileIfNeeded (Join-Path $PSScriptRoot $removalScript) (Join-Path $appWindows $removalScript)
}
foreach($legacy in @('Launcher.ps1','RemoteAccess.ps1','ClaudePortable.exe','Launch.vbs','Wizard.ps1')){
 $target=Join-Path $appWindows $legacy
 if(Test-Path -LiteralPath $target){Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue}
}

$nodeSrc=Join-Path $project 'runtime/node.exe'
Copy-FileIfNeeded $nodeSrc (Join-Path $appRuntime 'node.exe')
$displaySrc=Join-Path $project 'display'
if((Test-Path -LiteralPath $displaySrc) -and ([IO.Path]::GetFullPath($displaySrc).TrimEnd('\') -ne [IO.Path]::GetFullPath($appDisplay).TrimEnd('\'))){
 foreach($file in @('backend.js','local_server.js','control_server.js','pilot-input.js')){
  Copy-FileIfNeeded (Join-Path $displaySrc $file) (Join-Path $appDisplay $file)
 }
 Remove-Item -LiteralPath (Join-Path $appDisplay 'claude_dev_proxy.py') -Force -ErrorAction SilentlyContinue
 foreach($directory in @('www','www-control')){
  Copy-DirectoryIfNeeded (Join-Path $displaySrc $directory) $appDisplay
 }
}
$linuxSrc=Join-Path $project 'linux'
if(Test-Path -LiteralPath $linuxSrc){
 Get-ChildItem -LiteralPath $linuxSrc -File | Where-Object {$_.Extension -in @('.py','.sh')} | ForEach-Object {
  Copy-FileIfNeeded $_.FullName (Join-Path $appLinux $_.Name)
 }
 Remove-Item -LiteralPath (Join-Path $appLinux 'claude_dev_outbox.py') -Force -ErrorAction SilentlyContinue
}
$lockSrc=Join-Path $project 'components.lock.json'
Copy-FileIfNeeded $lockSrc (Join-Path $appDir 'components.lock.json')
$m.schema=1;$m.configured=$true
$m|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $appInstances ($Name+'.json')) -Encoding UTF8

$icoSrc=Join-Path $project 'shortcut.ico'
$targetIco=Join-Path $installDir 'shortcut.ico'
Copy-FileIfNeeded $icoSrc $targetIco
foreach($iconFile in @('window.ico','workspace.ico','workbench.ico')){
 Copy-FileIfNeeded (Join-Path $project $iconFile) (Join-Path $installDir $iconFile)
}
foreach($entryExe in @('卸载工具.exe','一键修复卡死服务.exe')){
 Copy-FileIfNeeded (Join-Path $project $entryExe) (Join-Path $installDir $entryExe)
}
Copy-FileIfNeeded (Join-Path $project '一键修复卡死服务(右键管理员运行).bat') (Join-Path $installDir '一键修复卡死服务(右键管理员运行).bat')

# 2. 后端配置、控制端口与显示认证
$existingBackendConfig=Join-Path $appInstances ($Name+'-backend.json')
if(Test-Path -LiteralPath $existingBackendConfig){
 try{
  $oldControlPort=[int](Get-Content -Raw -LiteralPath $existingBackendConfig -Encoding UTF8|ConvertFrom-Json).controlPort
  if($oldControlPort){Invoke-RestMethod -Uri ('http://127.0.0.1:'+$oldControlPort+'/api/backend/shutdown') -Method Post -Headers @{'X-CP-Control'='1'} -ContentType 'application/json' -Body '{}' -TimeoutSec 5 -ErrorAction Stop|Out-Null;Start-Sleep -Seconds 2}
 }catch{}
 $runningHost=Join-Path $appWindows 'ClaudePortableBackend.exe'
 $runningNode=Join-Path $appRuntime 'node.exe'
 foreach($running in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue|Where-Object {
  ($_.Name -eq 'ClaudePortableBackend.exe' -and $_.ExecutablePath -eq $runningHost) -or
  ($_.Name -eq 'node.exe' -and $_.ExecutablePath -eq $runningNode -and $_.CommandLine -like '*backend.js*')
 })){try{Stop-Process -Id $running.ProcessId -Force -ErrorAction SilentlyContinue}catch{}}
 if($oldControlPort){for($wait=0;$wait -lt 20 -and -not(Test-PortFree $oldControlPort);$wait++){Start-Sleep -Milliseconds 200}}
}
$backendConfig=Ensure-BackendConfig
$webConfig=Ensure-WebConfig

# 3. 桌面快捷方式（均带图标）
$desktop=[Environment]::GetFolderPath('Desktop')
$suffix=if($Name -eq 'Claude-Portable'){''}else{' - '+$Name}
# Do not overwrite an entry that belongs to another instance (for example the
# another instance may use the same plain shortcut names).
if($suffix -eq ''){
 $plainWindow=Join-Path $desktop 'Claude 窗口.lnk'
 if(Test-Path -LiteralPath $plainWindow){
  try{
   $existingArgs=(New-Object -ComObject WScript.Shell).CreateShortcut($plainWindow).Arguments
   if($existingArgs -and $existingArgs -notlike ('*127.0.0.1:'+[int]$m.port+'*')){$suffix=' - '+$Name}
  }catch{}
 }
}
foreach($label in @('Claude','Claude 控制台','Claude 运行中心')){
 $old=Join-Path $desktop ($label+$suffix+'.lnk')
 if(Test-Path -LiteralPath $old){Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue}
}
$edge=Join-Path ${env:ProgramFiles(x86)} 'Microsoft/Edge/Application/msedge.exe'
if(-not(Test-Path -LiteralPath $edge)){$edge=Join-Path $env:ProgramFiles 'Microsoft/Edge/Application/msedge.exe'}
if(-not(Test-Path -LiteralPath $edge)){$edge=$null}
$shell=New-Object -ComObject WScript.Shell
$edgeFlags=@('--no-first-run','--no-default-browser-check','--disable-extensions','--disable-translate','--disable-component-update','--no-restore-last-session','--disable-session-crashed-bubble','--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--disable-background-timer-throttling','--disable-features=CalculateNativeWinOcclusion,Translate,msEdgeComposeInlineStartWriting,msEdgeComposeInlineMiniMenu,msEdgeComposeInlineNewUX,msEdgeComposeInlineMonotoneWithTooltip,msEdgeComposeInlineRewriteKeyboardSelectionEntry,msEdgeComposeInlineRewriteMouseSelectionEntry,msEdgeWritingAssist,msEdgeInlineWritingAssistant,msEdgeInlineCompose,msEdgeHub,msEdgeSidebarV2,msEdgeFre,ComposeCopilot,msCompose,msEditor','--proxy-server=http://127.0.0.1:9','--proxy-bypass-list=127.0.0.1')
function New-BrowserShortcut([string]$Path,[string]$Url,[string]$Profile,[string]$Icon,[string]$Description){
 $link=$shell.CreateShortcut($Path)
 if($edge){
  $link.TargetPath=$edge
  $link.Arguments=(@(('--app="'+$Url+'"'),('--user-data-dir="'+$Profile+'"'))+$edgeFlags) -join ' '
  $link.WorkingDirectory=$appWindows
 }else{
  $link.TargetPath=$Url
 }
 $link.IconLocation=$Icon
 $link.Description=$Description
 $link.Save()
}
$displayUrl='http://127.0.0.1:'+[int]$m.port+'/index.html?path=/xpra&clipboard=false&sound=false&printing=false&file_transfer=false&keyboard=false&encoding=rgb24&remote_logging=false&reconnect=false&mode=claude&local='+[Uri]::EscapeDataString([string]$webConfig.localBootstrap)
$controlUrl='http://127.0.0.1:'+[int]$backendConfig.controlPort+'/'
$displayProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-edge')
$controlProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-control-edge')
New-Item -ItemType Directory -Force -Path $displayProfile|Out-Null
New-Item -ItemType Directory -Force -Path $controlProfile|Out-Null
$windowIco=Join-Path $installDir 'window.ico'
$workspaceIco=Join-Path $installDir 'workspace.ico'
$workbenchIco=Join-Path $installDir 'workbench.ico'
$displayIcon=if(Test-Path -LiteralPath $windowIco){$windowIco+',0'}elseif(Test-Path -LiteralPath $targetIco){$targetIco+',0'}else{''}
$workspaceIcon=if(Test-Path -LiteralPath $workspaceIco){$workspaceIco+',0'}else{$displayIcon}
$controlIcon=if(Test-Path -LiteralPath $workbenchIco){$workbenchIco+',0'}else{$displayIcon}
$displayShortcut=Join-Path $desktop ('Claude 窗口'+$suffix+'.lnk')
$controlShortcut=Join-Path $desktop ('Claude 工作台'+$suffix+'.lnk')
$workspaceShortcut=Join-Path $desktop ('Claude 工作空间'+$suffix+'.lnk')
New-BrowserShortcut $displayShortcut $displayUrl $displayProfile $displayIcon 'Claude 窗口'
New-BrowserShortcut $controlShortcut $controlUrl $controlProfile $controlIcon 'Claude 工作台'
$wsPath=if($m.workspacePath){[string]$m.workspacePath}else{Join-Path $installDir 'workspace'}
$wsPath=[IO.Path]::GetFullPath($wsPath)
New-Item -ItemType Directory -Force -Path $wsPath|Out-Null
$wsLink=$shell.CreateShortcut($workspaceShortcut)
$wsLink.TargetPath=$wsPath
$wsLink.WorkingDirectory=$wsPath
$wsLink.IconLocation=$workspaceIcon
$wsLink.Description='Claude 双向文件与工程工作空间'
$wsLink.Save()

# 4. 登录自启动：一个后台主管进程；移除旧入口任务
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskName='ClaudePortableBackend-'+$Name
foreach($oldTaskName in @('ClaudePortable-'+$Name,$taskName)){
 $existing=Get-ScheduledTask -TaskName $oldTaskName -ErrorAction SilentlyContinue
 if($existing){Unregister-ScheduledTask -TaskName $oldTaskName -Confirm:$false -ErrorAction SilentlyContinue}
}
$hostExe=Join-Path $appWindows 'ClaudePortableBackend.exe'
try{
 $action=New-ScheduledTaskAction -Execute $hostExe -Argument ('--instance "'+$Name+'"') -WorkingDirectory $appWindows
 $trigger=New-ScheduledTaskTrigger -AtLogOn -User $user
 $principal=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
 $settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
 Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -ErrorAction SilentlyContinue | Out-Null
}catch{}

$record=Join-Path $project ('instances\'+$Name+'-integration.json')
$recordApp=Join-Path $appInstances ($Name+'-integration.json')
$info=[ordered]@{schema=1;name=$Name;task=$taskName;installDir=$installDir;appDir=$appDir;backendHost=$hostExe;controlPort=[int]$backendConfig.controlPort;displayShortcut=$displayShortcut;controlShortcut=$controlShortcut;workspaceShortcut=$workspaceShortcut}
$info|ConvertTo-Json|Set-Content -LiteralPath $record -Encoding UTF8
$info|ConvertTo-Json|Set-Content -LiteralPath $recordApp -Encoding UTF8

# 5. 立即启动后台主管进程（重复启动由互斥锁拒绝）
if(Test-Path -LiteralPath $hostExe){
 Start-Process -FilePath $hostExe -ArgumentList @('--instance',$Name) -WindowStyle Hidden | Out-Null
}

Write-Output "桌面入口已生成：$displayShortcut"
Write-Output "控制台入口已生成：$controlShortcut"
Write-Output "工作空间入口已生成：$workspaceShortcut"
Write-Output "后台主管进程与登录自启动任务已配置：$taskName"
