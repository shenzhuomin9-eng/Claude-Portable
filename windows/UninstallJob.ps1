param([Parameter(Mandatory=$true)][string]$RequestFile)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$OutputEncoding=[Console]::OutputEncoding
. (Join-Path $PSScriptRoot 'UninstallCore.ps1')
try{
 $request=Get-Content -LiteralPath $RequestFile -Raw -Encoding UTF8|ConvertFrom-Json
 $script:PortableRemovalProjectRoot=[string]$request.Project
 foreach($item in @($request.Items)){
  Write-Output ('正在处理：'+$item.Name)
  try{
   $plan=GetPortableRemovalPlan -Name $item.Name -Directory $item.Directory -Kind $item.Kind -RecordRoots @($item.RecordRoots)
   InvokePortableRemovalPlan $plan
   Write-Output ('RESULT '+(@{name=$item.Name;success=$true}|ConvertTo-Json -Compress))
  }catch{Write-Output ('RESULT '+(@{name=$item.Name;success=$false;error=$_.Exception.Message}|ConvertTo-Json -Compress))}
 }
}catch{Write-Output ('ERROR '+$_.Exception.Message);exit 1}
