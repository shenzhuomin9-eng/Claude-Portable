# Use this host's built-in modules, including when launched from another PowerShell version.
$currentModules=Join-Path $PSHOME 'Modules'
$inheritedModulePaths=@($env:PSModulePath -split [IO.Path]::PathSeparator | Where-Object {$_ -and $_ -ne $currentModules})
$env:PSModulePath=(@($currentModules)+$inheritedModulePaths) -join [IO.Path]::PathSeparator
foreach($moduleName in @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management')){
 $manifest=Join-Path $currentModules ($moduleName+'\'+$moduleName+'.psd1')
 if(Test-Path -LiteralPath $manifest -PathType Leaf){
  $foreign=@(Get-Module -Name $moduleName | Where-Object {$_.Path -ne $manifest})
  if($foreign){Remove-Module -Name $moduleName -Force -ErrorAction Stop}
  Import-Module -Name $manifest -Global -ErrorAction Stop
 }
}

# Shared input and filesystem boundaries for installer and installed runtime.
function QuoteNativeArgument([AllowEmptyString()][string]$Value){
 if($Value -match '^[A-Za-z0-9._-]+$'){return $Value}
 $escaped=[regex]::Replace($Value,'(\\*)"', '$1$1\"')
 $escaped=[regex]::Replace($escaped,'(\\+)$','$1$1')
 return '"'+$escaped+'"'
}

function GetSafeDirectory([string]$Path){
 if($Path -notmatch '^[A-Za-z]:\\'){throw '请选择本机磁盘中的专属文件夹。'}
 $full=[IO.Path]::GetFullPath($Path).TrimEnd('\')
 if($full -eq [IO.Path]::GetPathRoot($full).TrimEnd('\')){throw '不能选择整个磁盘。'}
 $current=$full
 while($current){
  if(Test-Path -LiteralPath $current){
   $item=Get-Item -LiteralPath $current -Force -ErrorAction Stop
   if(-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){
    throw '请选择普通文件夹，避免文件或目录链接。'
   }
  }
  $parent=Split-Path -Path $current -Parent
  if($parent -eq $current){break}
  $current=$parent
 }
 return $full
}

function AssertWorkspaceDirectory([string]$Path,[string]$InstallDirectory){
 $full=GetSafeDirectory $Path
 $install=GetSafeDirectory $InstallDirectory
 $systemRoots=@($env:SystemRoot,$env:ProgramFiles,${env:ProgramFiles(x86)},$env:ProgramData) | Where-Object {$_}
 foreach($root in $systemRoots){
  $protected=[IO.Path]::GetFullPath($root).TrimEnd('\')
  if($full -eq $protected -or $full.StartsWith($protected+'\',[StringComparison]::OrdinalIgnoreCase)){
   throw '工作空间不能位于系统或程序目录。'
  }
 }
 if($full -eq $env:USERPROFILE -or $full -eq $install -or
    $install.StartsWith($full+'\',[StringComparison]::OrdinalIgnoreCase)){
  throw '请选择专属工作空间子文件夹。'
 }
 $app=Join-Path $install 'app'
 if($full -eq $app -or $full.StartsWith($app+'\',[StringComparison]::OrdinalIgnoreCase)){
  throw '工作空间不能位于运行程序目录。'
 }
 return $full
}
