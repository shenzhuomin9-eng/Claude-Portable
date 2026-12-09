param(
 # 无密钥版最终目录固定为 dist\Claude-Portable；默认原地刷新该目录。
 [string]$SourcePackage=(Join-Path (Split-Path $PSScriptRoot -Parent) 'dist\Claude-Portable'),
 [string]$OutputPackage=(Join-Path (Split-Path $PSScriptRoot -Parent) 'dist\Claude-Portable')
)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$distRoot=[IO.Path]::GetFullPath((Join-Path $root 'dist'))
$source=[IO.Path]::GetFullPath($SourcePackage)
$output=[IO.Path]::GetFullPath($OutputPackage)
foreach($path in @($source,$output)){
 if(-not $path.StartsWith($distRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){
  throw "路径必须位于 dist 目录内：$path"
 }
}
if(-not(Test-Path -LiteralPath (Join-Path $source '一键安装向导.exe') -PathType Leaf)){throw '源安装包缺少一键安装向导.exe。'}
if(-not(Test-Path -LiteralPath (Join-Path $source 'artifacts\claude-portable-base.wsl') -PathType Leaf)){throw '源安装包缺少基础镜像。'}

if($source -eq $output){
 Write-Output '[1/5] 源目录即目标目录，跳过整包复制。'
}else{
 if(Test-Path -LiteralPath $output){Remove-Item -LiteralPath $output -Recurse -Force}
 New-Item -ItemType Directory -Force -Path $output|Out-Null
 Write-Output '[1/5] 复制完整安装包...'
 Copy-Item -Path (Join-Path $source '*') -Destination $output -Recurse -Force
}

Write-Output '[2/5] 覆盖最新运行文件...'
$windowsFiles=@(
 'Runner.ps1','Wizard.ps1','RegisterInstance.ps1','Migrate-Backend.ps1',
 'InstanceSafety.ps1','ConfigureProxy.ps1','InstallApplications.ps1',
 'Uninstall.ps1','UninstallCore.ps1','UninstallJob.ps1','ClaudePortableBackend.exe','InteropProbe.exe'
)
foreach($name in $windowsFiles){
 $from=Join-Path (Join-Path $root 'windows') $name
 if(Test-Path -LiteralPath $from -PathType Leaf){Copy-Item -LiteralPath $from -Destination (Join-Path (Join-Path $output 'windows') $name) -Force}
}
foreach($legacy in @('Launcher.ps1','RemoteAccess.ps1','ClaudePortable.exe','Launch.vbs')){
 Remove-Item -LiteralPath (Join-Path $output ('windows\'+$legacy)) -Force -ErrorAction SilentlyContinue
}
Remove-Item -LiteralPath (Join-Path $output 'linuxuthorization_config.py') -Force -ErrorAction SilentlyContinue
foreach($file in @('backend.js','local_server.js','control_server.js','pilot-input.js')){
 Copy-Item -LiteralPath (Join-Path $root ('display\'+$file)) -Destination (Join-Path $output ('display\'+$file)) -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $output 'display\www')|Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $output 'display\www-control')|Out-Null
Copy-Item -Path (Join-Path $root 'display\www\*') -Destination (Join-Path $output 'display\www') -Recurse -Force
Copy-Item -Path (Join-Path $root 'display\www-control\*') -Destination (Join-Path $output 'display\www-control') -Recurse -Force
Get-ChildItem -LiteralPath (Join-Path $root 'linux') -File | Where-Object {$_.Extension -in @('.py','.sh')} | ForEach-Object {
 Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $output 'linux') -Force
}
Copy-Item -LiteralPath (Join-Path $root 'runtime\node.exe') -Destination (Join-Path $output 'runtime\node.exe') -Force

Write-Output '[3/5] 写入朋友版标记并移除管理员修复入口...'
@{schema=1;edition='friend';license='none'}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $output 'edition.json') -Encoding UTF8
foreach($name in @('一键修复卡死服务.exe','一键修复卡死服务(右键管理员运行).bat')){
 Remove-Item -LiteralPath (Join-Path $output $name) -Force -ErrorAction SilentlyContinue
}

Write-Output '[4/5] 重新编译无 UAC 安装向导...'
$csc=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if(-not(Test-Path -LiteralPath $csc)){throw '未找到 C# 编译器。'}
$icon=Join-Path $root 'shortcut.ico'
$exe=Join-Path $output '一键安装向导.exe'
$compilerArgs=@('/nologo','/target:winexe',('/win32icon:'+$icon),('/out:'+$exe),(Join-Path $root 'windows\SetupLauncher.cs'))
& $csc @compilerArgs
if($LASTEXITCODE){throw '安装向导编译失败。'}
if($source -ne $output){Copy-Item -LiteralPath $exe -Destination (Join-Path $source '一键安装向导.exe') -Force}
Copy-Item -LiteralPath $exe -Destination (Join-Path $root '一键安装向导.exe') -Force

Write-Output '[5/5] 清理交付目录并校验...'
& (Join-Path $root 'windows\CleanDistribution.ps1') -PackagePath $output
$marker=Join-Path $output 'edition.json'
if(-not(Test-Path -LiteralPath $marker -PathType Leaf)){throw '朋友版标记丢失。'}
$value=Get-Content -Raw -LiteralPath $marker -Encoding UTF8|ConvertFrom-Json
if($value.schema -ne 1 -or $value.edition -ne 'friend'){throw '朋友版标记内容不正确。'}
foreach($required in @('windows\Runner.ps1','windows\Wizard.ps1','windows\ClaudePortableBackend.exe','display\backend.js','display\control_server.js','display\www-control\index.html','artifacts\claude-portable-base.wsl','runtime\node.exe')){
 if(-not(Test-Path -LiteralPath (Join-Path $output $required) -PathType Leaf)){throw "朋友版缺少 $required"}
}
$size=[math]::Round((Get-ChildItem -LiteralPath $output -Recurse -File | Measure-Object Length -Sum).Sum/1GB,2)
[pscustomobject]@{package=$output;edition='friend';sizeGB=$size;uac='disabled';activation='not-required'}|ConvertTo-Json -Compress
