using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text;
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
        var password = Console.ReadLine() ?? throw new Exception("Missing fixture input");
        var seed = Console.ReadLine() ?? "";
        if ((args[2] == "0") != (seed.Length > 0) || password.Length == 0) throw new Exception("Invalid fixture");
        if (seed.Length > 0) {
            if (File.Exists(paths.Data)) throw new Exception("Profile not empty");
            File.WriteAllText(paths.Data, new EncryptionService().Enable(seed,password));
        }
        var initial = File.ReadAllBytes(paths.Data);
        bool submitted = false;
        string? cipher = null, plain = null;
        static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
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
                if ((DateTime.UtcNow - start).TotalSeconds > 120) throw new TimeoutException("native WebView2");
                if (view.CoreWebView2 == null || view.Source?.Host != "app.magnolie.invalid")
                { timer.Start(); return; }
                if (!logged) { Console.WriteLine("WebView2 " + view.CoreWebView2.Environment.BrowserVersionString); logged = true; }
                var inputs = JsonSerializer.Serialize(new object?[]{cipher,int.Parse(args[2]),args[3],plain});
                string json = await view.CoreWebView2.ExecuteScriptAsync(
                    $"window.tick380 ? tick380(...{inputs}) : (window.errors380?.length ? errors380 : null)");
                cipher = plain = null;
                if (json == "null") { timer.Start(); return; }
                using var doc = JsonDocument.Parse(json);
                var state = doc.RootElement;
                if (state.TryGetProperty("unlock",out _)) {
                    if (submitted || !initial.SequenceEqual(File.ReadAllBytes(paths.Data)))
                        throw new Exception("Unexpected locked state");
                    var input = JsonSerializer.Serialize(new[]{args[4],password});
                    await view.CoreWebView2.ExecuteScriptAsync($"window.enter380(...{input});void 0");
                    submitted = true;
                    timer.Start(); return;
                }
                if (!submitted && !state.TryGetProperty("reason",out _)) throw new Exception("Expected locked start");
                if (state.TryGetProperty("inspect",out _)) {
                    var bytes = File.ReadAllBytes(paths.Data);
                    var raw = Encoding.UTF8.GetString(bytes);
                    if (!EncryptionService.IsEncrypted(raw) || raw.Contains("muelltermine") || raw.Contains("fixture-"))
                        throw new Exception("Invalid book envelope");
                    var verifier = new EncryptionService();
                    var content = verifier.Unlock(raw,password);
                    if (verifier.Session == null) throw new Exception("Expected current encrypted format");
                    cipher = Hash(bytes);
                    plain = Hash(Encoding.UTF8.GetBytes(content));
                    verifier.Clear();
                    timer.Start(); return;
                }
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
