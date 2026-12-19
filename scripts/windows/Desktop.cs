using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class Desktop {
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

    static void OpenFolder(Form owner) {
        using (var picker = new FolderBrowserDialog()) {
            picker.Description = "Open a trusted Python project in a new TraceLens window";
            picker.ShowNewFolderButton = false;
            if (picker.ShowDialog(owner) == DialogResult.OK)
                Launcher.OpenProject(picker.SelectedPath);
        }
    }

    static void Export(Form owner, CoreWebView2DownloadStartingEventArgs args) {
        args.Handled = true;
        var deferral = args.GetDeferral();
        // Open modal dialogs after returning from WebView2's event callback.
        owner.BeginInvoke(new Action(() => {
            try {
                using (var dialog = new SaveFileDialog()) {
                    dialog.Title = "Export TraceLens recording";
                    dialog.Filter = "JSON recording (*.json)|*.json";
                    dialog.FileName = "tracelens.json";
                    if (dialog.ShowDialog(owner) == DialogResult.OK)
                        args.ResultFilePath = dialog.FileName;
                    else args.Cancel = true;
                }
            } finally { deferral.Complete(); }
        }));
    }

    public static async Task Attach(Form form, string runtime, string home, string url, Process server) {
        int dark = 1;
        DwmSetWindowAttribute(form.Handle, 20, ref dark, sizeof(int));
        CoreWebView2Environment.SetLoaderDllFolderPath(Path.Combine(runtime, "WebView2"));
        CoreWebView2Environment environment;
        try {
            environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(home, "WebView2"));
        } catch (WebView2RuntimeNotFoundException) {
            throw new InvalidOperationException("Install Microsoft Edge WebView2 Runtime to run TraceLens.");
        }
        if (form.IsDisposed) return;
        var view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = form.BackColor,
            AllowExternalDrop = false };
        form.Controls.Add(view);
        await view.EnsureCoreWebView2Async(environment);
        if (form.IsDisposed) return;
        var core = view.CoreWebView2;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.AreBrowserAcceleratorKeysEnabled = false;
        core.Settings.IsZoomControlEnabled = false;
        core.Settings.IsSwipeNavigationEnabled = false;
        core.Settings.AreHostObjectsAllowed = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.Settings.IsPasswordAutosaveEnabled = false;
        core.NewWindowRequested += (s,e) => e.Handled = true;
        core.NavigationStarting += (s,e) => {
            if (!e.Uri.StartsWith(url, StringComparison.Ordinal)) e.Cancel = true;
        };
        core.WebMessageReceived += (s,e) => {
            if (e.Source == url && e.WebMessageAsJson == "\"open-project\"")
                form.BeginInvoke(new Action(() => OpenFolder(form)));
        };
        core.DownloadStarting += (s,e) => {
            if (e.DownloadOperation.Uri.StartsWith(url + "api/sessions/", StringComparison.Ordinal)
                && e.DownloadOperation.Uri.EndsWith("/export", StringComparison.Ordinal))
                Export(form, e);
            else e.Cancel = true;
        };
        core.NavigationCompleted += (s,e) => {
            if (e.IsSuccess) {
                view.BringToFront();
                view.Focus();
            } else if (e.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled
                    && e.WebErrorStatus != CoreWebView2WebErrorStatus.ConnectionAborted) {
                form.BeginInvoke(new Action(() => MessageBox.Show(form,
                    "Unable to load the debugger. " + e.WebErrorStatus, "TraceLens")));
            }
        };
        var monitor = new Timer { Interval = 1000 };
        monitor.Tick += (s,e) => {
            if (!server.HasExited) return;
            monitor.Stop();
            MessageBox.Show(form, "The local debugger stopped. Reopen TraceLens to restart.", "TraceLens");
            form.Close();
        };
        form.FormClosed += (s,e) => monitor.Dispose();
        monitor.Start();
        core.Navigate(url);
    }
}
