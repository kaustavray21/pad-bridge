// PadBridge.exe: starts the window with the Python that lies beside it.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("PadBridge")]
[assembly: AssemblyProduct("PadBridge")]

static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        string home = AppDomain.CurrentDomain.BaseDirectory;
        // Not `home`: adb keeps the folder it is started in, and then PadBridge cannot be updated.
        string data = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PadBridge");
        string module = args.Length > 0 && args[0] == "--uninstall"
            ? "-m padbridge.windows.installed"
            : "-m padbridge gui" + (args.Length > 0 && args[0] == "--hidden" ? " --hidden" : "");
        try
        {
            Directory.CreateDirectory(data);
            Process.Start(new ProcessStartInfo(Path.Combine(home, "python", "pythonw.exe"), "-I " + module)
            {
                UseShellExecute = false,
                WorkingDirectory = data,
            });
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("PadBridge could not start. Install it again.\n\n" + e.Message, "PadBridge");
            return 1;
        }
    }
}
