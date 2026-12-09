using System;
using System.Diagnostics;
using System.Windows.Forms;

static class Program
{
    [STAThread]
    static void Main()
    {
        try
        {
            Process p = Process.Start(new ProcessStartInfo
            {
                FileName = "powershell.exe",
                Arguments = "-NoProfile -ExecutionPolicy Bypass -Command \"Restart-Service wslservice -Force; Start-Sleep -Milliseconds 500\"",
                WindowStyle = ProcessWindowStyle.Hidden,
                CreateNoWindow = true,
                UseShellExecute = false
            });
            bool finished = false;
            if (p != null)
            {
                finished = p.WaitForExit(15000) && p.ExitCode == 0;
            }

            if (finished)
            {
                MessageBox.Show(
                    "系统专用运行环境服务已重新启动。\n\n现在可以重新打开【一键安装向导.exe】继续安装。",
                    "修复完成",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information
                );
            }
            else
            {
                MessageBox.Show(
                    "本次未能重新启动系统专用运行环境服务。\n\n请确认已允许管理员权限，然后重试一次。",
                    "修复未完成",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning
                );
            }
        }
        catch (Exception)
        {
            MessageBox.Show(
                "本次未能重新启动系统专用运行环境服务。\n\n请确认已允许管理员权限，然后重试一次。",
                "修复未完成",
                MessageBoxButtons.OK,
                MessageBoxIcon.Warning
            );
        }
    }
}
