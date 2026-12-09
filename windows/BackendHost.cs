using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;

internal static class ClaudePortableBackendHost
{
    private static readonly object LogLock = new object();

    private static void Append(string file, string text)
    {
        try
        {
            lock (LogLock)
            {
                if (File.Exists(file) && new FileInfo(file).Length > 5 * 1024 * 1024)
                {
                    try { File.Copy(file, file + ".1", true); } catch { }
                    try { File.WriteAllText(file, ""); } catch { }
                }
                File.AppendAllText(file, "[" + DateTime.Now.ToString("HH:mm:ss") + "] " + text + Environment.NewLine, Encoding.UTF8);
            }
        }
        catch { }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string name = "Claude-Portable";
        for (int i = 0; i < args.Length - 1; i++)
        {
            if (string.Equals(args[i], "--instance", StringComparison.OrdinalIgnoreCase))
            {
                name = args[i + 1];
            }
        }
        if (!System.Text.RegularExpressions.Regex.IsMatch(name, "^Claude-Portable(-[A-Za-z0-9-]+)?$"))
        {
            return 2;
        }

        string windowsDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
        string appDir = Directory.GetParent(windowsDir).FullName;
        string node = Path.Combine(appDir, "runtime", "node.exe");
        string script = Path.Combine(appDir, "display", "backend.js");
        string logDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ClaudePortable", "logs");
        Directory.CreateDirectory(logDir);
        string logFile = Path.Combine(logDir, name + "-host.log");

        if (!File.Exists(node) || !File.Exists(script))
        {
            Append(logFile, "Backend host cannot find runtime or backend.js. base=" + windowsDir + " app=" + appDir + " node=" + node + " script=" + script);
            return 3;
        }

        bool created;
        using (var mutex = new Mutex(true, @"Local\ClaudePortableBackend-" + name, out created))
        {
            if (!created)
            {
                return 0;
            }
            try
            {
                while (true)
                {
                    Process process = null;
                    try
                    {
                        var info = new ProcessStartInfo(node)
                        {
                            Arguments = "\"" + script + "\" --instance \"" + name + "\" --parent-pid " + Process.GetCurrentProcess().Id,
                            WorkingDirectory = appDir,
                            UseShellExecute = false,
                            CreateNoWindow = true,
                            RedirectStandardOutput = true,
                            RedirectStandardError = true
                        };
                        process = new Process { StartInfo = info };
                        process.OutputDataReceived += delegate (object sender, DataReceivedEventArgs e)
                        {
                            if (e.Data != null) Append(logFile, e.Data);
                        };
                        process.ErrorDataReceived += delegate (object sender, DataReceivedEventArgs e)
                        {
                            if (e.Data != null) Append(logFile, e.Data);
                        };
                        process.Start();
                        process.BeginOutputReadLine();
                        process.BeginErrorReadLine();
                        process.WaitForExit();
                        if (process.ExitCode == 0)
                        {
                            return 0;
                        }
                        Append(logFile, "Backend exited with code " + process.ExitCode + "; restarting in 3 seconds.");
                    }
                    catch (Exception error)
                    {
                        Append(logFile, "Backend start failed: " + error.Message + "; retrying in 5 seconds.");
                    }
                    finally
                    {
                        if (process != null) process.Dispose();
                    }
                    Thread.Sleep(3000);
                }
            }
            finally
            {
                try { mutex.ReleaseMutex(); } catch { }
            }
        }
    }
}
