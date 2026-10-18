// ASSET one-click launcher.
//
// Compile both exes (from the repo root; Windows ships this compiler):
//   C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe ^
//     /out:Start-ASSET.exe /r:System.dll /r:System.Windows.Forms.dll scripts\launcher\AssetLauncher.cs
//   (repeat with /out:Stop-ASSET.exe)
//
// Behaviour is chosen by the exe's own file name:
//   Start-ASSET.exe  -> scripts\start-asset.ps1  (API :8000 + web :3000 + ngrok)
//   Stop-ASSET.exe   -> scripts\stop-asset.ps1   (free ports, stop tunnel)
//
// The public ngrok domain is baked in; pass an alternative as the first
// exe argument. Admin bootstrap: none by default (safe for public links);
// set the ASSET_ADMIN_EMAIL environment variable to opt in locally.
// Every run records what it attempted in %LOCALAPPDATA%\Temp\asset_launcher_diag.txt.

using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class AssetLauncher
{
    private const string DefaultDomain = "cardboard-matter-thespian.ngrok-free.dev";
    private const string DiagFileName = "asset_launcher_diag.txt";

    [STAThread]
    private static int Main(string[] args)
    {
        string isStartArg;
        string root = FindRepoRoot(AppDomain.CurrentDomain.BaseDirectory);
        bool isStart = Path.GetFileNameWithoutExtension(
            Application.ExecutablePath).StartsWith("Start", StringComparison.OrdinalIgnoreCase);

        string script = root == null
            ? ""
            : Path.Combine(root, "scripts", isStart ? "start-asset.ps1" : "stop-asset.ps1");
        string arguments = root == null
            ? ""
            : "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\""
                + (isStart ? BuildStartArgs(args) : "");

        int result;
        string error = null;
        if (root == null)
        {
            error = "Couldn't find scripts\\"
                + (isStart ? "start-asset.ps1" : "stop-asset.ps1")
                + ".\n\nKeep this exe in the ASSET folder.";
            result = 1;
        }
        else if (!File.Exists(script))
        {
            error = "File not found: " + script;
            result = 1;
        }
        else
        {
            string powershell = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.System),
                "WindowsPowerShell\\v1.0\\powershell.exe");
            if (!File.Exists(powershell))
            {
                powershell = "powershell.exe";
            }

            var psi = new ProcessStartInfo
            {
                FileName = powershell,
                Arguments = arguments,
                WorkingDirectory = root,
                UseShellExecute = true,
            };
            try
            {
                Process.Start(psi);
                result = 0;
            }
            catch (Exception ex)
            {
                error = "Could not launch PowerShell: " + ex.Message
                    + "\n\nRun scripts\\" + (isStart ? "start-asset.ps1" : "stop-asset.ps1")
                    + " manually instead.";
                result = 1;
            }
        }

        isStartArg = isStart ? "start" : "stop";
        WriteDiagnostics(isStartArg, root, script, arguments, error);
        if (root == null || !File.Exists(script) || result != 0)
        {
            if (error != null && root != null)
            {
                MessageBox.Show(error, "ASSET", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
        return result;
    }

    private static void WriteDiagnostics(string mode, string root, string script, string arguments, string error)
    {
        try
        {
            string text = "mode=" + mode + (root == null ? "\nroot=NULL" : "\nroot=" + root)
                + "\nscript=" + script
                + "\nargs=" + arguments
                + (error == null ? "\nresult=ok" : "\nerror=" + error)
                + "\n";
            File.WriteAllText(Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Temp",
                DiagFileName), text);
        }
        catch { /* diagnostics are best-effort */ }
    }

    private static string BuildStartArgs(string[] args)
    {
        string domain = DefaultDomain;
        if (args.Length > 0 && !string.IsNullOrWhiteSpace(args[0]))
        {
            domain = args[0].Trim();
        }

        string adminValue = Environment.GetEnvironmentVariable("ASSET_ADMIN_EMAIL");
        string admin = adminValue == null ? "" : adminValue.Trim();
        // -NoAdmin by default: a spawned "-AdminEmail \"\"" can lose the empty
        // argument. Trusted local bootstrap opt-in: ASSET_ADMIN_EMAIL env var.
        if (admin.Length > 0)
        {
            return " -Domain \"" + domain + "\" -AdminEmail \"" + admin + "\" -Clean";
        }
        return " -Domain \"" + domain + "\" -NoAdmin -Clean";
    }

    /// <summary>Walk up until the folder that contains scripts\start-asset.ps1.</summary>
    private static string FindRepoRoot(string start)
    {
        var dir = new DirectoryInfo(start);
        for (int i = 0; i < 6 && dir != null; i++)
        {
            if (File.Exists(Path.Combine(dir.FullName, "scripts", "start-asset.ps1")))
            {
                return dir.FullName;
            }
            dir = dir.Parent;
        }
        return null;
    }
}
