using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace GuideRun
{
    static class Program
    {
        internal const string BaseUrl = "http://127.0.0.1:8765/";
        internal const string AppTitle = "跟跑助手 · GuideRun";
        internal static Process ServerProcess;
        internal static bool WeStartedServer;

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        private static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [STAThread]
        static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try { SetProcessDPIAware(); } catch { }

            bool created;
            using (var mutex = new Mutex(true, "Global\\GuideRunApp_2026", out created))
            {
                if (!created)
                {
                    BringExistingToFront();
                    return;
                }
                Application.Run(new MainForm());
                GC.KeepAlive(mutex);
            }
        }

        static void BringExistingToFront()
        {
            var h = FindWindow(null, AppTitle);
            if (h != IntPtr.Zero)
            {
                ShowWindow(h, 9); // SW_RESTORE
                SetForegroundWindow(h);
            }
        }

        internal static string AppRoot
        {
            get { return Path.GetDirectoryName(Application.ExecutablePath); }
        }

        internal static bool ServerReady()
        {
            try
            {
                using (var http = new HttpClient { Timeout = TimeSpan.FromSeconds(2) })
                {
                    var r = http.GetAsync(BaseUrl + "api/health").Result;
                    if (!r.IsSuccessStatusCode) return false;
                    var body = r.Content.ReadAsStringAsync().Result;
                    return body.IndexOf("guiderun", StringComparison.OrdinalIgnoreCase) >= 0;
                }
            }
            catch { return false; }
        }

        internal static void StartServer()
        {
            string root = AppRoot;
            string py = Path.Combine(root, @"runtime\python\python.exe");
            if (!File.Exists(py)) throw new Exception("缺少 runtime\\python\\python.exe（便携运行时）");

            var psi = new ProcessStartInfo
            {
                FileName = py,
                Arguments = "server_pc.py --port 8765 --no-browser",
                WorkingDirectory = root,
                CreateNoWindow = true,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";

            string logPath = Path.Combine(root, @"logs\server.log");
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(logPath));
            }
            catch { }

            ServerProcess = Process.Start(psi);
            if (ServerProcess != null)
            {
                ServerProcess.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    AppendLog(logPath, e.Data);
                };
                ServerProcess.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    AppendLog(logPath, e.Data);
                };
                try { ServerProcess.BeginOutputReadLine(); ServerProcess.BeginErrorReadLine(); } catch { }
            }
        }

        static readonly object _logLock = new object();

        static void AppendLog(string path, string line)
        {
            if (line == null) return;
            try
            {
                lock (_logLock)
                {
                    File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + line + "\r\n", Encoding.UTF8);
                }
            }
            catch { }
        }

        internal static bool WaitServer(int timeoutMs)
        {
            var sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                if (ServerReady()) return true;
                Thread.Sleep(350);
            }
            return false;
        }

        internal static void StopServer()
        {
            if (!WeStartedServer || ServerProcess == null) return;
            try
            {
                if (!ServerProcess.HasExited)
                {
                    ServerProcess.Kill();
                }
                ServerProcess.WaitForExit(3000);
            }
            catch { }
        }
    }

    class MainForm : Form
    {
        private WebView2 _web;
        private Panel _splash;
        private Label _splashText;
        private NotifyIcon _tray;
        private bool _reallyExit;
        private System.Windows.Forms.Timer _watchdog;
        private int _failStreak;

        public MainForm()
        {
            Text = Program.AppTitle;
            Width = 1440;
            Height = 940;
            MinimumSize = new Size(960, 640);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(8, 12, 18);
            ForeColor = Color.FromArgb(233, 242, 250);
            Font = new Font("Microsoft YaHei UI", 9f);
            DoubleBuffered = true;

            string ico = Path.Combine(Program.AppRoot, "app.ico");
            if (File.Exists(ico))
            {
                try { Icon = new Icon(ico); } catch { }
            }

            BuildSplash();
            BuildTray();

            Shown += OnShown;
            FormClosing += OnClosing;
            Resize += OnResize;
        }

        // 最小化改为「收进托盘」：WebView2 的主窗口一旦真的最小化，置顶小窗（Document PiP）会停止渲染变黑屏
        void OnResize(object sender, EventArgs e)
        {
            if (WindowState == FormWindowState.Minimized)
            {
                WindowState = FormWindowState.Normal;
                Hide();
                try
                {
                    _tray.ShowBalloonTip(2000, "跟跑助手",
                        "已收进托盘，置顶小窗继续显示；双击托盘图标打开主窗口。", ToolTipIcon.Info);
                }
                catch { }
            }
        }

        void BuildSplash()
        {
            _splash = new Panel { Dock = DockStyle.Fill, BackColor = Color.FromArgb(8, 12, 18) };
            var logo = new Label
            {
                Text = "◈",
                Font = new Font("Segoe UI", 46f),
                ForeColor = Color.FromArgb(0, 234, 255),
                AutoSize = true,
            };
            var title = new Label
            {
                Text = "跟跑助手",
                Font = new Font("Microsoft YaHei UI", 22f, FontStyle.Bold),
                ForeColor = Color.FromArgb(233, 242, 250),
                AutoSize = true,
            };
            _splashText = new Label
            {
                Text = "正在启动本地服务…",
                Font = new Font("Microsoft YaHei UI", 10f),
                ForeColor = Color.FromArgb(120, 136, 158),
                AutoSize = true,
            };
            _splash.Controls.Add(logo);
            _splash.Controls.Add(title);
            _splash.Controls.Add(_splashText);
            _splash.Resize += delegate
            {
                int cx = _splash.Width / 2;
                logo.Location = new Point(cx - logo.Width / 2, _splash.Height / 2 - 110);
                title.Location = new Point(cx - title.Width / 2, _splash.Height / 2 - 20);
                _splashText.Location = new Point(cx - _splashText.Width / 2, _splash.Height / 2 + 34);
            };
            Controls.Add(_splash);
        }

        void BuildTray()
        {
            _tray = new NotifyIcon();
            string ico = Path.Combine(Program.AppRoot, "app.ico");
            try { _tray.Icon = File.Exists(ico) ? new Icon(ico) : SystemIcons.Application; }
            catch { _tray.Icon = SystemIcons.Application; }
            _tray.Text = "跟跑助手";
            _tray.Visible = true;

            var menu = new ContextMenuStrip();
            menu.Items.Add("打开主窗口", null, delegate { RestoreWindow(); });
            menu.Items.Add("在系统浏览器打开（置顶小窗）", null, delegate { OpenInBrowser(); });
            menu.Items.Add("重启本地服务", null, delegate { RestartServer(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("退出并停止服务", null, delegate { ExitApp(); });
            _tray.ContextMenuStrip = menu;
            _tray.DoubleClick += delegate { RestoreWindow(); };
        }

        void RestoreWindow()
        {
            Show();
            WindowState = FormWindowState.Normal;
            Activate();
        }

        void OpenInBrowser()
        {
            try { Process.Start(new ProcessStartInfo(Program.BaseUrl) { UseShellExecute = true }); } catch { }
        }

        void RestartServer()
        {
            try
            {
                Program.StopServer();
                Thread.Sleep(400);
                Program.StartServer();
                Program.WeStartedServer = true;
                Program.WaitServer(15000);
                if (_web != null && _web.CoreWebView2 != null) _web.CoreWebView2.Reload();
                _tray.ShowBalloonTip(1500, "跟跑助手", "本地服务已重启", ToolTipIcon.Info);
            }
            catch { }
        }

        async void OnShown(object sender, EventArgs e)
        {
            // 1. 确保后端服务在跑
            bool wasRunning = Program.ServerReady();
            if (!wasRunning)
            {
                try
                {
                    Program.StartServer();
                    Program.WeStartedServer = true;
                }
                catch (Exception ex)
                {
                    MessageBox.Show(this, "无法启动本地服务。\r\n\r\n" + ex.Message +
                        "\r\n\r\n请确认程序目录下的 runtime\\python\\python.exe 存在（不要删 runtime 文件夹）。",
                        "跟跑助手", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    Close();
                    return;
                }
                _splashText.Text = "正在启动本地服务…";
                if (!Program.WaitServer(30000))
                {
                    var r = MessageBox.Show(this,
                        "服务在 30 秒内没有就绪，可能是端口 8765 被占用。\r\n是否仍要打开界面？（可稍后从托盘菜单重启服务）",
                        "跟跑助手", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                    if (r == DialogResult.No) { Close(); return; }
                }
            }

            // 2. 建 WebView2
            try
            {
                _web = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Color.FromArgb(8, 12, 18) };
                Controls.Add(_web);
                _web.BringToFront();

                string userData = Path.Combine(Program.AppRoot, @"data\webview2");
                Directory.CreateDirectory(userData);

                string dbg = Environment.GetEnvironmentVariable("GUIRUN_DEBUG");
                bool debugOn = (dbg == "1");
                // 主窗口最小化/收进托盘时不要让 WebView2 停止渲染（否则置顶小窗会黑屏）
                string bargs = "--disable-backgrounding-occluded-windows --disable-renderer-backgrounding" +
                               " --disable-background-timer-throttling --disable-features=CalculateNativeWinOcclusion";
                if (debugOn)
                {
                    bargs += " --remote-debugging-port=19556 --remote-allow-origins=*";
                }
                CoreWebView2EnvironmentOptions options = new CoreWebView2EnvironmentOptions(bargs);
                var env = await CoreWebView2Environment.CreateAsync(null, userData, options);
                await _web.EnsureCoreWebView2Async(env);

                var core = _web.CoreWebView2;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDevToolsEnabled = debugOn;
                core.Settings.IsZoomControlEnabled = true;
                core.Settings.AreBrowserAcceleratorKeysEnabled = true;

                // 新窗口（B 站外链等）用系统浏览器打开；about:blank 等交给 WebView2 自己处理（Document PiP）
                core.NewWindowRequested += delegate(object s2, CoreWebView2NewWindowRequestedEventArgs args)
                {
                    string u = args.Uri ?? "";
                    if (u.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                        u.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
                    {
                        args.Handled = true;
                        try { Process.Start(new ProcessStartInfo(u) { UseShellExecute = true }); } catch { }
                    }
                };

                core.Navigate(Program.BaseUrl);
                _splash.Visible = false;

                StartWatchdog();
            }
            catch (Exception ex)
            {
                _splashText.Text = "界面加载失败";
                var r = MessageBox.Show(this,
                    "无法初始化内置浏览器（WebView2）。\r\n\r\n" + ex.Message +
                    "\r\n\r\n可能缺少 WebView2 运行时。是否改用系统浏览器打开？",
                    "跟跑助手", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                if (r == DialogResult.Yes) OpenInBrowser();
            }
        }

        void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (!_reallyExit)
            {
                e.Cancel = true;
                Hide();
                _tray.ShowBalloonTip(2000, "跟跑助手仍在运行",
                    "窗口已收进托盘，本地服务继续运行。右键托盘图标可退出。", ToolTipIcon.Info);
                return;
            }
            try { if (_tray != null) _tray.Visible = false; } catch { }
            try { if (_watchdog != null) _watchdog.Stop(); } catch { }
            if (_web != null) { try { _web.Dispose(); } catch { } }
            Program.StopServer();
        }

        void ExitApp()
        {
            _reallyExit = true;
            Close();
            Application.Exit();
        }

        // 每 20 秒探一次后端；连续 2 次探不到就重启
        void StartWatchdog()
        {
            _watchdog = new System.Windows.Forms.Timer();
            _watchdog.Interval = 20000;
            _watchdog.Tick += delegate
            {
                if (_reallyExit) return;
                if (Program.ServerReady()) { _failStreak = 0; return; }
                _failStreak++;
                if (_failStreak < 2) return;
                _failStreak = 0;
                try
                {
                    Program.StopServer();
                    Thread.Sleep(400);
                    Program.StartServer();
                    Program.WeStartedServer = true;
                    _tray.ShowBalloonTip(2000, "跟跑助手",
                        "后台服务已停止，正在自动重启…", ToolTipIcon.Info);
                    if (_web != null && _web.CoreWebView2 != null) _web.CoreWebView2.Reload();
                }
                catch { }
            };
            _watchdog.Start();
        }
    }
}
