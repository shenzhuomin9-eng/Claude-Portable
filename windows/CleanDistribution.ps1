param([string]$PackagePath='')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
if(-not $PackagePath){
 $defaultPackage=Join-Path $root 'dist/Claude-Portable'
 if(Test-Path -LiteralPath (Join-Path $root 'edition.json') -PathType Leaf){$defaultPackage=$root}
 $PackagePath=$defaultPackage
}
$package=[IO.Path]::GetFullPath($PackagePath)
if(-not(Test-Path -LiteralPath (Join-Path $package '一键安装向导.exe') -PathType Leaf)){
 throw '未找到分发目录中的安装向导。'
}
# 详细资料已在项目根目录维护。仅清理交付目录内列出的文件。
$obsolete=@(
 'AGENTS.md','ARCHITECTURE.md','desktop.ini',
 'windows/Launcher.ps1','windows/RemoteAccess.ps1','windows/ClaudePortable.exe','windows/Launch.vbs',
 'artifacts/desktop.ini'
)
$records=Join-Path $package 'instances'
if(Test-Path -LiteralPath $records){
 $obsolete+=Get-ChildItem -LiteralPath $records -File -Filter 'Claude-Portable*.json' |
  ForEach-Object {Join-Path 'instances' $_.Name}
}
foreach($relative in $obsolete){
 $target=[IO.Path]::GetFullPath((Join-Path $package $relative))
 if(-not $target.StartsWith($package+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){
  throw '清理路径超出分发目录。'
 }
 if(Test-Path -LiteralPath $target -PathType Leaf){
  Remove-Item -LiteralPath $target -Force -ErrorAction Stop
 }
}
foreach($relative in @('components.lock.json','edition.json','windows/Wizard.ps1','windows/Runner.ps1','windows/ClaudePortableBackend.exe','windows/InstanceSafety.ps1','display/backend.js','display/control_server.js','display/www-control/index.html','linux/license_guard.py','runtime/node.exe','artifacts/claude-portable-base.wsl')){
 if(-not(Test-Path -LiteralPath (Join-Path $package $relative) -PathType Leaf)){
  throw "缺少交付文件 $relative"
 }
}
$edition=Get-Content -Raw -LiteralPath (Join-Path $package 'edition.json') -Encoding UTF8|ConvertFrom-Json
if($edition.schema -ne 1 -or $edition.edition -ne 'friend'){throw '分发目录不是无密钥版。'}
foreach($relative in @('artifacts/desktop.ini')){
 if(Test-Path -LiteralPath (Join-Path $package $relative)){
  throw "交付目录仍包含已移除组件 $relative"
 }
}
$forbidden=@(('SyncHardware'+'RamToken'),('Activation'+'Key'),('seal_source_to_'+'hardware'),('online_'+'license'),('compute_hw_'+'hash'))
$pattern=$forbidden -join '|'
$hits=@(Get-ChildItem -LiteralPath $package -Recurse -File -ErrorAction SilentlyContinue |
 Where-Object {$_.Name -ne 'CleanDistribution.ps1' -and $_.Extension -in @('.ps1','.py','.js','.json')} |
 Select-String -Pattern $pattern)
if($hits.Count){throw ('交付目录仍包含已停用组件引用：'+($hits[0].Path))}
$left=@(Get-ChildItem -LiteralPath $records -File -ErrorAction SilentlyContinue)
if($left.Count){throw '实例目录仍有未识别文件，请人工检查。'}
Write-Output '交付目录整理完成。'
