using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Text.Json.Nodes;
using Ticket = MagnolieOrganizer.Windows.CancellationDocument.Ticket;

namespace MagnolieOrganizer.Windows;

internal sealed partial class View275 : Form
{
    private readonly WebView2 webView = new() { Dock = DockStyle.Fill };
    private readonly CancellationTokenSource closing = new();
    private readonly TaskCompletionSource<bool> result = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly TaskCompletionSource exited = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private bool shutdownStarted, organizerInitialized;
    private Ticket? old;
    private readonly TaskCompletionSource<Ticket> statusTicket = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private string? firstDocument;
    private int messages;
    private int outcome = 1;

    [STAThread]
    private static int Main(string[] args)
    {
        if (args is not ["--isolated-view275"] ||
            Environment.GetEnvironmentVariable("CI") != "true" ||
            Environment.GetEnvironmentVariable("VIEW275_DISPOSABLE_OFFLINE_GUEST") != "1" ||
            Environment.GetEnvironmentVariables().Keys.Cast<string>().Any(
                name => name.StartsWith("WEBVIEW2_", StringComparison.OrdinalIgnoreCase))) return 2;
        using var form = new View275();
        Application.Run(form);
        return form.outcome;
    }

    private View275()
    {
        ClientSize = new Size(640, 320);
        Controls.Add(webView);
        FormClosing += (_, e) => { if (!allowClose) { e.Cancel = true; Fail(); } };
        Shown += async (_, _) => await RunAsync();
    }

    private bool allowClose;
    private void Fail() => result.TrySetResult(false);
    private void WriteWebViewDiagnostic(string _) => Fail();
    private void QueueTrayAppearanceRefresh() => throw new InvalidOperationException();
    private Task HandleAsync(string _) { Fail(); return Task.CompletedTask; }

    private async Task HandleAsync(string command, Ticket ticket)
    {
        try
        {
            if (!ticket.Current || ticket.Manual) throw new InvalidDataException();
            using var parsed = BridgeDispatcherContract.Parse(command);
            var msg = parsed.RootElement;
            if (messages == 3)
            {
                if (ticket.RequestId.Length == 0 || msg.GetProperty("cmd").GetString() != "internet_konten_status" ||
                    msg.GetProperty("requestId").GetString() != ticket.RequestId || !statusTicket.TrySetResult(ticket))
                    throw new InvalidDataException();
                return;
            }
            if (ticket.RequestId != "" || msg.GetProperty("cmd").GetString() != "internet_konto_anmelden" ||
                msg.GetProperty("anbieter").GetString() != "personal-ms" ||
                msg.GetProperty("email").GetString() != "view275@example.invalid") throw new InvalidDataException();
            if (messages == 1 && old is null)
            {
                old = ticket;
                firstDocument = cancellationDocument!.Id;
                BeginInvoke(() => { if (!shutdownStarted) webView.CoreWebView2.Reload(); });
                return;
            }
            if (messages != 2 || old is null || old.Current || cancellationDocument!.Id == firstDocument)
                throw new InvalidDataException();

            // A never enters the lane. Its stale ticket must fail before serialization.
            var stale = old;
            await Task.Run(() => SendAsync("App.internetAnzeigeAntwort", new object(),
                () => throw new InvalidDataException(), stale.Take), closing.Token);
            await Check(0);

            var attempt = Guid.NewGuid().ToString("D");
            int starts = 0, reads = 0;
            var lane = new ManagedAccountOperations(() => true, _ => Task.CompletedTask,
                (request, _) =>
                {
                    if (request["op"]?.GetValue<string>() != "status" || ++reads > 3 ||
                        starts != (reads == 1 ? 0 : 1)) throw new InvalidDataException();
                    var raw = JsonNode.Parse("""
                        {"google":{"accounts":[],"pending":false},"thunderbirdOffline":true,
                         "microsoft":{"protocol":1,"ready":true,"accounts":[],
                         "login":{"pending":false,"error":false,"cancelled":false}}}
                        """)!.AsObject();
                    var login = raw["microsoft"]!["login"]!;
                    if (reads > 1) login["attempt"] = attempt;
                    login["pending"] = reads == 2;
                    login["cancelled"] = reads == 3;
                    return Task.FromResult(raw);
                },
                (provider, email, _) =>
                {
                    if (++starts != 1 || reads != 1 || provider != "personal-ms" ||
                        email != "view275@example.invalid") throw new InvalidDataException();
                    return Task.FromResult(new JsonObject { ["attempt"] = attempt });
                });
            var start = await lane.ExecuteAsync("sign_in", msg.GetProperty("anbieter").GetString()!, "",
                msg.GetProperty("email").GetString()!, "", null, closing.Token, forDisplay: true, delivery: ticket);
            var origin = ticket.Source;
            var initial = start.State.Display["microsoft"]!["login"]!.AsObject();
            if (!start.Accepted || reads != 2 || !initial["pending"]!.GetValue<bool>() ||
                initial.ContainsKey("cancelled") || origin.Projected || origin.Expected != attempt)
                throw new InvalidDataException();
            await Reply(ticket, new { ok = true });
            var read = await statusTicket.Task.WaitAsync(closing.Token);
            if (!ReferenceEquals(origin, read.Source) || ticket.Current || !read.Current ||
                !origin.StartDispatched || origin.Projected || origin.Expected != attempt)
                throw new InvalidDataException();
            await Check(1);
            var receipt = await lane.ExecuteAsync("read", "", "", "", "", null, closing.Token,
                forDisplay: true, displayCurrent: () => read.Current, delivery: read);
            var status = receipt.State.Display;
            if (!origin.Projected || origin.Expected != attempt || starts != 1 || reads != 3 ||
                status["microsoft"]?["login"]?["cancelled"]?.GetValue<bool>() != true ||
                status.ToJsonString().Contains("attempt", StringComparison.Ordinal))
                throw new InvalidDataException();
            await Reply(read, status);
            await Check(2);
            result.TrySetResult(messages == 3 && !organizerInitialized && read.Current && !read.Take());
        }
        catch { Fail(); }
    }

