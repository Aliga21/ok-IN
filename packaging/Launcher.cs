using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Launcher
{
    [STAThread]
    static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try
        {
            var start = new ProcessStartInfo(Path.Combine(root, @"runtime\pythonw.exe"), "-s main.py");
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            using (var process = Process.Start(start))
            {
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "ok-IN", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
