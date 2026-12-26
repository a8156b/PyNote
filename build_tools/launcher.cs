// PyNote 单文件启动器：首次运行把内置的便携版解压到 LocalAppData，之后直接启动。
// 使用 .NET Framework 自带的 csc.exe 编译，不依赖 PyInstaller 的单文件自解压。
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("PyNote")]
[assembly: AssemblyDescription("PyNote - local OneNote-style notebook")]
[assembly: AssemblyProduct("PyNote")]
[assembly: AssemblyCompany("PyNote")]
[assembly: AssemblyCopyright("For personal use")]
[assembly: AssemblyVersion("1.8.0.0")]
[assembly: AssemblyFileVersion("1.8.0.0")]

internal static class Program
{
    private const string AppVersion = "1.8.0.0";

    [STAThread]
    private static void Main()
    {
        string root = ChooseRoot();
        string appDir = Path.Combine(root, "app");
        string exePath = Path.Combine(appDir, "PyNote.exe");
        string markerPath = Path.Combine(root, "version.txt");

        try
        {
            if (!IsReady(exePath, markerPath))
            {
                using (SplashForm splash = new SplashForm())
                {
                    splash.Show();
                    Application.DoEvents();
                    try
                    {
                        Install(root, appDir);
                    }
                    finally
                    {
                        splash.Close();
                    }
                }
            }
            Launch(appDir, exePath);
        }
        catch (Exception error)
        {
            try
            {
                File.AppendAllText(
                    Path.Combine(Path.GetTempPath(), "PyNote-launcher-error.log"),
                    DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + error + "\r\n");
            }
            catch
            {
                // 忽略日志错误
            }
            MessageBox.Show(
                "PyNote 启动失败：\r\n" + error.Message,
                "PyNote",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error);
        }
    }

    private static string ChooseRoot()
    {
        string overrideDir = Environment.GetEnvironmentVariable("PYNOTE_INSTALL_DIR");
        if (!String.IsNullOrEmpty(overrideDir))
        {
            return Path.GetFullPath(overrideDir);
        }

        string local = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "PyNote");
        string profile = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            "PyNote");
        string besideExe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "PyNoteApp");
        string[] candidates = new string[] { local, profile, besideExe };
        foreach (string candidate in candidates)
        {
            if (CanWrite(candidate))
            {
                return candidate;
            }
        }
        throw new IOException("找不到可写的安装目录，请把 PyNote.exe 放到有写入权限的文件夹后重试。");
    }

    private static bool CanWrite(string directory)
    {
        try
        {
            Directory.CreateDirectory(directory);
            string probe = Path.Combine(directory, ".pynote-write-test");
            File.WriteAllText(probe, "ok");
            File.Delete(probe);
            return true;
        }
        catch
        {
            return false;
        }
    }

    private static bool IsReady(string exePath, string markerPath)
    {
        if (!File.Exists(exePath) || !File.Exists(markerPath))
        {
            return false;
        }
        try
        {
            return File.ReadAllText(markerPath).Trim() == AppVersion;
        }
        catch
        {
            return false;
        }
    }

    private static void Install(string root, string appDir)
    {
        Directory.CreateDirectory(root);
        string staging = Path.Combine(root, "app.tmp");
        if (Directory.Exists(staging))
        {
            Directory.Delete(staging, true);
        }
        Directory.CreateDirectory(staging);

        string payloadPath = Path.Combine(root, "payload.zip");
        try
        {
            using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("PyNoteApp.zip"))
            {
                if (resource == null)
                {
                    throw new InvalidOperationException("内置安装包缺失，请重新下载 PyNote.exe。");
                }
                using (FileStream output = File.Create(payloadPath))
                {
                    resource.CopyTo(output);
                }
            }
            ZipFile.ExtractToDirectory(payloadPath, staging);
        }
        finally
        {
            try
            {
                if (File.Exists(payloadPath))
                {
                    File.Delete(payloadPath);
                }
            }
            catch
            {
                // 临时文件删不掉不影响启动
            }
        }

        if (!File.Exists(Path.Combine(staging, "PyNote.exe")))
        {
            throw new InvalidOperationException("安装包不完整，缺少 PyNote.exe。");
        }
        if (Directory.Exists(appDir))
        {
            Directory.Delete(appDir, true);
        }
        for (int attempt = 0; attempt < 60; attempt++)
        {
            try
            {
                Directory.Move(staging, appDir);
                break;
            }
            catch (Exception)
            {
                // 杀毒软件刚扫描完新解压的文件时可能短暂占用目录。
                if (attempt == 59)
                {
                    throw;
                }
                System.Threading.Thread.Sleep(250);
            }
        }
        File.WriteAllText(Path.Combine(root, "version.txt"), AppVersion);
    }

    private static void Launch(string appDir, string exePath)
    {
        if (!File.Exists(exePath))
        {
            throw new FileNotFoundException("找不到已安装的 PyNote.exe。", exePath);
        }
        ProcessStartInfo startInfo = new ProcessStartInfo(exePath);
        startInfo.WorkingDirectory = appDir;
        startInfo.UseShellExecute = true;
        Process.Start(startInfo);
    }
}

internal sealed class SplashForm : Form
{
    public SplashForm()
    {
        Text = "PyNote";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        Size = new Size(380, 150);
        BackColor = Color.FromArgb(119, 25, 170);
        ShowInTaskbar = true;

        Label label = new Label();
        label.Text = "PyNote 正在准备…\r\n首次启动需要一点点时间";
        label.ForeColor = Color.White;
        label.Font = new Font("Microsoft YaHei UI", 10F);
        label.TextAlign = ContentAlignment.MiddleCenter;
        label.Dock = DockStyle.Fill;
        Controls.Add(label);
    }
}
