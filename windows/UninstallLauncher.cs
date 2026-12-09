using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class UninstallLauncher {
 [STAThread] static void Main(){
  Application.EnableVisualStyles();
  try{
   string root=AppDomain.CurrentDomain.BaseDirectory;
   string path=Path.Combine(root,"windows","Uninstall.ps1");
   if(!File.Exists(path))path=Path.Combine(root,"app","windows","Uninstall.ps1");
   if(!File.Exists(path))throw new Exception("未找到卸载工具文件，请保留完整的安装目录。");
   var start=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"WindowsPowerShell","v1.0","powershell.exe"));
   start.Arguments="-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \""+path+"\"";
   start.WorkingDirectory=Path.GetTempPath();start.UseShellExecute=false;start.CreateNoWindow=true;start.WindowStyle=ProcessWindowStyle.Hidden;
   Process.Start(start);
  }catch(Exception error){MessageBox.Show(error.Message,"卸载管理",MessageBoxButtons.OK,MessageBoxIcon.Information);}
 }
}
