param([string]$ExpectedUserSid)
$ErrorActionPreference='Stop'
if($ExpectedUserSid -and [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne $ExpectedUserSid){Add-Type -AssemblyName System.Windows.Forms;[Windows.Forms.MessageBox]::Show('请使用原安装账号打开卸载工具，已停止操作。','卸载管理')|Out-Null;exit}
$script:UninstallEntryPath=$PSCommandPath
. (Join-Path $PSScriptRoot 'UninstallCore.ps1')
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$script:UninstallProject=Split-Path $PSScriptRoot -Parent
$script:Items=@();$script:Busy=$false;$script:Job=$null
$form=New-Object Windows.Forms.Form
$form.Text='卸载管理';$form.Size=New-Object Drawing.Size(880,670);$form.MinimumSize=New-Object Drawing.Size(740,550);$form.StartPosition='CenterScreen';$form.BackColor=[Drawing.ColorTranslator]::FromHtml('#F5F7F5');$form.Font=New-Object Drawing.Font('Microsoft YaHei UI',10)
$title=New-Object Windows.Forms.Label;$title.Text='卸载管理';$title.Font=New-Object Drawing.Font('Microsoft YaHei UI',23,[Drawing.FontStyle]::Bold);$title.SetBounds(25,20,600,46);$form.Controls.Add($title)
$hint=New-Object Windows.Forms.Label;$hint.Text='工作空间自动保留  ·  Claude-Dev 已保护';$hint.ForeColor=[Drawing.ColorTranslator]::FromHtml('#698073');$hint.SetBounds(28,73,790,25);$form.Controls.Add($hint)
$grid=New-Object Windows.Forms.DataGridView;$grid.SetBounds(27,110,807,268);$grid.Anchor='Top,Left,Right';$grid.BackgroundColor=[Drawing.Color]::White;$grid.BorderStyle='None';$grid.AllowUserToAddRows=$false;$grid.AllowUserToDeleteRows=$false;$grid.RowHeadersVisible=$false;$grid.SelectionMode='FullRowSelect';$grid.MultiSelect=$false;$grid.AutoSizeColumnsMode='Fill';$grid.RowTemplate.Height=37;$grid.EnableHeadersVisualStyles=$false;$grid.ColumnHeadersDefaultCellStyle.BackColor=[Drawing.ColorTranslator]::FromHtml('#EAF0EC');$grid.ColumnHeadersDefaultCellStyle.ForeColor=[Drawing.ColorTranslator]::FromHtml('#52695B');$grid.ColumnHeadersHeight=35;$grid.GridColor=[Drawing.ColorTranslator]::FromHtml('#E8EEE9');$grid.DefaultCellStyle.SelectionBackColor=[Drawing.ColorTranslator]::FromHtml('#E3EFE6');$grid.DefaultCellStyle.SelectionForeColor=[Drawing.Color]::Black
$check=New-Object Windows.Forms.DataGridViewCheckBoxColumn;$check.Name='Pick';$check.HeaderText='选择';$check.Width=55;$check.FillWeight=12;[void]$grid.Columns.Add($check)
foreach($column in @(@('Name','安装名称',48),@('Status','状态',22),@('Size','磁盘',19),@('Directory','安装位置',85))){$c=New-Object Windows.Forms.DataGridViewTextBoxColumn;$c.Name=$column[0];$c.HeaderText=$column[1];$c.FillWeight=[int]$column[2];$c.ReadOnly=$true;[void]$grid.Columns.Add($c)}
$form.Controls.Add($grid)
$refresh=New-Object Windows.Forms.Button;$refresh.Text='刷新';$refresh.SetBounds(27,391,85,36);$form.Controls.Add($refresh)
$browse=New-Object Windows.Forms.Button;$browse.Text='选择旧安装目录';$browse.SetBounds(124,391,150,36);$form.Controls.Add($browse)
$admin=New-Object Windows.Forms.Button;$admin.Text='管理员模式';$admin.SetBounds(286,391,120,36);$form.Controls.Add($admin)
$remove=New-Object Windows.Forms.Button;$remove.Text='卸载所选';$remove.SetBounds(674,391,160,36);$remove.Anchor='Top,Right';$remove.FlatStyle='Flat';$remove.BackColor=[Drawing.ColorTranslator]::FromHtml('#246B50');$remove.ForeColor=[Drawing.Color]::White;$form.Controls.Add($remove)
$status=New-Object Windows.Forms.Label;$status.Text='正在读取安装记录…';$status.SetBounds(27,439,807,25);$status.Anchor='Top,Left,Right';$form.Controls.Add($status)
$log=New-Object Windows.Forms.TextBox;$log.Multiline=$true;$log.ReadOnly=$true;$log.ScrollBars='Vertical';$log.BorderStyle='None';$log.BackColor=[Drawing.Color]::White;$log.SetBounds(27,475,807,133);$log.Anchor='Top,Bottom,Left,Right';$form.Controls.Add($log)
$progress=New-Object Windows.Forms.ProgressBar;$progress.SetBounds(27,466,807,4);$progress.Anchor='Top,Left,Right';$form.Controls.Add($progress)
$script:UninstallSnapshot=Join-Path $env:TEMP ('ClaudePortable-Uninstall-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $script:UninstallSnapshot | Out-Null
foreach($file in @('UninstallJob.ps1','UninstallCore.ps1','InstanceSafety.ps1')){Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $script:UninstallSnapshot}
try{Set-Location -LiteralPath $env:TEMP}catch{}
function SetUninstallRows($Rows){
 $script:Items=@($Rows);$grid.Rows.Clear()
 foreach($item in $script:Items){$label=if($item.Size -gt 0){$item.Size.ToString('0.00')+' GB'}else{'—'};$index=$grid.Rows.Add($false,$item.Name,$item.Status,$label,$item.Directory);$grid.Rows[$index].Tag=$item
  if(-not $item.CanRemove){$grid.Rows[$index].Cells['Pick'].ReadOnly=$true;$grid.Rows[$index].DefaultCellStyle.ForeColor=[Drawing.Color]::Gray;$grid.Rows[$index].Cells['Directory'].ToolTipText=$item.Reason}
 }
 $status.Text=if($script:Items.Count){'找到 '+$script:Items.Count+' 项。勾选需要移除的安装或残留。'}else{'没有找到可管理的安装。可以选择旧安装目录检查。'}
}
function RefreshUninstallRows {
 if($script:Busy){return}
 try{SetUninstallRows @(GetPortableRemovalInventory -Project $script:UninstallProject)}catch{$status.Text='读取失败：'+$_.Exception.Message}
}
$refresh.Add_Click({RefreshUninstallRows})
$browse.Add_Click({
 if($script:Busy){return}
 $picker=New-Object Windows.Forms.FolderBrowserDialog
 try{
  if($picker.ShowDialog($form) -ne 'OK'){return}
  $rows=@();$directory=$picker.SelectedPath
  foreach($file in @(Get-ChildItem -LiteralPath (Join-Path $directory 'app\instances') -Filter 'Claude-Portable*.json' -File -ErrorAction SilentlyContinue)){
   try{$data=Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8|ConvertFrom-Json;if($data.schema -ne 1 -or -not $data.directory){continue};$plan=GetPortableRemovalPlan -Name $data.name -Directory $directory -RecordRoots @((Join-Path $script:UninstallProject 'instances'));$rows+=[pscustomobject]@{Name=$plan.Name;Directory=$plan.Directory;Kind=$plan.Kind;Status='已核对';Size=0;Workspace=$plan.Workspace;CanRemove=$true;Reason='';RecordRoots=$plan.RecordRoots}}catch{}
  }
  if(-not $rows.Count){[Windows.Forms.MessageBox]::Show($form,'未找到可核对的安装记录。请选择包含 app 和运行磁盘的安装主目录。','检查目录','OK','Information')|Out-Null;return}
  $all=@($script:Items)+$rows;SetUninstallRows @($all|Sort-Object Name,Directory -Unique)
 }finally{$picker.Dispose()}
})
$admin.Add_Click({
 if($script:Busy){return}
 $identity=[Security.Principal.WindowsIdentity]::GetCurrent();$principal=New-Object Security.Principal.WindowsPrincipal($identity)
 if($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){$status.Text='当前已经是管理员模式。';return}
 try{
  $start=New-Object Diagnostics.ProcessStartInfo;$start.FileName=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe';$start.WorkingDirectory=$env:TEMP
  $start.Arguments=(@('-NoProfile','-ExecutionPolicy','Bypass','-WindowStyle','Hidden','-File',$script:UninstallEntryPath,'-ExpectedUserSid',$identity.User.Value)|ForEach-Object {QuoteNativeArgument $_}) -join ' '
  $start.UseShellExecute=$true;$start.Verb='runas';$start.WindowStyle='Hidden';[void][Diagnostics.Process]::Start($start);$form.Close()
 }catch{$status.Text='管理员模式未打开，可以继续使用当前窗口。'}
})
$remove.Add_Click({
 if($script:Busy){return};$grid.EndEdit()|Out-Null
 $selected=@($grid.Rows | Where-Object {$_.Cells['Pick'].Value -eq $true -and $_.Tag.CanRemove} | ForEach-Object {$_.Tag})
 if(-not $selected.Count){$status.Text='请先勾选需要卸载的项目。';return}
 $names=($selected | ForEach-Object {$_.Name+'  ·  '+$_.Directory}) -join "`r`n"
 $text="将移除以下安装及其中的登录、应用数据：`r`n`r`n"+$names+"`r`n`r`n工作空间文件会保留。是否继续？"
 if([Windows.Forms.MessageBox]::Show($form,$text,'确认卸载','YesNo','Warning') -ne 'Yes'){return}
 try{
  $request=Join-Path $script:UninstallSnapshot 'request.json';@{Project=$script:UninstallProject;Items=$selected}|ConvertTo-Json -Depth 8|Set-Content -LiteralPath $request -Encoding UTF8
  $start=New-Object Diagnostics.ProcessStartInfo;$start.FileName=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe';$start.WorkingDirectory=$script:UninstallSnapshot
  $start.Arguments=(@('-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $script:UninstallSnapshot 'UninstallJob.ps1'),'-RequestFile',$request)|ForEach-Object {QuoteNativeArgument $_}) -join ' '
  $start.UseShellExecute=$false;$start.CreateNoWindow=$true;$start.RedirectStandardOutput=$true;$start.RedirectStandardError=$true;$start.StandardOutputEncoding=New-Object Text.UTF8Encoding($false);$start.StandardErrorEncoding=New-Object Text.UTF8Encoding($false)
  $script:Job=[Diagnostics.Process]::Start($start);$script:JobOutput=$script:Job.StandardOutput.ReadToEndAsync();$script:JobError=$script:Job.StandardError.ReadToEndAsync();$script:Busy=$true
  $refresh.Enabled=$false;$browse.Enabled=$false;$admin.Enabled=$false;$remove.Enabled=$false;$grid.Enabled=$false;$status.Text='正在卸载，请稍候…';$log.Text='';$progress.Style='Marquee';$progress.MarqueeAnimationSpeed=25
 }catch{$status.Text='未能开始：'+$_.Exception.Message}
})
$timer=New-Object Windows.Forms.Timer;$timer.Interval=350
$timer.Add_Tick({
 if(-not $script:Busy -or -not $script:Job.HasExited){return}
 $output=$script:JobOutput.GetAwaiter().GetResult();$errorText=$script:JobError.GetAwaiter().GetResult();$failures=@();$lines=New-Object Collections.Generic.List[string]
 foreach($line in $output -split "`r?`n"){
  if($line.StartsWith('RESULT ')){try{$result=$line.Substring(7)|ConvertFrom-Json;if(-not $result.success){$failures+=$result;$lines.Add('未完成：'+$result.name+' — '+$result.error)}}catch{}}elseif($line){$lines.Add($line)}
 }
 $jobFailed=($script:Job.ExitCode -ne 0)
 if($jobFailed){$lines.Add('后台处理未正常完成，请刷新后检查剩余安装。')}
 $script:Job.Dispose();$script:Job=$null;$script:Busy=$false;$refresh.Enabled=$true;$browse.Enabled=$true;$admin.Enabled=$true;$remove.Enabled=$true;$grid.Enabled=$true
 $progress.Style='Continuous';$progress.Value=100;RefreshUninstallRows;$log.Text=$lines -join "`r`n";$status.Text=if($jobFailed -or $failures.Count){'有项目未完成，请查看下方结果后重试。'}else{'处理完成。工作空间文件已保留。'}
})
$timer.Start()
$form.Add_Shown({RefreshUninstallRows})
$form.Add_FormClosing({param($sender,$eventArgs)if($script:Busy){$eventArgs.Cancel=$true;$status.Text='正在处理，请等待卸载完成。'}})
try{[void]$form.ShowDialog()}finally{
 $timer.Stop();$timer.Dispose();$form.Dispose()
 $path=[IO.Path]::GetFullPath($script:UninstallSnapshot);$prefix=[IO.Path]::GetFullPath($env:TEMP).TrimEnd('\')+'\ClaudePortable-Uninstall-'
 if($path.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $path)){Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction SilentlyContinue}
}
