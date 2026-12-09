$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'InstanceSafety.ps1')
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$Project=Split-Path $PSScriptRoot -Parent
# The project ships a single open-source no-key edition (edition=friend).
$FormHeight=540
$WorkspaceY=289
$DeployY=368
$FooterY=433

$FontRegular=New-Object Drawing.Font('Microsoft YaHei UI',10)
$FontBold=New-Object Drawing.Font('Microsoft YaHei UI',10,[Drawing.FontStyle]::Bold)
$FontTitle=New-Object Drawing.Font('Microsoft YaHei UI',25,[Drawing.FontStyle]::Bold)
$FontHeroAction=New-Object Drawing.Font('Microsoft YaHei UI',12,[Drawing.FontStyle]::Bold)
$ColorCard=[Drawing.Color]::White
$ColorBorder=[Drawing.ColorTranslator]::FromHtml('#DCE5E0')
$ColorPrimary=[Drawing.ColorTranslator]::FromHtml('#176B57')
$ColorText=[Drawing.ColorTranslator]::FromHtml('#192522')
$ColorMuted=[Drawing.ColorTranslator]::FromHtml('#596862')
$ColorFooter=[Drawing.ColorTranslator]::FromHtml('#F6F8F6')

function NewLabel($Parent,[string]$Text,[int]$X,[int]$Y,[int]$Width,[int]$Height,$Font=$FontRegular){
 $label=New-Object Windows.Forms.Label
 $label.Text=$Text;$label.Font=$Font;$label.ForeColor=$ColorText
 $label.SetBounds($X,$Y,$Width,$Height)
 $Parent.Controls.Add($label)
 return $label
}

function NewButton($Parent,[string]$Text,[int]$X,[int]$Y,[int]$Width,[int]$Height){
 $button=New-Object Windows.Forms.Button
 $button.Text=$Text;$button.Font=$FontRegular;$button.Cursor=[Windows.Forms.Cursors]::Hand
 $button.FlatStyle='Flat';$button.FlatAppearance.BorderColor=$ColorBorder
 $button.BackColor=$ColorCard;$button.ForeColor=$ColorText
 $button.SetBounds($X,$Y,$Width,$Height)
 $Parent.Controls.Add($button)
 return $button
}

function NewInput([string]$Label,[int]$Y,[int]$Width){
 $caption=NewLabel $Surface $Label 36 $Y 400 24 $FontBold
 $caption.Tag=$Label
 $box=New-Object Windows.Forms.TextBox
 $box.AccessibleName=$Label;$box.Font=$FontRegular
 $box.BackColor=[Drawing.ColorTranslator]::FromHtml('#FAFCFA')
 $box.AutoSize=$false
 $box.SetBounds(36,($Y+26),$Width,34)
 $Surface.Controls.Add($box)
 return $box
}

$Form=New-Object Windows.Forms.Form
$Form.Text='Claude Portable'
$Form.ClientSize=New-Object Drawing.Size(700,$FormHeight)
$Form.StartPosition='CenterScreen'
$Form.FormBorderStyle='FixedDialog'
$Form.MaximizeBox=$false
$Form.Font=$FontRegular
$Form.BackColor=$ColorCard
$Form.AutoScroll=$true
$Form.AutoScaleMode='Dpi'

$Surface=New-Object Windows.Forms.Panel
$Surface.SetBounds(0,0,700,$FormHeight)
$Form.Controls.Add($Surface)

$Logo=NewLabel $Surface 'CP' 36 23 34 31 $FontBold
$Logo.BackColor=[Drawing.ColorTranslator]::FromHtml('#E4F2EB')
$Logo.ForeColor=$ColorPrimary;$Logo.TextAlign='MiddleCenter'
$null=NewLabel $Surface 'Claude Portable' 80 28 250 25 $FontBold
$null=NewLabel $Surface '首次安装' 34 64 570 53 $FontTitle

$QuickProxy=NewInput '静态代理' 125 508
$Tip=New-Object Windows.Forms.ToolTip
$Tip.SetToolTip($QuickProxy,'IP:端口 或 IP:端口:用户名:密码')
$BtnPickFile=NewButton $Surface '导入文件' 554 151 110 34
$BtnPickFile.Add_Click({
 $picker=New-Object Windows.Forms.OpenFileDialog
 try{
  $picker.Filter='代理文件 (*.txt;*.yaml;*.yml)|*.txt;*.yaml;*.yml'
  if($picker.ShowDialog($Form) -eq 'OK'){$QuickProxy.Text=$picker.FileName}
 }finally{$picker.Dispose()}
})

