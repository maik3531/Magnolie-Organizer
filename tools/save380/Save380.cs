using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Web.WebView2.WinForms;

namespace MagnolieOrganizer.Windows;

internal static class Save380
{
    [STAThread]
    static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        var paths = new WindowsPaths(args[0]);
        paths.EnsureDirectories();
        using var form = new MainForm(paths: paths, notifications:
            new WindowsCallNotifications(_ => Task.FromResult(false), isolationId: Guid.NewGuid(), listen: false));
        var view = (WebView2)typeof(MainForm).GetField("webView", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(form)!;
        using var timer = new System.Windows.Forms.Timer {Interval=60};
        var start = DateTime.UtcNow;
        var logged = false;
        int code = 1;
        timer.Tick += async (_,_) =>
        {
            timer.Stop();
            try
            {
                if ((DateTime.UtcNow - start).TotalSeconds > 85) throw new TimeoutException("native WebView2");
                if (view.CoreWebView2 == null || view.Source?.Host != "app.magnolie.invalid")
                { timer.Start(); return; }
                if (!logged) { Console.WriteLine("WebView2 " + view.CoreWebView2.Environment.BrowserVersionString); logged = true; }
                var hash = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(paths.Data))).ToLowerInvariant();
                string json = await view.CoreWebView2.ExecuteScriptAsync(
                    $"window.tick380 ? tick380('{hash}',{int.Parse(args[2])},'{args[3]}') : (window.errors380?.length ? errors380 : null)");
                if (json == "null") { timer.Start(); return; }
                using var doc = JsonDocument.Parse(json);
                Console.WriteLine("Result " + json[..Math.Min(json.Length,400)]);
                if (!doc.RootElement.GetProperty("pass").GetBoolean()) throw new Exception("Test failed");
                File.WriteAllText(args[1],json);
                code = 0;
            }
            catch(Exception e) { Console.Error.WriteLine(e); }
            typeof(MainForm).GetField("allowClose", BindingFlags.Instance | BindingFlags.NonPublic)!.SetValue(form,true);
            form.Close();
        };
        timer.Start();
        Application.Run(form);
        return code;
    }
}
