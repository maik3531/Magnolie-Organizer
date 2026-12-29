using System;
using System.IO;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        var page = Path.GetFullPath(args[0]);
        var profile = Path.Combine(Path.GetTempPath(), "native380-" + Guid.NewGuid().ToString("N"));
        var status = 1;
        using var form = new Form { Width = 1100, Height = 700 };
        using var browser = new WebView2 { Dock = DockStyle.Fill };
        form.Controls.Add(browser);
        using var timer = new System.Windows.Forms.Timer { Interval = 90000 };
        timer.Tick += (_, _) => { Console.Error.WriteLine("WebView2 timeout"); form.Close(); };
        form.Shown += async (_, _) =>
        {
            timer.Start();
            try
            {
                var env = await CoreWebView2Environment.CreateAsync(null, profile);
                Console.WriteLine("WebView2 " + env.BrowserVersionString);
                await browser.EnsureCoreWebView2Async(env);
                var view = browser.CoreWebView2;
                view.SetVirtualHostNameToFolderMapping("appassets.magnolie.invalid", page,
                    CoreWebView2HostResourceAccessKind.DenyCors);
                view.NavigationCompleted += async (sender, e) =>
                {
                    try
                    {
                        if (!e.IsSuccess) throw new Exception(e.WebErrorStatus.ToString());
                        string json = await view.ExecuteScriptAsync(
                            "({...window.report380, errors:window.errors380, title:document.title})");
                        File.WriteAllText("result380.json", json);
                        status = 0;
                    }
                    catch (Exception ex) { Console.Error.WriteLine(ex); }
                    finally { timer.Stop(); form.Close(); }
                };
                browser.Focus();
                view.Navigate("https://appassets.magnolie.invalid/index.html");
            }
            catch (Exception ex) { Console.Error.WriteLine(ex); form.Close(); }
        };
        Application.Run(form);
        return status;
    }
}