$DefaultInstallDir=Join-Path $env:LOCALAPPDATA 'ClaudePortable\Claude-Portable'
$QuickPath=NewInput '安装目录' 207 546
$QuickPath.Text=$DefaultInstallDir
$BtnBrowsePath=NewButton $Surface '浏览' 592 233 72 34
$BtnBrowsePath.Add_Click({
 $picker=New-Object Windows.Forms.FolderBrowserDialog
 try{
  if(Test-Path -LiteralPath $QuickPath.Text){$picker.SelectedPath=$QuickPath.Text}
  if($picker.ShowDialog($Form) -eq 'OK'){
   $QuickPath.Text=ResolveInstallDirectory $picker.SelectedPath
  }
 }finally{$picker.Dispose()}
})

$QuickWorkspace=NewInput '专属工作空间' $WorkspaceY 546
$QuickWorkspace.Text=Join-Path $DefaultInstallDir 'workspace'
$script:DefaultWorkspace=$QuickWorkspace.Text
function ResolveInstallDirectory([string]$Path){
 $Path=$Path.Trim()
 if(-not $Path){return ''}
 if($Path -match '^[A-Za-z]:\\?$'){return Join-Path ($Path.Substring(0,2)+'\') 'Claude-Portable'}
 if([IO.Path]::GetFileName($Path.TrimEnd('\','/')) -notin @('Claude-Portable','Claude-Portable-Test')){return Join-Path $Path 'Claude-Portable'}
 return $Path
}
$QuickPath.Add_TextChanged({
 try{
  $directory=ResolveInstallDirectory $QuickPath.Text
  if($directory -and $QuickWorkspace.Text -eq $script:DefaultWorkspace){
   $script:DefaultWorkspace=Join-Path $directory 'workspace'
   $QuickWorkspace.Text=$script:DefaultWorkspace
  }
 }catch{}
})
$BtnBrowseWs=NewButton $Surface '浏览' 592 ($WorkspaceY+26) 72 34
$BtnBrowseWs.Add_Click({
 $picker=New-Object Windows.Forms.FolderBrowserDialog
 try{
  if(Test-Path -LiteralPath $QuickWorkspace.Text){$picker.SelectedPath=$QuickWorkspace.Text}
  if($picker.ShowDialog($Form) -eq 'OK'){$QuickWorkspace.Text=$picker.SelectedPath}
 }finally{$picker.Dispose()}
})

$Footer=New-Object Windows.Forms.Panel
$Footer.BackColor=$ColorFooter
$Footer.SetBounds(0,$FooterY,700,107)
$Surface.Controls.Add($Footer)

function ResolveInstanceName {
 $dir=$QuickPath.Text.Trim().TrimEnd('\','/')
 $seg=[IO.Path]::GetFileName($dir)
 if($seg -match '^Claude-Portable(-[A-Za-z0-9-]+)?$'){ return $seg }
 return 'Claude-Portable'
}

function Validate-AllParameters([string]$ProxyInput, [string]$InstallDir, [string]$WorkspaceDir) {
 $results = @()

 # 1. 静态网络节点校验
 $ProxyInput = $ProxyInput.Trim()
 if(-not $ProxyInput) {
  return @{ Success = $false; Step = 1; Message = '【第 1 项检测失败】请填写静态 IP 代理（格式: IP:Port:User:Pass）或选择代理文件。' }
 }
 if(Test-Path -LiteralPath $ProxyInput) {
  $content = Get-Content -Raw -LiteralPath $ProxyInput -ErrorAction SilentlyContinue
  if(-not $content -or -not $content.Trim()){
   return @{ Success = $false; Step = 1; Message = '【第 1 项检测失败】选择的代理文件内容为空，请重新选择。' }
  }
  $results += @{ Step = 1; Message = "静态网络配置合规 (已识别代理配置文件: $([IO.Path]::GetFileName($ProxyInput)))" }
 } elseif($ProxyInput -match '^\s*(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}):(\d+)(?::([^:]+):(.+))?\s*$') {
  $ip = $Matches[1]; $port = [int]$Matches[2]; $u = $Matches[3]
  $addr = $null
  if(-not [Net.IPAddress]::TryParse($ip, [ref]$addr) -or $addr.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork){
   return @{ Success = $false; Step = 1; Message = "【第 1 项检测失败】代理 IP 地址 [$ip] 不是有效的 IPv4 地址。" }
  }
  if($port -lt 1 -or $port -gt 65535){
   return @{ Success = $false; Step = 1; Message = "【第 1 项检测失败】代理端口号 [$port] 超出有效范围 (1-65535)。" }
  }
  $results += @{ Step = 1; Message = "静态网络配置合规 (单行代理节点: $ip`:$port $(if($u){'带账号认证'}else{'免密'}))" }
 } else {
  return @{ Success = $false; Step = 1; Message = '【第 1 项检测失败】静态代理格式不正确！正确格式为: IP:端口:用户名:密码 或 IP:端口。' }
 }

 # 2. 安装目录与磁盘可用空间
 $InstallDir = $InstallDir.Trim()
 if(-not $InstallDir){
  return @{ Success = $false; Step = 2; Message = '【第 2 项检测失败】请指定有效的安装目录路径。' }
 }
 $root = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($InstallDir)).TrimEnd('\').TrimEnd(':')
 $drive = Get-PSDrive -Name $root -ErrorAction SilentlyContinue
 if(-not $drive){
  return @{ Success = $false; Step = 2; Message = "【第 2 项检测失败】指定的安装盘符 [$root`:] 不存在，请重新选择。" }
 }
 $freeGb = [math]::Round($drive.Free / 1GB, 1)
 if($drive.Free -lt 15GB){
  return @{ Success = $false; Step = 2; Message = "【第 2 项检测失败】磁盘空间不足！分区 [$root`:] 仅剩 $freeGb GB，安装至少需要 15 GB 可用空间。" }
 }
 try {
  $parent = if(Test-Path -LiteralPath $InstallDir){ $InstallDir } else { Split-Path ([IO.Path]::GetFullPath($InstallDir)) -Parent }
  if(-not (Test-Path -LiteralPath $parent)){
   New-Item -ItemType Directory -Force -Path $parent -ErrorAction Stop | Out-Null
  }
  $probe = Join-Path $parent (".write_probe_" + [Guid]::NewGuid().ToString('N') + ".tmp")
  [IO.File]::WriteAllText($probe, "probe", [Text.Encoding]::ASCII)
  Remove-Item -LiteralPath $probe -Force -ErrorAction Stop
 } catch {
  return @{ Success = $false; Step = 2; Message = "【第 2 项检测失败】安装目录读写权限受限: $($_.Exception.Message)" }
 }
 $results += @{ Step = 2; Message = "软件安装目录合规 (分区 [$root`:] 剩余 $freeGb GB 空间，读写权限正常)" }

 # 3. 专属工作空间路径检测
 $wsStep = 3
 $ws = $WorkspaceDir.Trim()
 if(-not $ws){ $ws = Join-Path $InstallDir 'workspace' }
 $wsRoot = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($ws)).TrimEnd('\').TrimEnd(':')
 $wsDrive = Get-PSDrive -Name $wsRoot -ErrorAction SilentlyContinue
 if(-not $wsDrive){
  return @{ Success = $false; Step = $wsStep; Message = "【第 $wsStep 项检测失败】工作空间所在盘符 [$wsRoot`:] 不存在。" }
 }
 try{$ws=AssertWorkspaceDirectory $ws $InstallDir}
 catch{return @{Success=$false;Step=$wsStep;Message=$_.Exception.Message}}
 $results += @{ Step = $wsStep; Message = "专属工作空间路径合规 (挂载路径: $ws)" }

 return @{ Success = $true; Results = $results }
}

$BtnDeploy=NewButton $Surface '开始安装' 36 $DeployY 628 46
$BtnDeploy.FlatAppearance.BorderSize=0
$BtnDeploy.BackColor=$ColorPrimary;$BtnDeploy.ForeColor=[Drawing.Color]::White
$BtnDeploy.Font=$FontHeroAction
$BtnDeploy.Add_Click({
 try{
  $px=$QuickProxy.Text.Trim()
  $dir=ResolveInstallDirectory $QuickPath.Text
  $QuickPath.Text=$dir
  $instName=ResolveInstanceName
  $ws=$QuickWorkspace.Text.Trim()
  if(-not $ws){ $ws = Join-Path $dir 'workspace' }

  $val=Validate-AllParameters -ProxyInput $px -InstallDir $dir -WorkspaceDir $ws
  if(-not $val.Success){
   $StageLabel.Text='请检查安装参数'
   $null=[Windows.Forms.MessageBox]::Show($Form,($val.Message -replace '^【第 \d 项检测失败】',''),'安装参数',[Windows.Forms.MessageBoxButtons]::OK,[Windows.Forms.MessageBoxIcon]::Warning)
   return
  }
  $Log.AppendText("`r`n[预检通过] 基础参数验证无误，开始初始化安全运行环境...`r`n")

  if($px.Contains('"') -or $dir.Contains('"') -or $ws.Contains('"')){throw '输入包含非法引号字符'}
  $proxyArg=if(Test-Path -LiteralPath $px){'-ProxyFile "'+$px+'"'}else{'-ProxyLine "'+$px+'"'}
  $ProgBar.Value=0
  $script:TargetProgress=0
  $ProgLabel.Text='0%'
  $ProgLabel.ForeColor=$ColorMuted
  $editionArg='-Edition friend'
  RunWorker (Join-Path $PSScriptRoot 'Runner.ps1') ('-Command deploy -Name "'+$instName+'" -InstallDirectory "'+$dir+'" -WorkspaceDirectory "'+$ws+'" '+$proxyArg+' '+$editionArg)
 }catch{[Windows.Forms.MessageBox]::Show($_.Exception.Message)}
})

$BtnAbort=NewButton $Footer '重置与修复' 539 66 125 33
$BtnAbort.FlatAppearance.BorderSize=0
$BtnAbort.BackColor=$ColorFooter;$BtnAbort.ForeColor=$ColorMuted
$BtnAbort.Add_Click({
 if($script:Worker -and -not $script:Worker.HasExited){
  $confirm=[Windows.Forms.MessageBox]::Show($Form,'中断安装并重置当前安装记录？工作空间文件会保留。','中断安装',[Windows.Forms.MessageBoxButtons]::YesNo,[Windows.Forms.MessageBoxIcon]::Question)
  if($confirm -eq [Windows.Forms.DialogResult]::Yes){
   CleanAndRepairEnvironment '用户主动点击中断'
  }
 } else {
  $confirm=[Windows.Forms.MessageBox]::Show($Form,'重置当前安装会清除专用运行环境及其中的数据。工作空间文件会保留。','重置安装',[Windows.Forms.MessageBoxButtons]::YesNo,[Windows.Forms.MessageBoxIcon]::Question)
  if($confirm -eq [Windows.Forms.DialogResult]::Yes){
   CleanAndRepairEnvironment '用户主动请求修复清理'
  }
 }
})
$StageLabel=NewLabel $Footer '等待安装' 36 17 520 22
$StageLabel.ForeColor=$ColorMuted
$ProgLabel=NewLabel $Footer '0%' 588 17 76 22
$ProgLabel.TextAlign='TopRight';$ProgLabel.ForeColor=$ColorMuted

$ProgBar=New-Object Windows.Forms.ProgressBar
$ProgBar.AccessibleName='安装进度'
$ProgBar.SetBounds(36,43,628,10)
$ProgBar.Minimum=0;$ProgBar.Maximum=100;$ProgBar.Style='Continuous'
$Footer.Controls.Add($ProgBar)

$BtnDetails=NewButton $Footer '▸ 运行详情' 32 66 114 33
$BtnDetails.TextAlign='MiddleLeft'
$BtnDetails.FlatAppearance.BorderSize=0
$BtnDetails.BackColor=$ColorFooter;$BtnDetails.ForeColor=$ColorMuted

$Details=New-Object Windows.Forms.Panel
$Details.SetBounds(0,$FormHeight,700,168)
$Details.BackColor=$ColorFooter;$Details.Visible=$false
$Surface.Controls.Add($Details)

$Log=New-Object Windows.Forms.TextBox
$Log.AccessibleName='安装日志'
$Log.Multiline=$true;$Log.ReadOnly=$true;$Log.ScrollBars='Vertical'
$Log.BackColor=$ColorCard;$Log.ForeColor=$ColorText
$Log.SetBounds(36,41,628,106)
$Log.Text="等待安装。`r`n"
$Details.Controls.Add($Log)

function SetDetailsVisible([bool]$Expanded){
 $scale=$Form.ClientSize.Width / 700
 $height=[int][math]::Round($FormHeight * $scale)
 if($Expanded){
  $height=[int][math]::Round(($FormHeight+168) * $scale)
  $BtnDetails.Text='▾ 运行详情'
 }else{$BtnDetails.Text='▸ 运行详情'}
 $Details.Visible=$Expanded
 $Surface.Height=$height
 $screen=[Windows.Forms.Screen]::FromControl($Form).WorkingArea
 $frame=$Form.Height-$Form.ClientSize.Height
 $Form.ClientSize=New-Object Drawing.Size($Form.ClientSize.Width,[math]::Min($height,$screen.Height-$frame))
 if($Form.Bottom -gt $screen.Bottom){$Form.Top=$screen.Bottom-$Form.Height}
 if(-not $Expanded){$Form.AutoScrollPosition=New-Object Drawing.Point(0,0)}
}
$BtnDetails.Add_Click({SetDetailsVisible (-not $Details.Visible)})

$BtnExportYaml=NewButton $Details '导出代理规则' 36 3 126 30
$BtnExportYaml.Add_Click({
 try{
  $px=$QuickProxy.Text.Trim()
  if(-not $px -or $px.Contains('"')){throw '请先填写代理或导入代理文件。'}
  $save=New-Object Windows.Forms.SaveFileDialog
  try{
   $save.Filter='代理规则 (*.yaml)|*.yaml'
   $save.FileName='Claude-Portable-Rules.yaml'
   if($save.ShowDialog($Form) -eq 'OK'){
    $proxyArg=if(Test-Path -LiteralPath $px){'-ProxyFile "'+$px+'"'}else{'-ProxyLine "'+$px+'"'}
    RunWorker (Join-Path $PSScriptRoot 'Runner.ps1') ('-Command export-clash-yaml '+$proxyArg+' -YamlPath "'+$save.FileName+'"')
   }
  }finally{$save.Dispose()}
 }catch{$null=[Windows.Forms.MessageBox]::Show($Form,$_.Exception.Message)}
})
$BtnClear=NewButton $Details '清空' 433 3 65 30
$BtnClear.Add_Click({$Log.Clear()})
$BtnCopy=NewButton $Details '复制' 506 3 65 30
$BtnCopy.Add_Click({if($Log.Text){[Windows.Forms.Clipboard]::SetText($Log.Text)}})
$BtnSave=NewButton $Details '另存为' 579 3 85 30
$BtnSave.Add_Click({
 $save=New-Object Windows.Forms.SaveFileDialog
 try{
  $save.Filter='文本日志 (*.txt)|*.txt';$save.FileName='Claude-Portable-Log.txt'
  if($save.ShowDialog($Form) -eq 'OK'){[IO.File]::WriteAllText($save.FileName,$Log.Text,[Text.Encoding]::UTF8)}
 }catch{$null=[Windows.Forms.MessageBox]::Show($Form,$_.Exception.Message)}
 finally{$save.Dispose()}
})

# ----------------- Real-Time Async Output Queue & Worker Engine -----------------
$script:Worker=$null
$script:CurrentLogFile=$null
$script:LastReadCount=0
$script:TargetProgress=0
$script:IsAborting=$false

function SetDeployState([bool]$running){
 if($running){
  $BtnDeploy.Text='正在安装…'
  $BtnDeploy.BackColor=[Drawing.Color]::FromArgb(148,163,184)
  $BtnDeploy.Enabled=$false;$BtnDeploy.Cursor=[Windows.Forms.Cursors]::Default
  
  $BtnAbort.Text=if($script:Deploying){'中断安装'}else{'重置与修复'}
  $BtnAbort.BackColor=[Drawing.Color]::FromArgb(220,38,38)
  $BtnAbort.ForeColor=[Drawing.Color]::White
  $BtnAbort.Enabled=$script:Deploying;$BtnAbort.Cursor=[Windows.Forms.Cursors]::Hand
  
  $QuickProxy.ReadOnly=$true;$QuickPath.ReadOnly=$true;$QuickWorkspace.ReadOnly=$true
  $BtnBrowsePath.Enabled=$false;$BtnBrowseWs.Enabled=$false;$BtnPickFile.Enabled=$false;$BtnExportYaml.Enabled=$false
 } else {
  $BtnDeploy.Text='开始安装'
  $BtnDeploy.BackColor=$ColorPrimary
  $BtnDeploy.Enabled=$true;$BtnDeploy.Cursor=[Windows.Forms.Cursors]::Hand
  
  $BtnAbort.Text='重置与修复'
  $BtnAbort.BackColor=[Drawing.Color]::FromArgb(241,245,249)
  $BtnAbort.ForeColor=[Drawing.Color]::FromArgb(71,85,105)
  $BtnAbort.Enabled=$true;$BtnAbort.Cursor=[Windows.Forms.Cursors]::Hand
  
  $QuickProxy.ReadOnly=$false;$QuickPath.ReadOnly=$false;$QuickWorkspace.ReadOnly=$false
  $BtnBrowsePath.Enabled=$true;$BtnBrowseWs.Enabled=$true;$BtnPickFile.Enabled=$true;$BtnExportYaml.Enabled=$true
 }
}

function ClearInstallationRecord([string]$Name){
 if($Name -notin @('Claude-Portable','Claude-Portable-Test')){throw '无法确认安装实例。'}
 $records=Join-Path $Project 'instances'
 $manifestPath=Join-Path $records ($Name+'.json')
 $registration=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*' -ErrorAction SilentlyContinue |
  Where-Object DistributionName -eq $Name
 if($registration){
  if(-not(Test-Path -LiteralPath $manifestPath -PathType Leaf)){throw '找不到对应的安装记录，无法安全重置。'}
  $manifest=Get-Content -Raw -LiteralPath $manifestPath -Encoding UTF8 | ConvertFrom-Json
  $recorded=[IO.Path]::GetFullPath([string]$manifest.directory).TrimEnd('\')
  $registered=([string]$registration.BasePath -replace '^\\\\\?\\','').TrimEnd('\')
  if($manifest.name -ne $Name -or $registered -ne $recorded){throw '安装记录与当前实例路径不一致。'}
  $backendConfig=Join-Path $recorded ('app\instances\'+$Name+'-backend.json')
  if(Test-Path -LiteralPath $backendConfig){
   try{
    $controlPort=[int](Get-Content -Raw -LiteralPath $backendConfig -Encoding UTF8|ConvertFrom-Json).controlPort
    if($controlPort){Invoke-RestMethod -Uri ('http://127.0.0.1:'+$controlPort+'/api/backend/shutdown') -Method Post -Headers @{'X-CP-Control'='1'} -ContentType 'application/json' -Body '{}' -TimeoutSec 5 -ErrorAction Stop|Out-Null;Start-Sleep -Seconds 2}
   }catch{}
  }
  $backendHost=Join-Path $recorded 'app\windows\ClaudePortableBackend.exe'
  $nodePath=Join-Path $recorded 'app\runtime\node.exe'
  foreach($running in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue|Where-Object {
   ($_.Name -eq 'ClaudePortableBackend.exe' -and $_.ExecutablePath -eq $backendHost) -or
   ($_.Name -eq 'node.exe' -and $_.ExecutablePath -eq $nodePath -and $_.CommandLine -like '*backend.js*')
  })){try{Stop-Process -Id $running.ProcessId -Force -ErrorAction SilentlyContinue}catch{}}
  $process=Start-Process -FilePath "$env:SystemRoot\System32\wsl.exe" -ArgumentList @('--unregister',$Name) -WindowStyle Hidden -PassThru
  try{
   $null=$process.Handle
   if(-not $process.WaitForExit(15000)){
    $process.Kill()
    throw '重置操作超时，请稍后重试。'
   }
   if($process.ExitCode -ne 0){throw '未能重置当前安装。'}
  }finally{$process.Dispose()}
 }
 foreach($suffix in @('.json','-anchor.json','-host.json','-web.json','-backend.json','-backend.lock.json')){
  $file=Join-Path $records ($Name+$suffix)
  if(Test-Path -LiteralPath $file -PathType Leaf){Remove-Item -LiteralPath $file -Force}
 }
}

function CleanAndRepairEnvironment([string]$Reason='用户主动请求'){
 $script:IsAborting=$true
 $ts=Get-Date -Format 'HH:mm:ss'
 $Log.AppendText("[$ts] [清理] 正在重置当前安装 ($Reason)...`r`n")

 # 1. 终止正在执行的后台部署任务及所有子进程
 if($script:Worker -and -not $script:Worker.HasExited){
  $Log.AppendText("[$((Get-Date -Format 'HH:mm:ss'))] [清理] 正在终止后台运行中的任务进程...`r`n")
  try {
   $workerId=$script:Worker.Id
   $children=@(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.ParentProcessId -eq $workerId })
   foreach($c in $children){
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.ParentProcessId -eq $c.ProcessId } | ForEach-Object {
     try{Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}catch{}
    }
    try{Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue}catch{}
   }
   Stop-Process -Id $workerId -Force -ErrorAction SilentlyContinue
  } catch {}
  try{$script:Worker.Dispose()}catch{}
  $script:Worker=$null
 }

 try{
  ClearInstallationRecord (ResolveInstanceName)
  $Log.AppendText("[完成] 已重置当前安装记录。`r`n")
 }catch{
  $Log.AppendText("[失败] $($_.Exception.Message)`r`n")
  $null=[Windows.Forms.MessageBox]::Show($Form,$_.Exception.Message,'重置未完成')
 }

 if($script:CurrentLogFile -and (Test-Path -LiteralPath $script:CurrentLogFile)){
  try{Remove-Item -LiteralPath $script:CurrentLogFile -Force -ErrorAction SilentlyContinue}catch{}
 }
 $script:CurrentLogFile=$null

 # 6. UI 状态复位
 $ProgBar.Value=0
 $script:TargetProgress=0
 $ProgLabel.Text='已就绪'
 $StageLabel.Text='等待安装'
 $ProgLabel.ForeColor=$ColorMuted


 SetDeployState $false
 $script:IsAborting=$false
}

function StopWorker([string]$Reason='用户主动中断'){
 CleanAndRepairEnvironment $Reason
}

function RunWorker([string]$Script,[string]$Arguments,[string]$InputData=''){
 if($script:Worker -and -not $script:Worker.HasExited){[Windows.Forms.MessageBox]::Show('当前有一项任务正在运行，请等待完成。');return}
 
 $script:CurrentLogFile=Join-Path $env:TEMP ("cp-log-" + [Guid]::NewGuid().ToString('N') + ".log")
 $script:LastReadCount=0
 $script:IsAborting=$false

 $p=New-Object Diagnostics.Process
 $p.StartInfo=New-Object Diagnostics.ProcessStartInfo
 $p.StartInfo.FileName=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
 $p.StartInfo.Arguments='-NoProfile -ExecutionPolicy Bypass -File "'+$Script+'" '+$Arguments+' -LogFile "'+$script:CurrentLogFile+'"'
 $p.StartInfo.UseShellExecute=$false;$p.StartInfo.CreateNoWindow=$true
 $p.StartInfo.RedirectStandardInput=$true
 $p.StartInfo.RedirectStandardError=$true

 $null=$p.Start()
 if($InputData){$p.StandardInput.Write($InputData)}
 $p.StandardInput.Close()
 $script:Worker=$p
 $script:WorkerError=$p.StandardError.ReadToEndAsync()
 $script:Deploying=$Arguments.StartsWith('-Command deploy ')
 $StageLabel.Text=if($script:Deploying){'正在准备安装'}else{'正在导出规则'}
 SetDeployState $true
 $Log.AppendText("[$((Get-Date -Format 'HH:mm:ss'))] >>> 正在启动任务，实时处理中...`r`n")
}

$Timer=New-Object Windows.Forms.Timer;$Timer.Interval=100
$Timer.Add_Tick({
 if($script:CurrentLogFile -and (Test-Path -LiteralPath $script:CurrentLogFile)){
  try{
   $lines=@(Get-Content -LiteralPath $script:CurrentLogFile -Encoding UTF8)
   if($lines.Count -gt $script:LastReadCount){
    for($i=$script:LastReadCount; $i -lt $lines.Count; $i++){
     $line = $lines[$i]
     $Log.AppendText($line + "`r`n")
     if(-not $script:Deploying){continue}
     if($line -match '\[([1-7])/7\]'){
      $StageLabel.Text=@('正在准备环境','正在准备运行环境','正在配置网络','正在连接网络','正在检查运行组件','正在检查系统','正在创建快捷方式')[[int]$matches[1]-1]
     }
     if($line -match '进度\s+(\d+)%'){
      $script:TargetProgress = [math]::Max($script:TargetProgress,[int]$matches[1])
     } elseif($line -match '\[1/7\]\s+正在初始化'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 8)
     } elseif($line -match '\[1/7\]\s+正在解压'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 15)
     } elseif($line -match '\[1/7\]\s+核心组件写入'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 45)
     } elseif($line -match '\[2/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 55)
     } elseif($line -match '\[3/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 68)
     } elseif($line -match '\[4/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 82)
     } elseif($line -match '\[5/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 90)
     } elseif($line -match '\[6/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 95)
     } elseif($line -match '\[7/7\]'){
      $script:TargetProgress = [math]::Max($script:TargetProgress, 98)
     } elseif($line -match '\[完成\]'){
      $script:TargetProgress = 99
     }
    }
    $script:LastReadCount=$lines.Count
   }
  }catch{}
 }
 if($ProgBar.Value -lt $script:TargetProgress){
  $ProgBar.Value = [math]::Min(100, $ProgBar.Value + 1)
  $ProgLabel.Text = "$($ProgBar.Value)%"
 }
 if($script:Worker -and $script:Worker.HasExited){
  if($script:IsAborting){
   return
  }
  $exitCode=$script:Worker.ExitCode
  if($exitCode -ne 0){
   $errText=$script:WorkerError.GetAwaiter().GetResult()
   if($errText){$Log.AppendText("[$((Get-Date -Format 'HH:mm:ss'))] [异常] $errText`r`n")}
   $StageLabel.Text=if($script:Deploying){'安装未完成'}else{'规则导出失败'}
   $script:TargetProgress=$ProgBar.Value
   $ProgLabel.ForeColor = [Drawing.Color]::FromArgb(220, 38, 38)
  } elseif($script:Deploying) {
   $StageLabel.Text = '安装完成'
   $ProgBar.Value = 100
   $ProgLabel.Text = '100%'
  }
  $script:Worker.Dispose();$script:Worker=$null
  $timestamp=Get-Date -Format 'HH:mm:ss'
  if($exitCode -eq 0 -and $script:Deploying){
   $Log.AppendText("[$timestamp] [完成] 部署成功！桌面已生成「Claude 窗口」「Claude 工作空间」「Claude 工作台」快捷方式，当前安装包已可关闭并删除。后续日常使用请直接双击桌面图标。`r`n")
   [Windows.Forms.MessageBox]::Show('部署成功！桌面已生成「Claude 窗口」「Claude 工作空间」「Claude 工作台」快捷方式。' + "`r`n`r`n" + '后续所有日常操作均在桌面图标内完成，当前安装包已可关闭并删除。', '安装完成', [Windows.Forms.MessageBoxButtons]::OK, [Windows.Forms.MessageBoxIcon]::Information)
  } elseif($exitCode -eq 0){
   $StageLabel.Text='规则已导出'
  } else {
   $Log.AppendText("[$timestamp] [状态] 任务退出，状态码: $exitCode`r`n")
  }
  if($script:CurrentLogFile -and (Test-Path -LiteralPath $script:CurrentLogFile)){
   try{Remove-Item -LiteralPath $script:CurrentLogFile -Force}catch{}
  }
  $script:CurrentLogFile=$null
  SetDeployState $false
  if($exitCode -ne 0){SetDetailsVisible $true}
 }
})
$Timer.Start()

$Form.Add_FormClosing({param($s,$e)
 if($script:Worker -and -not $script:Worker.HasExited){
  $confirm=[Windows.Forms.MessageBox]::Show('当前正在执行部署任务，是否确认中断部署并退出向导？','确认退出',[Windows.Forms.MessageBoxButtons]::YesNo,[Windows.Forms.MessageBoxIcon]::Question)
  if($confirm -eq [Windows.Forms.DialogResult]::Yes){
   if($script:Deploying){StopWorker '关闭窗口中断'}else{$script:Worker.Kill()}
  } else {
   $e.Cancel=$true
  }
 }
})

$Form.Add_Shown({
 SetDetailsVisible $false
 $QuickProxy.Focus()
 $Log.SelectionStart=$Log.Text.Length;$Log.SelectionLength=0
 if($env:CP_SCREENSHOT_PATH){
  $Form.Refresh()
  Start-Sleep -Milliseconds 450
  $bmp=New-Object Drawing.Bitmap($Form.Width,$Form.Height)
  $Form.DrawToBitmap($bmp,(New-Object Drawing.Rectangle(0,0,$Form.Width,$Form.Height)))
  $bmp.Save($env:CP_SCREENSHOT_PATH,[Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  $Form.Close()
 }
})

$null=$Form.ShowDialog();$Timer.Stop();$Timer.Dispose()
