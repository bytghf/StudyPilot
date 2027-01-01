// Windows launcher for the existing local StudyPilot project. No second learning database.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Reflection;

[assembly: AssemblyTitle("StudyPilot")]
[assembly: AssemblyProduct("StudyPilot")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class StudyPilotDesktop
{
    static readonly string Home = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Root = Path.Combine(Home, "DeepTutor-1.7.7");
    static readonly string Python = Path.Combine(Root, @".venv\Scripts\python.exe");
    static readonly string Launcher = Path.Combine(Root, @".vscode\studypilot.py");
    const string Address = "http://127.0.0.1:3783/chat";

    static string Edge()
    {
        foreach (var location in new[] { Environment.SpecialFolder.ProgramFilesX86,
                                         Environment.SpecialFolder.ProgramFiles,
                                         Environment.SpecialFolder.LocalApplicationData })
        {
            string dir = Environment.GetFolderPath(location);
            if (String.IsNullOrEmpty(dir)) continue;
            string edge = Path.Combine(dir, @"Microsoft\Edge\Application\msedge.exe");
            if (File.Exists(edge)) return edge;
        }
        return null;
    }

    static ProcessStartInfo Service(string action)
    {
        return new ProcessStartInfo {
            FileName = Python, WorkingDirectory = Root,
            Arguments = "-I -B -X utf8 \"" + Launcher + "\" " + action + " --no-browser",
            UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden
        };
    }

    static int Run(string action)
    {
        using (var proc = Process.Start(Service(action)))
        {
            if (!proc.WaitForExit(300000)) return 2;
            return proc.ExitCode;
        }
    }

    static void OpenWindow()
    {
        var edge = Edge();
        if (edge == null) {
            Process.Start(new ProcessStartInfo(Address) { UseShellExecute = true });
            return;
        }
        Process.Start(new ProcessStartInfo {
            FileName = edge, UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(edge),
            Arguments = "--app=" + Address
        });
    }

    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--check";
        if (!File.Exists(Python) || !File.Exists(Launcher)) {
            if (!check) MessageBox.Show("请在原 StudyPilot 文件夹内启动。要放到桌面，请创建快捷方式。", "StudyPilot");
            return 3;
        }
        if (check) return Edge() == null ? 4 : Run("check");
        bool acquired;
        using (var single = new Mutex(true, @"Local\StudyPilot-DeepSeek-Desktop-Opening", out acquired))
        {
            if (!acquired) return 0;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            int code = 1;
            using (var form = new Form {
                Text = "StudyPilot", StartPosition = FormStartPosition.CenterScreen,
                FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
                MinimizeBox = false, BackColor = Color.White, ClientSize = new Size(390, 154),
                AutoScaleMode = AutoScaleMode.Dpi, Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath)
            })
            {
                form.Controls.Add(new Label {
                    Text = "StudyPilot", AutoSize = true, Location = new Point(22, 20),
                    Font = new Font("Segoe UI", 18, FontStyle.Bold), ForeColor = Color.FromArgb(26, 58, 80)
                });
                var status = new Label {
                    Text = "正在连接本机学习库…", AutoSize = true, Location = new Point(25, 70),
                    Font = new Font("Microsoft YaHei UI", 10), ForeColor = Color.FromArgb(71, 85, 105)
                };
                form.Controls.Add(status);
                form.Controls.Add(new ProgressBar {
                    Location = new Point(27, 112), Size = new Size(336, 6),
                    Style = ProgressBarStyle.Marquee, MarqueeAnimationSpeed = 22
                });
                form.Shown += async delegate {
                    try {
                        int result = await Task.Run(() => Run("start"));
                        if (form.IsDisposed) return;
                        if (result != 0) {
                            string log = Path.Combine(Home, @"data\launcher01\运行状态.txt");
                            string detail = File.Exists(log) ? File.ReadAllText(log) : "";
                            throw new Exception("服务尚未就绪。请查看项目里的“检查StudyPilot.cmd”。\n" + detail);
                        }
                        status.Text = "正在打开聊天窗口…";
                        OpenWindow();
                        code = 0;
                    }
                    catch (Exception error) {
                        if (!form.IsDisposed) MessageBox.Show(form, error.Message, "StudyPilot", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    }
                    finally { if (!form.IsDisposed) form.Close(); }
                };
                Application.Run(form);
            }
            return code;
        }
    }
}
