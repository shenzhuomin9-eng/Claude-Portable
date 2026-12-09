# Independent uninstall logic. Never runs guest code or restarts shared services.
. (Join-Path $PSScriptRoot 'InstanceSafety.ps1')
$script:PortableRemovalProjectRoot=Split-Path $PSScriptRoot -Parent
function AssertPortableRemovalName([string]$Name){
 if($Name -notmatch '^Claude-Portable(?:-[A-Za-z0-9-]+)?$'){throw '此安装不属于可管理范围，已停止操作。'}
}
function GetPortableRemovalRegistrations {
 $base='HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
 if(Test-Path -LiteralPath $base){foreach($item in Get-ChildItem -LiteralPath $base){Get-ItemProperty -LiteralPath $item.PSPath}}
}
function NormalizePortableRemovalPath([string]$Path){
 if($Path.StartsWith('\\?\')){$Path=$Path.Substring(4)}
 return GetSafeDirectory $Path
}
function TestPortableRemovalOverlap([string]$First,[string]$Second){
 $a=[IO.Path]::GetFullPath($First).TrimEnd('\');$b=[IO.Path]::GetFullPath($Second).TrimEnd('\')
 return ($a -eq $b -or $a.StartsWith($b+'\',[StringComparison]::OrdinalIgnoreCase) -or $b.StartsWith($a+'\',[StringComparison]::OrdinalIgnoreCase))
}
function AssertPortableRemovalDirectory([string]$Path){
 $full=NormalizePortableRemovalPath $Path
 $protected=@($env:SystemRoot,$env:ProgramFiles,${env:ProgramFiles(x86)},$env:ProgramData,$env:USERPROFILE)
 foreach($root in $protected | Where-Object {$_}){
  $root=[IO.Path]::GetFullPath($root).TrimEnd('\')
  if($full -eq $root -or $root.StartsWith($full+'\',[StringComparison]::OrdinalIgnoreCase)){throw '不能自动清理系统或用户主目录。'}
  if($root -eq $env:SystemRoot -and $full.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){throw '不能自动清理系统目录。'}
 }
 if($script:PortableRemovalProjectRoot -and ((Test-Path -LiteralPath (Join-Path $script:PortableRemovalProjectRoot 'AGENTS.md')) -or (Test-Path -LiteralPath (Join-Path $script:PortableRemovalProjectRoot 'artifacts\claude-portable-base.wsl')))){
  $project=[IO.Path]::GetFullPath($script:PortableRemovalProjectRoot).TrimEnd('\')
  if($full -eq $project -or $project.StartsWith($full+'\',[StringComparison]::OrdinalIgnoreCase)){throw '项目与安装包目录已保护，不能作为安装目录清理。'}
 }
 $private=Join-Path $env:LOCALAPPDATA 'ClaudePortable'
 foreach($name in @('authorization-admin','authorization-tools','license-manager')){
  if(TestPortableRemovalOverlap $full (Join-Path $private $name)){throw '此目录包含管理数据，不能作为安装目录删除。'}
 }
 foreach($entry in @(GetPortableRemovalRegistrations | Where-Object {$_.DistributionName -eq 'Claude-Dev'})){
  $dev=([string]$entry.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
  if(TestPortableRemovalOverlap $full $dev){throw 'Claude-Dev 的目录已保护，不能操作。'}
 }
 return $full
}
function ReadPortableRemovalManifest([string]$Path,[string]$Name,[string]$Directory){
 if(-not(Test-Path -LiteralPath $Path -PathType Leaf)){return $null}
 try{
  $value=Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
  if($value.schema -eq 1 -and $value.name -eq $Name -and [IO.Path]::GetFullPath([string]$value.directory).TrimEnd('\') -eq $Directory){return $value}
 }catch{}
 return $null
}
function GetPortableRemovalPlan([string]$Name,[string]$Directory,[string]$Kind='Installation',[string[]]$RecordRoots=@()){
 AssertPortableRemovalName $Name
 $profile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Name+'-edge')
 if($Kind -eq 'Profile'){
  if(@(GetPortableRemovalRegistrations | Where-Object DistributionName -eq $Name).Count){throw '此环境仍已安装，请通过安装项卸载。'}
  $null=AssertPortableRemovalDirectory $profile
  foreach($other in @(GetPortableRemovalRegistrations)){
   $otherPath=([string]$other.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
   if($otherPath -and (TestPortableRemovalOverlap $profile $otherPath)){throw '此目录仍由其他安装使用，不能清理。'}
  }
  return [pscustomobject]@{Name=$Name;Kind='Profile';Directory=$profile;Profile=$profile;Registered=$false;Manifest=$null;Workspace='';TrustedApp=$false;RecordRoots=@()}
 }
 $directory=AssertPortableRemovalDirectory $Directory
 foreach($other in @(GetPortableRemovalRegistrations | Where-Object {$_.DistributionName -ne $Name})){
  $otherPath=([string]$other.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
  if($otherPath -and (TestPortableRemovalOverlap $directory $otherPath)){throw '此目录仍由其他安装使用，不能清理。'}
 }
 $registered=@(GetPortableRemovalRegistrations | Where-Object DistributionName -eq $Name)
 if($registered.Count -gt 1){throw '安装记录不唯一，已停止操作。'}
 if($registered.Count -eq 1 -and (NormalizePortableRemovalPath ([string]$registered[0].BasePath)) -ne $directory){throw '安装位置已经变化，请刷新后重新选择。'}
 $manifest=ReadPortableRemovalManifest (Join-Path $directory ('app\instances\'+$Name+'.json')) $Name $directory
 if(-not $manifest){foreach($recordRoot in $RecordRoots){$manifest=ReadPortableRemovalManifest (Join-Path $recordRoot ($Name+'.json')) $Name $directory;if($manifest){break}}}
 if(-not $registered.Count -and -not $manifest){throw '未找到可以核对的安装记录，已保留目录。'}
 $workspace=if($manifest -and $manifest.workspacePath){[IO.Path]::GetFullPath([string]$manifest.workspacePath).TrimEnd('\')}else{Join-Path $directory 'workspace'}
 if(Test-Path -LiteralPath $workspace -PathType Leaf){throw '工作空间记录不是文件夹，已停止操作。'}
 $app=Join-Path $directory 'app'
 if($workspace -eq $directory -or $directory.StartsWith($workspace+'\',[StringComparison]::OrdinalIgnoreCase)){throw '工作空间覆盖安装主目录，不能自动卸载。'}
 return [pscustomobject]@{Name=$Name;Kind='Installation';Directory=$directory;Profile=$profile;Registered=($registered.Count -eq 1);Manifest=$manifest;Workspace=$workspace;TrustedApp=($null -ne $manifest);RecordRoots=@($RecordRoots)+(Join-Path $app 'instances')}
}
function GetPortableRemovalInventory([string]$Project){
 $script:PortableRemovalProjectRoot=$Project
 $roots=@((Join-Path $Project 'instances'),(Join-Path $Project 'dist\Claude-Portable-Installer\instances'))
 $registrations=@(GetPortableRemovalRegistrations)
 $candidates=@{}
 foreach($entry in $registrations){
  if($entry.DistributionName -notmatch '^Claude-Portable(?:-[A-Za-z0-9-]+)?$'){continue}
  try{$directory=NormalizePortableRemovalPath ([string]$entry.BasePath);$candidates[$entry.DistributionName+'|'+$directory]=@{Name=$entry.DistributionName;Directory=$directory}}catch{}
 }
 $locations=@(Join-Path $env:LOCALAPPDATA 'ClaudePortable')
 foreach($drive in [IO.DriveInfo]::GetDrives()){
  if($drive.DriveType -eq [IO.DriveType]::Fixed){
   try{$locations+=@(Get-ChildItem -LiteralPath $drive.RootDirectory.FullName -Directory -Filter 'Claude-Portable*' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)}catch{}
  }
 }
 foreach($location in @($locations | Sort-Object -Unique)){
  if(-not(Test-Path -LiteralPath $location -PathType Container)){continue}
  $search=@($location)
  if((Split-Path $location -Leaf) -eq 'ClaudePortable'){$search+=@(Get-ChildItem -LiteralPath $location -Directory -Filter 'Claude-Portable*' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)}
  foreach($directory in $search){
   foreach($file in @(Get-ChildItem -LiteralPath (Join-Path $directory 'app\instances') -Filter 'Claude-Portable*.json' -File -ErrorAction SilentlyContinue)){
    try{$m=Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8|ConvertFrom-Json;if($m.schema -eq 1 -and $m.name -match '^Claude-Portable(?:-[A-Za-z0-9-]+)?$' -and $m.directory){$path=[IO.Path]::GetFullPath([string]$m.directory).TrimEnd('\');if($path -eq [IO.Path]::GetFullPath($directory).TrimEnd('\')){$candidates[$m.name+'|'+$path]=@{Name=$m.name;Directory=$path}}}}catch{}
   }
  }
 }
 foreach($recordRoot in $roots){foreach($file in @(Get-ChildItem -LiteralPath $recordRoot -Filter 'Claude-Portable*.json' -File -ErrorAction SilentlyContinue)){
  try{$m=Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8|ConvertFrom-Json;if($m.schema -eq 1 -and $m.name -match '^Claude-Portable(?:-[A-Za-z0-9-]+)?$' -and $m.directory){$path=[IO.Path]::GetFullPath([string]$m.directory).TrimEnd('\');$candidates[$m.name+'|'+$path]=@{Name=$m.name;Directory=$path}}}catch{}
 }}
 foreach($candidate in @($candidates.Values | Sort-Object Name,Directory)){
  try{
   $plan=GetPortableRemovalPlan -Name $candidate.Name -Directory $candidate.Directory -RecordRoots $roots
   $disk=Join-Path $plan.Directory 'ext4.vhdx';$size=if(Test-Path -LiteralPath $disk -PathType Leaf){[math]::Round((Get-Item -LiteralPath $disk).Length/1GB,2)}else{0}
   [pscustomobject]@{Name=$plan.Name;Directory=$plan.Directory;Kind='Installation';Status=if($plan.Registered){'已安装'}else{'安装残留'};Size=$size;Workspace=$plan.Workspace;CanRemove=$true;Reason='';RecordRoots=$roots}
  }catch{[pscustomobject]@{Name=$candidate.Name;Directory=$candidate.Directory;Kind='Installation';Status='需检查';Size=0;Workspace='';CanRemove=$false;Reason=$_.Exception.Message;RecordRoots=$roots}}
 }
 $profiles=Join-Path $env:LOCALAPPDATA 'ClaudePortable\profiles'
 foreach($folder in @(Get-ChildItem -LiteralPath $profiles -Directory -Filter 'Claude-Portable*-edge' -ErrorAction SilentlyContinue)){
  $name=$folder.Name.Substring(0,$folder.Name.Length-5)
  if($name -notmatch '^Claude-Portable(?:-[A-Za-z0-9-]+)?$' -or $registrations.DistributionName -contains $name -or @($candidates.Values | Where-Object Name -eq $name).Count){continue}
  [pscustomobject]@{Name=$name;Directory=$folder.FullName;Kind='Profile';Status='窗口残留';Size=0;Workspace='';CanRemove=$true;Reason='';RecordRoots=@()}
 }
}
function InvokePortableRemovalNative([string[]]$Arguments,[int]$TimeoutMs=60000){
 $start=New-Object Diagnostics.ProcessStartInfo
 $start.FileName=Join-Path $env:SystemRoot 'System32\wsl.exe';$start.WorkingDirectory=$env:SystemRoot
 $start.Arguments=($Arguments|ForEach-Object {if($_ -match '^--?[A-Za-z0-9-]+$'){$_}else{QuoteNativeArgument $_}}) -join ' '
 $start.UseShellExecute=$false;$start.CreateNoWindow=$true;$start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true
 $process=[Diagnostics.Process]::Start($start);$output=$process.StandardOutput.ReadToEndAsync();$errorOutput=$process.StandardError.ReadToEndAsync()
 try{
  if(-not $process.WaitForExit($TimeoutMs)){try{$process.Kill()}catch{};return [pscustomobject]@{TimedOut=$true;ExitCode=-1}}
  return [pscustomobject]@{TimedOut=$false;ExitCode=$process.ExitCode;CommandArguments=$start.Arguments;Output=$output.GetAwaiter().GetResult();Error=$errorOutput.GetAwaiter().GetResult()}
 }finally{$process.Dispose()}
}
function GetPortableRemovalProcessList {
 @(Get-CimInstance Win32_Process -ErrorAction Stop)
}
function StopPortableRemovalProcess($Info,[string]$ExpectedExe,[string]$Ticks=''){
 try{
  $process=Get-Process -Id $Info.ProcessId -ErrorAction Stop
  $null=$process.Handle
  if($process.Path -ne $ExpectedExe){return}
  if($Ticks -and $process.StartTime.ToUniversalTime().Ticks.ToString() -ne $Ticks){return}
  $process.Kill();$null=$process.WaitForExit(5000)
 }catch{}
}
function TestPortableRemovalProfileArgument([string]$CommandLine,[string]$Profile){
 $escaped=[regex]::Escape($Profile)
 return [regex]::IsMatch($CommandLine,'(?i)(?:^|\s)(?:"--user-data-dir='+$escaped+'"|--user-data-dir="'+$escaped+'"|--user-data-dir='+$escaped+')(?=\s|$)')
}
function StopPortableRemovalHosts($Plan){
 $processes=GetPortableRemovalProcessList
 $edgePaths=@((Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),(Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'))
 $controlProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$Plan.Name+'-control-edge')
 foreach($info in $processes){if($info.ExecutablePath -in $edgePaths -and ((TestPortableRemovalProfileArgument ([string]$info.CommandLine) $Plan.Profile) -or (TestPortableRemovalProfileArgument ([string]$info.CommandLine) $controlProfile))){StopPortableRemovalProcess $info $info.ExecutablePath}}
 if($Plan.Kind -eq 'Profile'){return}
 $wslExe=Join-Path $env:SystemRoot 'System32\wsl.exe'
 $wslPattern='(?i)(?:^|\s)(?:-d|--distribution)\s+"?'+[regex]::Escape($Plan.Name)+'"?(?=\s|$)'
 $appRoot=(Join-Path $Plan.Directory 'app').TrimEnd('\')+'\'
 $launcherScript=Join-Path $Plan.Directory 'app\windows\Launcher.ps1'
 $runnerScript=Join-Path $Plan.Directory 'app\windows\Runner.ps1'
 foreach($info in $processes){
  if($info.ProcessId -eq $PID){continue}
  if($info.ExecutablePath -eq $wslExe -and [regex]::IsMatch([string]$info.CommandLine,$wslPattern)){
   StopPortableRemovalProcess $info $wslExe
  }elseif($info.ExecutablePath -and ([string]$info.ExecutablePath).StartsWith($appRoot,[StringComparison]::OrdinalIgnoreCase)){
   StopPortableRemovalProcess $info $info.ExecutablePath
  }elseif($info.Name -eq 'powershell.exe' -and $info.CommandLine -and (([string]$info.CommandLine).IndexOf($launcherScript,[StringComparison]::OrdinalIgnoreCase) -ge 0 -or ([string]$info.CommandLine).IndexOf($runnerScript,[StringComparison]::OrdinalIgnoreCase) -ge 0)){
   StopPortableRemovalProcess $info $info.ExecutablePath
  }
 }
 foreach($records in $Plan.RecordRoots | Sort-Object -Unique){
  foreach($role in @('host','anchor')){
   $path=Join-Path $records ($Plan.Name+'-'+$role+'.json')
   if(-not(Test-Path -LiteralPath $path -PathType Leaf)){continue}
   try{
    $record=Get-Content -LiteralPath $path -Raw -Encoding UTF8|ConvertFrom-Json
    $info=$processes | Where-Object ProcessId -eq $record.pid | Select-Object -First 1
    if(-not $info -or -not $record.startTicks){continue}
    if($role -eq 'host'){
     $expected=Join-Path (Split-Path $records -Parent) 'runtime\node.exe'
     $manifest=Join-Path $records ($Plan.Name+'.json')
     if($info.ExecutablePath -eq $expected -and ([string]$info.CommandLine).IndexOf($manifest,[StringComparison]::OrdinalIgnoreCase) -ge 0){StopPortableRemovalProcess $info $expected ([string]$record.startTicks)}
    }else{
     if($info.ExecutablePath -eq $wslExe -and [regex]::IsMatch([string]$info.CommandLine,$wslPattern)){StopPortableRemovalProcess $info $wslExe ([string]$record.startTicks)}
    }
   }catch{}
  }
 }
}
function TestPortableRemovalKeepPath([string]$Path,[string[]]$Keep){
 $full=[IO.Path]::GetFullPath($Path).TrimEnd('\')
 foreach($preserve in $Keep | Where-Object {$_}){if($full -eq $preserve -or $full.StartsWith($preserve+'\',[StringComparison]::OrdinalIgnoreCase)){return $true}}
 return $false
}
function RemovePortableRemovalTree([string]$Path,[string[]]$Keep=@()){
 $full=[IO.Path]::GetFullPath($Path).TrimEnd('\')
 foreach($preserve in $Keep | Where-Object {$_}){if($full -eq $preserve -or $full.StartsWith($preserve+'\',[StringComparison]::OrdinalIgnoreCase)){return}}
 if(-not(Test-Path -LiteralPath $full)){return}
 $item=Get-Item -LiteralPath $full -Force -ErrorAction Stop
 if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){
  if($item.PSIsContainer){[IO.Directory]::Delete($full)}else{[IO.File]::Delete($full)}
  return
 }
 if($item.PSIsContainer){
  foreach($child in Get-ChildItem -LiteralPath $full -Force -ErrorAction Stop){RemovePortableRemovalTree $child.FullName $Keep}
  if(-not @(Get-ChildItem -LiteralPath $full -Force).Count){[IO.Directory]::Delete($full)}
 }else{
  $item.IsReadOnly=$false;[IO.File]::Delete($full)
 }
}
function InvokePortableRemovalPlan($Plan){
 # Revalidate current registration and ownership immediately before any mutation.
 $current=GetPortableRemovalPlan -Name $Plan.Name -Directory $Plan.Directory -Kind $Plan.Kind -RecordRoots $Plan.RecordRoots
 Write-Output '[1/4] 正在关闭此安装的专用窗口…'
 StopPortableRemovalHosts $current
 if($current.Registered){
  Write-Output '[2/4] 正在停止并移除专用运行环境…'
  $stopped=InvokePortableRemovalNative @('--terminate',$current.Name) 30000
  if($stopped.TimedOut){throw '运行环境停止超时，文件已保留。请稍后重试。'}
  $removed=InvokePortableRemovalNative @('--unregister',$current.Name) 90000
  if(@(GetPortableRemovalRegistrations | Where-Object DistributionName -eq $current.Name).Count){throw '运行环境未能移除，文件和安装记录已保留。请稍后重试。'}
 }
 Write-Output '[3/4] 正在清理此安装的运行文件…'
 if($current.Kind -eq 'Installation'){
  foreach($taskName in @('ClaudePortable-'+$current.Name,'ClaudePortableBackend-'+$current.Name)){
   $task=Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
   if($task){
    $expected=Join-Path $current.Directory 'app\windows\Runner.ps1'
    $expectedBackend=Join-Path $current.Directory 'app\windows\ClaudePortableBackend.exe'
    $namePattern='(?i)(?:Runner\.ps1["'']?\s+.*-Name|--instance)\s+["'']?'+[regex]::Escape($current.Name)+'(?:["'']|\s|$)'
    if(-not @($task.Actions | Where-Object {$_.Arguments -like ('*'+$expected+'*') -or $_.Execute -eq $expectedBackend -or $_.Arguments -match $namePattern})){throw '自动启动记录归属不一致，已保留剩余文件。'}
    try{Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop}catch{}
   }
  }
  if($current.TrustedApp){RemovePortableRemovalTree (Join-Path $current.Directory 'app') @($current.Workspace)}
  $disk=Join-Path $current.Directory 'ext4.vhdx'
  if(Test-Path -LiteralPath $disk -PathType Leaf){[IO.File]::Delete($disk)}
  $desktop=[Environment]::GetFolderPath('Desktop');$suffix=if($current.Name -eq 'Claude-Portable'){''}else{' - '+$current.Name}
  $shell=New-Object -ComObject WScript.Shell
  foreach($label in @('Claude','Claude 控制台','Claude 工作空间','Claude 运行中心')){
   $link=Join-Path $desktop ($label+$suffix+'.lnk')
   if(Test-Path -LiteralPath $link){
    $shortcut=$shell.CreateShortcut($link)
    $owned=($shortcut.TargetPath -in @((Join-Path $current.Directory 'app\windows\ClaudePortable.exe'),$current.Workspace)) -or ($shortcut.Arguments -match '127\.0\.0\.1') -or ($shortcut.Description -like 'Claude*')
    if($owned){[IO.File]::Delete($link)}
   }
  }
  if($current.TrustedApp){foreach($file in @('shortcut.ico','卸载工具.exe','一键修复卡死服务.exe','一键修复卡死服务(右键管理员运行).bat')){ $path=Join-Path $current.Directory $file;if(Test-Path -LiteralPath $path -PathType Leaf){[IO.File]::Delete($path)}}}
 }
 if(($current.Kind -eq 'Profile' -or $current.TrustedApp) -and (Test-Path -LiteralPath $current.Profile)){$null=AssertPortableRemovalDirectory $current.Profile;RemovePortableRemovalTree $current.Profile @($current.Workspace)}
 $controlProfile=Join-Path $env:LOCALAPPDATA ('ClaudePortable\profiles\'+$current.Name+'-control-edge')
 if($current.Kind -eq 'Installation' -and (Test-Path -LiteralPath $controlProfile)){$null=AssertPortableRemovalDirectory $controlProfile;RemovePortableRemovalTree $controlProfile @($current.Workspace)}
 Write-Output '[4/4] 正在更新安装记录…'
 foreach($recordRoot in $current.RecordRoots | Sort-Object -Unique){
  $manifest=ReadPortableRemovalManifest (Join-Path $recordRoot ($current.Name+'.json')) $current.Name $current.Directory
  if(-not $manifest){continue}
  foreach($suffix in @('-host.json','-anchor.json','-integration.json','-web.json','-backend.json','-backend.lock.json','.json')){ $path=Join-Path $recordRoot ($current.Name+$suffix);if((Test-Path -LiteralPath $path -PathType Leaf) -and -not(TestPortableRemovalKeepPath $path @($current.Workspace))){[IO.File]::Delete($path)}}
 }
 if($current.Kind -eq 'Installation' -and (Test-Path -LiteralPath $current.Directory) -and -not @(Get-ChildItem -LiteralPath $current.Directory -Force).Count){[IO.Directory]::Delete($current.Directory)}
 Write-Output '完成：此安装已移除，工作空间文件已保留。'
}
