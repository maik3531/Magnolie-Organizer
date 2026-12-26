using System.Diagnostics;
using System.Text.Json.Nodes;
namespace MagnolieOrganizer.Windows;

internal sealed partial class MainForm
{
    private static int RunProbe()
    {
        if (Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT") != "github-hosted" ||
            Environment.GetEnvironmentVariable("GITHUB_REF") != "refs/heads/work/1178-winforms-20261226")
            return 2;
        var root = Directory.CreateTempSubdirectory("magnolie-reminder-test-");
        try
        {
            ApplicationConfiguration.Initialize();
            using var calls = new WindowsCallNotifications(_ => Task.FromResult(false), Guid.NewGuid(), listen: false);
            using var host = new MainForm(paths: new WindowsPaths(root.FullName), notifications: calls);
            if (host.userProfileAutostart || host.Visible) throw new Exception("Profile isolation failed");
            host.CheckReminderForms(root.FullName);
            host.trayIcon.Dispose();
            host.trayVisualTestTimer.Dispose();
            return 0;
        }
        finally { root.Delete(true); }
    }

    private void CheckReminderForms(string root)
    {
        var book = JsonNode.Parse("""
            {"termine":[{"id":"event","titel":"Appointment fixture","datum":"2026-12-13","zeit":"08:00"},
                        {"id":"advent","titel":"Advent fixture","datum":"2026-12-13"}],
             "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},"sicherheit":{"erinnernTrotzKennwort":true},
                "erinnerung":{"an":true,"vorlauf":0,"art":"notification","stil":"system","autoAusblenden":false}}}
            """)!;
        var notices = new List<ReminderNotice>();
        using var scheduler = new ReminderScheduler(Path.Combine(root,"synthetic.json"), notices.Add);
        scheduler.UpdateData(ReminderScheduler.SelectBackgroundData(book.ToJsonString())!);
        scheduler.RunOnce(new DateTime(2026,12,13,7,0,0,DateTimeKind.Utc));
        if (notices.Count != 2 || notices.Any(n=>!n.RequireDismissal || n.Kind!="notification" || n.Style!="system"))
            throw new Exception("Scheduler delivery mismatch");
        foreach (var notice in notices) ShowScheduledReminder(notice);
        ShowReminder("Preview", "Fixture", "notification", "magnolie", true);
        ShowReminder("Default", "Fixture", "notification", "magnolie");
        Application.DoEvents();
        if (reminderWindows.Count!=4) throw new Exception("Missing native windows");
        var automatic = reminderWindows.Single(f=>f.Text=="Default");
        var persistent = reminderWindows.Where(f=>f!=automatic).ToArray();
        using var focus = new Form { Text="Synthetic focus target", StartPosition=FormStartPosition.Manual,
            Location=new Point(8,8), ClientSize=new Size(100,80) };
        focus.Show(); focus.Activate();
        var clock=Stopwatch.StartNew();
        while (clock.ElapsedMilliseconds<49000)
        {
            Application.DoEvents();
            if (persistent.Any(f=>!f.IsHandleCreated || !f.Visible || f.IsDisposed || f.ContainsFocus ||
                f.AccessibleRole!=AccessibleRole.Alert || f.AcceptButton is not Button {Visible:true,Enabled:true}))
                throw new Exception("Persistent form state changed");
            if (!automatic.IsDisposed && (automatic.ContainsFocus || automatic.Bounds.Contains(Cursor.Position)))
                throw new Exception("Automatic control not idle");
            if (automatic.IsDisposed && clock.ElapsedMilliseconds<43000) throw new Exception("Control disappeared early");
            Thread.Sleep(30);
        }
        if (!automatic.IsDisposed || reminderWindows.Count!=3) throw new Exception("No automatic dismissal");
        foreach (var form in persistent)
        {
            form.Activate(); Application.DoEvents();
            var close = (Button)form.AcceptButton!;
            if (close.Text!=T("Close") || !close.Visible || close.ClientSize.Width<1 || close.ClientSize.Height<1)
                throw new Exception("Missing close action");
            close.PerformClick(); Application.DoEvents();
            if (!form.IsDisposed || reminderWindows.Contains(form)) throw new Exception("Close failed");
        }
        if (reminderWindows.Count!=0 || Visible) throw new Exception("Unexpected remaining form");
        Console.WriteLine("REMINDER_NATIVE_PASS scheduled=2 preview=1 auto=1 closed=3 elapsedMs="+clock.ElapsedMilliseconds);
    }

    [STAThread]
    private static int Main()
    {
        try { return RunProbe(); }
        catch (Exception e) { Console.Error.WriteLine(e); return 1; }
    }
}