    private Task Reply(Ticket ticket, object value) => Task.Run(() =>
        SendAsync("App.internetAnzeigeAntwort", ticket.Wrap(value),
            null, ticket.Take), closing.Token);

    private async Task Check(int expected)
    {
        if (await webView.CoreWebView2.ExecuteScriptAsync($"window.check275({expected})")
            .WaitAsync(TimeSpan.FromSeconds(3), closing.Token) != "true") throw new InvalidDataException();
    }

    private async Task RunAsync()
    {
        DirectoryInfo? root = null;
        bool browser = false, passed = false;
        closing.CancelAfter(TimeSpan.FromSeconds(30));
        try
        {
            root = Directory.CreateTempSubdirectory("View275-");
            string site = root.CreateSubdirectory("site").FullName;
            string profile = root.CreateSubdirectory("profile").FullName;
            foreach (string name in new[] { "Public275.js", "Page.js" })
            {
                using var input = typeof(View275).Assembly.GetManifestResourceStream(name)
                    ?? throw new InvalidDataException();
                using var output = File.Create(Path.Combine(site, name));
                input.CopyTo(output);
            }
            File.WriteAllText(Path.Combine(site, "page.css"), ".verborgen{display:none}");
            File.WriteAllText(Path.Combine(site, "index.html"), """
                <!doctype html><meta charset="utf-8">
                <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'">
                <link rel="stylesheet" href="page.css">
                <div id="zettel" class="verborgen"></div>
                <script src="Public275.js"></script><script src="Page.js"></script>
                """);
            var env = await CoreWebView2Environment.CreateAsync(null, profile).WaitAsync(closing.Token);
            if (!string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(env.UserDataFolder)),
                profile, StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException();
            env.BrowserProcessExited += (_, _) => { exited.TrySetResult(); if (!shutdownStarted) Fail(); };
            browser = true;
            await webView.EnsureCoreWebView2Async(env).WaitAsync(closing.Token);
            var view = webView.CoreWebView2;
            view.SetVirtualHostNameToFolderMapping(VirtualHost, site, CoreWebView2HostResourceAccessKind.Deny);
            view.NavigationStarting += (_, e) => { if (e.Uri != OrganizerPage) { e.Cancel = true; Fail(); } };
            view.NewWindowRequested += (_, e) => { e.Handled = true; Fail(); };
            view.ProcessFailed += (_, _) => Fail();
            view.WebMessageReceived += (_, _) => { if (++messages > 3) Fail(); };
            Bind(view);
            view.Navigate(OrganizerPage);
            passed = await result.Task.WaitAsync(closing.Token);
        }
        catch { passed = false; }
        finally
        {
            shutdownStarted = true;
            closing.Cancel();
            DropCancellationDocument();
            old = null;
            firstDocument = null;
            try
            {
                webView.Dispose();
                if (browser) await exited.Task.WaitAsync(TimeSpan.FromSeconds(8));
                root?.Delete(true);
                if (passed) outcome = 0;
            }
            catch { outcome = 3; }
            closing.Dispose();
            allowClose = true;
            Close();
        }
    }
}
