using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace ClaudePortableSetup
{
    static class Program
    {
        [STAThread]
        static void Main()
        {
            try
            {
                string baseDir = AppDomain.CurrentDomain.BaseDirectory;
                string scriptPath = Path.Combine(baseDir, "windows", "Wizard.ps1");
                if (!File.Exists(scriptPath))
                {
                    MessageBox.Show(
                        "未找到安装引导脚本:\n" + scriptPath + "\n\n请确保已完整解压安装包后再运行。",
                        "Claude Portable 安装程序",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                    return;
                }

                string psExe = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = psExe;
                psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + scriptPath + "\"";
                psi.WorkingDirectory = baseDir;
                // Single open-source edition: per-user install, never request elevation.
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;

                Process.Start(psi);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "启动安装向导失败:\n" + ex.Message,
                    "Claude Portable",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }
    }
}
