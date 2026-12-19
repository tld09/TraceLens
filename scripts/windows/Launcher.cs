using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("TraceLens")]
[assembly: AssemblyDescription("Differential execution debugger for Python")]
[assembly: AssemblyProduct("TraceLens")]
[assembly: AssemblyVersion("0.1.0.0")]

internal static class Launcher {
    static readonly string Home = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "TraceLens");
    static readonly string Runtime = Path.Combine(Home, "runtime", "BUILD_HASH");
    static string Profile = Home;

    // Publish only complete builds. Parallel launches can share the same runtime.
    static void Unpack() {
        if (Directory.Exists(Runtime)) return;
        Directory.CreateDirectory(Path.GetDirectoryName(Runtime));
        string staging = Path.Combine(Home, "tmp-" + Guid.NewGuid().ToString("N").Substring(0, 16));
        Directory.CreateDirectory(staging);
        try {
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
                zip.ExtractToDirectory(staging);
            try { Directory.Move(staging, Runtime); }
            catch (IOException) { if (!Directory.Exists(Runtime)) throw; }
        } finally {
            if (Directory.Exists(staging)) Directory.Delete(staging, true);
        }
    }

    static string Quote(string value) {
        string trimmed = value.TrimEnd('\\');
        return "\"" + trimmed + new string('\\', 2 * (value.Length - trimmed.Length)) + "\"";
    }

    static string StartServer(Process server, string root, string db, out bool started) {
        var info = new ProcessStartInfo(Path.Combine(Runtime, "python.exe"),
            "-I -B -X utf8 server.py " + Quote(root) + " " + Quote(db)) {
            WorkingDirectory = Runtime, CreateNoWindow = true, UseShellExecute = false,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardErrorEncoding = Encoding.UTF8
        };
        var errors = new StringBuilder();
        server.StartInfo = info;
        server.ErrorDataReceived += (sender, e) => {
            if (e.Data != null && errors.Length < 2400) errors.AppendLine(e.Data);
        };
        started = server.Start();
        server.BeginErrorReadLine();
        var ready = server.StandardOutput.ReadLineAsync();
        int port;
        if (!ready.Wait(30000) || !Int32.TryParse(ready.Result, out port))
            throw new Exception("Could not start the local debugger.\n" + errors);
        return "http://127.0.0.1:" + port + "/";
    }

    internal static void OpenProject(string path) {
        string args = Profile == Home ? Quote(path) : "--profile " + Quote(Profile) + " " + Quote(path);
        Process.Start(new ProcessStartInfo(Application.ExecutablePath, args) {
            UseShellExecute = false
        });
    }

    static Assembly ResolveSdk(object sender, ResolveEventArgs args) {
        string name = new AssemblyName(args.Name).Name;
        if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms")
            return null;
        return Assembly.LoadFrom(Path.Combine(Runtime, "WebView2", name + ".dll"));
    }

    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    static System.Threading.Tasks.Task LoadDesktop(Form form, string url, Process server) {
        return Desktop.Attach(form, Runtime, Profile, url, server);
    }

    static int RunDesktop(string root, Func<string> start, Process server) {
        AppDomain.CurrentDomain.AssemblyResolve += ResolveSdk;
        using (var form = new Form()) {
            form.Text = "TraceLens — " + new DirectoryInfo(root).Name;
            form.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            form.BackColor = Color.FromArgb(18, 21, 26);
            form.ForeColor = Color.FromArgb(135, 182, 255);
            form.Font = new Font("Segoe UI", 13);
            form.StartPosition = FormStartPosition.CenterScreen;
            Rectangle screen = Screen.FromPoint(Cursor.Position).WorkingArea;
            form.MinimumSize = new Size(Math.Min(screen.Width, 1080), Math.Min(screen.Height, 650));
            form.Size = new Size(Math.Min(1500, screen.Width - 48), Math.Min(960, screen.Height - 48));
            if (screen.Width < 1350 || screen.Height < 820) form.WindowState = FormWindowState.Maximized;
            var loading = new Label { Text = "Starting TraceLens…", Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleCenter };
            form.Controls.Add(loading);
            int result = 0;
            System.Threading.Tasks.Task<string> startup = null;
            form.Shown += async (sender, e) => {
                try {
                    startup = System.Threading.Tasks.Task.Run(start);
                    string url = await startup;
                    if (form.IsDisposed) return;
                    await LoadDesktop(form, url, server);
                    if (!form.IsDisposed) loading.Dispose();
                } catch (Exception ex) {
                    if (form.IsDisposed) return;
                    result = 1;
                    MessageBox.Show(form, ex.GetBaseException().Message, "TraceLens",
                        MessageBoxButtons.OK, MessageBoxIcon.Error);
                    form.Close();
                }
            };
            Application.Run(form);
            // Do not release the Process while startup is still unpacking or spawning.
            if (startup != null && !startup.IsCompleted) startup.Wait();
            return result;
        }
    }

    [STAThread]
    static int Main(string[] args) {
        bool headless = args.Length > 0 && args[0] == "--headless";
        try {
            Application.EnableVisualStyles();
            // Finish extraction before the CLR can resolve any desktop dependencies.
            Unpack();
            int first = headless ? 1 : 0;
            if (!headless && args.Length > 0 && args[0] == "--profile") {
                if (args.Length < 2 || String.IsNullOrWhiteSpace(args[1]))
                    throw new ArgumentException("Choose a private folder for the desktop profile.");
                Profile = Path.GetFullPath(args[1]);
                first = 2;
            }
            string root = args.Length > first && args[first] != "" ? Path.GetFullPath(args[first]) : Path.Combine(Runtime, "examples");
            if (!Directory.Exists(root))
                throw new DirectoryNotFoundException("Could not start TraceLens. Choose an existing project folder.");
            string db = headless && args.Length > 2 ? Path.GetFullPath(args[2]) : Path.Combine(Profile, "history.sqlite");
            using (var server = new Process()) {
                bool started = false;
                Func<string> start = () => {
                    return StartServer(server, root, db, out started);
                };
                try {
                    if (!headless) return RunDesktop(root, start, server);
                    Console.WriteLine(start());
                    Console.Out.Flush();
                    Console.ReadLine();
                } finally {
                    if (started && !server.HasExited) {
                        server.StandardInput.Close();
                        if (!server.WaitForExit(6000)) server.Kill();
                    }
                }
            }
            return 0;
        } catch (Exception ex) {
            if (headless) Console.Error.WriteLine(ex);
            else MessageBox.Show(ex.Message, "TraceLens", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
