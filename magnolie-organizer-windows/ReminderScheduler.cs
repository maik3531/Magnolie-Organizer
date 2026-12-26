using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed record ReminderNotice(string Title, string Body, string Kind, string Style, bool RequireDismissal = false);

internal sealed class ReminderScheduler : IDisposable
{
    private readonly Action<ReminderNotice> show;
    private readonly AtomicStore store;
    private readonly string statePath;
    private readonly object gate = new();
    private readonly HashSet<string> reported = new(StringComparer.Ordinal);
    private readonly Dictionary<string, DateTime> reportedAt = new(StringComparer.Ordinal);
    private System.Threading.Timer? timer;
    private string data = "{}";
    private bool enabled;
    private int running;
    private bool dirty;
    // A corrupt receipt file must not turn a previous one-shot delivery into
    // a new alarm. Preserve the evidence while ordinary alarms keep working.
    private string? onceStateError;
    internal string? LastError { get; private set; }
    internal IReadOnlyDictionary<string, string> ExpansionErrors { get; private set; } = new Dictionary<string, string>();

    internal ReminderScheduler(string statePath, Action<ReminderNotice> show, AtomicStore? store = null)
    {
        this.statePath = statePath;
        this.show = show;
        this.store = store ?? new AtomicStore();
        try
        {
            var text = this.store.Read(statePath, 64 * 1024 * 1024);
            if (text is null)
            {
                if (!File.Exists(AtomicStore.BackupPath(statePath))) return;
                onceStateError = "School holiday delivery receipts are unavailable; one-time reminders are paused.";
                text = this.store.Read(AtomicStore.BackupPath(statePath), 64 * 1024 * 1024);
                if (text is null) return;
            }
            JsonDocument document;
            try { document = JsonDocument.Parse(text); }
            catch (JsonException)
            {
                onceStateError = "School holiday delivery receipts are damaged; one-time reminders are paused.";
                text = this.store.Read(AtomicStore.BackupPath(statePath), 64 * 1024 * 1024);
                if (text is null) return;
                document = JsonDocument.Parse(text);
            }
            using (document)
            {
            var values = document.RootElement.ValueKind == JsonValueKind.Array
                ? document.RootElement
                : document.RootElement.ValueKind == JsonValueKind.Object &&
                  document.RootElement.TryGetProperty("reported", out var saved) && saved.ValueKind == JsonValueKind.Array
                    ? saved : default;
            if (values.ValueKind != JsonValueKind.Array)
                onceStateError = "School holiday delivery receipts have an invalid format; one-time reminders are paused.";
            if (values.ValueKind == JsonValueKind.Array)
                foreach (var item in values.EnumerateArray())
                    if (item.ValueKind == JsonValueKind.String && item.GetString() is { Length: > 0 } key) reported.Add(key);
                    else onceStateError = "School holiday delivery receipts have an invalid format; one-time reminders are paused.";
            if (document.RootElement.ValueKind == JsonValueKind.Object &&
                document.RootElement.TryGetProperty("reportedAt", out var times) && times.ValueKind == JsonValueKind.Object)
                foreach (var item in times.EnumerateObject())
                    if (reported.Contains(item.Name) && item.Value.ValueKind == JsonValueKind.String &&
                        DateTimeOffset.TryParse(item.Value.GetString(), CultureInfo.InvariantCulture,
                            DateTimeStyles.None, out var timestamp)) reportedAt[item.Name] = timestamp.UtcDateTime;
            }
        }
        catch (Exception error)
        {
            onceStateError = "School holiday delivery receipts cannot be read; one-time reminders are paused.";
            LastError = onceStateError + " " + error.Message;
        }
    }

    internal void UpdateData(string plainText)
    {
        lock (gate) data = plainText;
    }

    internal bool IsEnabled { get { lock (gate) return enabled && timer is not null; } }

    internal void Configure(bool active)
    {
        lock (gate)
        {
            if (enabled == active && (active ? timer is not null : timer is null)) return;
            enabled = active;
            timer?.Dispose();
            timer = active ? new System.Threading.Timer(_ => Check(DateTime.Now), null, TimeSpan.Zero, TimeSpan.FromSeconds(30)) : null;
        }
    }

    internal void RunOnce(DateTime now)
    {
        lock (gate) enabled = true;
        Check(now);
    }

    internal static bool BackgroundProjectionMatches(string plainText, bool encrypted, string? actual, string? backup)
    {
        var expected = encrypted ? SelectBackgroundData(plainText) : null;
        if (expected is null) return actual is null && backup is null;
        var selected = JsonNode.Parse(expected);
        return actual is not null && JsonNode.DeepEquals(selected, JsonNode.Parse(actual)) &&
            (backup is null || JsonNode.DeepEquals(selected, JsonNode.Parse(backup)));
    }

    internal static string? SelectBackgroundData(string plainText)
    {
        using var document = JsonDocument.Parse(plainText);
        if (document.RootElement.ValueKind != JsonValueKind.Object) return null;
        var root = document.RootElement;
        var settings = Child(root, "einstellungen");
        var security = Child(settings, "sicherheit");
        if (!True(security, "erinnernTrotzKennwort")) return null;
        var confidential = True(security, "vertraulicheErinnerungen");
        return SelectData(root, confidential);
    }

    internal static string SelectRuntimeData(string plainText)
    {
        using var document = JsonDocument.Parse(plainText);
        return document.RootElement.ValueKind == JsonValueKind.Object
            ? SelectData(document.RootElement, true) : "{}";
    }

    private static string SelectData(JsonElement root, bool confidential)
    {
        var groupExcluded = ContactGroupExclusions.Create(root);
        var appointmentExcluded = ContactGroupExclusions.Create(root, kind: "appointment");
        var schoolHolidayExcluded = SchoolHolidayReminderSources.Create(root);
        var schoolHolidayOnce = SchoolHolidayOnceReminders.Project(root, confidential);
        var appointments = SelectAppointments(root, item => (confidential || !True(item, "vertraulich")) &&
            !appointmentExcluded(item) && !schoolHolidayExcluded(item)).ToList();
        appointments.AddRange(SelectCustomEntries(root, "appointments"));
        var tasks = new List<JsonObject>();
        if (root.TryGetProperty("aufgaben", out var rawTasks) && rawTasks.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in rawTasks.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.Object || (!confidential && True(item, "vertraulich"))) continue;
                var selectedTask = SelectFields(item, "id", "uid", "icsQuelleId", "syncKalenderUid", "titel", "faellig", "startDatum", "startZeit", "faelligZeit", "erledigt", "erinnern",
                    "icsStatus", "icsAusnahmen", "icsAusnahmeTermine", "icsTimezones", "individuelleErinnerungTage");
                selectedTask["icsRoundtrip"] = ReminderRaw(item);
                selectedTask["icsRangeOverrides"] = ReminderRanges(item);
                selectedTask["alarme"] = SelectAppointment(item)["alarme"]?.DeepClone();
                tasks.Add(selectedTask);
            }
        }
        tasks.AddRange(SelectCustomEntries(root, "tasks"));
        appointments.AddRange(CycleCalendar.Reminders(root));
        var settings = Child(root, "einstellungen");
        var selected = new Dictionary<string, object?>
        {
            ["version"] = 1,
            ["nurErinnerungen"] = true,
            ["termine"] = appointments,
            ["aufgaben"] = tasks,
            ["jahrestage"] = SelectArray(root, "jahrestage", item => (confidential || !True(item, "vertraulich")) && !groupExcluded(item),
                 "id", "uid", "icsQuelleId", "syncKalenderUid", "name", "datum", "typ"),
            ["einstellungen"] = new JsonObject
            {
                ["regional"] = SelectFields(Child(settings, "regional"), "timeZone", "language", "formatLocale", "hourCycle"),
                ["erinnerung"] = SelectFields(Child(settings, "erinnerung"),
                    "an", "vorlauf", "verpasste", "aufgaben", "art", "stil", "jahrestage",
                    "schulferienEinmal", "autoAusblenden")
            }
        };
        if (True(Child(settings, "erinnerung"), "schulferienEinmal"))
        {
            selected["schulferienPerioden"] = schoolHolidayOnce.Periods;
            selected["schulferienSerien"] = schoolHolidayOnce.Series;
        }
        return JsonSerializer.Serialize(selected);
    }

    private static JsonObject[] SelectCustomEntries(JsonElement root, string type)
    {
        var custom = Child(root, "customOrganizer");
        if (custom.ValueKind != JsonValueKind.Object ||
            !custom.TryGetProperty("modules", out var modules) || modules.ValueKind != JsonValueKind.Array)
            return Array.Empty<JsonObject>();
        var result = new List<JsonObject>();
        foreach (var module in modules.EnumerateArray().Take(24))
        {
            if (module.ValueKind != JsonValueKind.Object || Text(module, "type") != type || !True(module, "reminders") ||
                !module.TryGetProperty("items", out var items) || items.ValueKind != JsonValueKind.Array) continue;
            var moduleTitle = Text(module, "title");
            var moduleId = Text(module, "id");
            foreach (var item in items.EnumerateArray().Take(500))
            {
                if (item.ValueKind != JsonValueKind.Object ||
                    item.TryGetProperty("remind", out var remind) && remind.ValueKind == JsonValueKind.False) continue;
                var title = string.Join(" · ", new[] { moduleTitle, Text(item, "title") }.Where(value => value.Length > 0));
                var reminderId = $"custom:{moduleId}:{Text(item, "id")}";
                var date = Text(item, type == "appointments" ? "date" : "due");
                if (!DateTime.TryParseExact(date, "yyyy-MM-dd", CultureInfo.InvariantCulture,
                    DateTimeStyles.None, out _)) continue;
                var time = Text(item, "time");
                time = time.Length >= 5 && TimeOnly.TryParseExact(time[..5], "HH:mm",
                    CultureInfo.InvariantCulture, DateTimeStyles.None, out _) ? time[..5] : "";
                if (type == "appointments")
                {
                    var selected = new JsonObject { ["id"] = reminderId, ["datum"] = date,
                        ["zeit"] = time, ["titel"] = title, ["standardErinnerung"] = true };
                    if (item.TryGetProperty("wiederholung", out var recurrence))
                        selected["wiederholung"] = SelectFields(recurrence,
                            "art", "bis", "ordinal", "wochentag", "intervall", "daten");
                    result.Add(selected);
                }
                else
                    result.Add(new JsonObject { ["id"] = reminderId, ["titel"] = title,
                        ["faellig"] = date, ["faelligZeit"] = time,
                        ["erledigt"] = True(item, "done"), ["erinnern"] = true });
            }
        }
        return result.ToArray();
    }

    internal static IReadOnlyList<(string Key, DateTime Start, DateTime Due)> DueAppointments(
        string json, DateTime now, Dictionary<string, string>? titles = null, Dictionary<string, string>? errors = null,
        Dictionary<string, bool>? allDay = null) =>
        AppointmentReminders(json, now, titles, errors, allDay, null);

    private const string CalendarCopyPrefix = "calendar-copy:";
    private const string DetachedCopyPrefix = "detached-copy:";
    private const string DetachedCopyDigestField = "detachedCopySha256";
    private readonly record struct CalendarCopy(string Digest, string? Previous = null)
    {
        internal string Key(DateTime trigger, string? digest = null) =>
            $"{CalendarCopyPrefix}{digest ?? Digest}@{trigger.Ticks.ToString(CultureInfo.InvariantCulture)}";
    }

    private static CalendarCopy? ProjectedCalendarCopy(JsonElement item)
    {
        static bool IsDigest(string value) => value.Length == 64 && value.All(char.IsAsciiHexDigitLower);
        var digest = Text(item, "calendarCopySha256");
        var previous = Text(item, "calendarCopyPreviousSha256");
        return IsDigest(digest) ? new CalendarCopy(digest, IsDigest(previous) ? previous : null) : null;
    }

    private static string? ProjectedDetachedCopy(JsonElement item)
    {
        var digest = Text(item, DetachedCopyDigestField);
        return digest.Length == 64 && digest.All(char.IsAsciiHexDigitLower) ? digest : null;
    }

    private static IReadOnlyList<(string Key, DateTime Start, DateTime Due)> AppointmentReminders(
        string json, DateTime now, Dictionary<string, string>? titles, Dictionary<string, string>? errors,
        Dictionary<string, bool>? allDay, Dictionary<string, List<string>>? legacyKeys, bool repairCoordinates = false)
    {
        using var document = JsonDocument.Parse(json);
        var root = document.RootElement;
        var zone = CalendarRecurrence.OrganizerZone(root);
        var nowUtc = CalendarRecurrence.NowUtc(now);
        var reminder = Child(Child(root, "einstellungen"), "erinnerung");
        var lead = Math.Clamp(Number(reminder, "vorlauf", 15), 0, 120);
        var includeMissed = reminder.ValueKind != JsonValueKind.Object ||
                            !reminder.TryGetProperty("verpasste", out var missed) || missed.ValueKind != JsonValueKind.False;
        var appointments = root.TryGetProperty("termine", out var rawAppointments) ? rawAppointments : default;
        var result = new List<(string, DateTime, DateTime)>(
            SchoolHolidayOnceReminders.Due(root, now, titles, errors, allDay));
        var appointmentExcluded = ContactGroupExclusions.Create(root, kind: "appointment");
        var schoolHolidayExcluded = SchoolHolidayReminderSources.Create(root);
        var projection = True(root, "nurErinnerungen") && Number(root, "version", 0) == 1;
        var country = ConfirmedCalendarCountry(root);
        foreach (var item in appointments.ValueKind == JsonValueKind.Array ? appointments.EnumerateArray() : Enumerable.Empty<JsonElement>())
        {
            if (appointmentExcluded(item) || schoolHolidayExcluded(item)) continue;
            if (!TryStart(item, out var first)) continue;
            var duration = TryEnd(item, first, out var firstEnd) && firstEnd >= first ? firstEnd - first : TimeSpan.Zero;
            var (alarms, absolute) = AppointmentAlarms(item);
            var maximumLead = alarms.Count == 0 ? 0 : alarms.Max(alarm => alarm.OffsetMinutes);
            var maximumLag = alarms.Count == 0 ? 0 : Math.Max(0, -alarms.Min(alarm => alarm.OffsetMinutes));
            var id = Identity(item);
            if (id.Length == 0) id = $"{Text(item, "datum")}|{Text(item, "zeit")}|{Text(item, "titel")}";
            var group = absolute.Count != 0 ? null : projection ? ProjectedCalendarCopy(item) : CalendarCopyGroup(item, country);
            var detached = projection ? ProjectedDetachedCopy(item) : DetachedCopyDigest(item);
            var absoluteStart = result.Count;
            AddAbsoluteDue(result, item, id, first, absolute, nowUtc, includeMissed, zone, allDay,
                Text(item, "zeit").Length == 0, detached, legacyKeys, repairCoordinates);
            if (titles is not null && detached is not null)
                foreach (var due in result.Skip(absoluteStart)) titles.TryAdd(due.Item1, Text(item, "titel"));
            var lookback = duration + TimeSpan.FromDays(5) + TimeSpan.FromMinutes(maximumLag);
            var lower = lookback.Ticks <= nowUtc.Ticks ? nowUtc.Subtract(lookback) : DateTime.SpecifyKind(DateTime.MinValue, DateTimeKind.Utc);
            var occurrences = ExpandForReminders(item, lower, nowUtc.AddMinutes(Math.Max(8 * 1440, maximumLead)), zone, false, alarms.Any(alarm => alarm.Related == "END"), errors);
            if (repairCoordinates && occurrences.Count != 1)
                throw new InvalidDataException("Calendar repair requires exactly one occurrence.");
            foreach (var occurrence in occurrences)
            {
                var resultStart = result.Count;
                var copy = group is not null && occurrence.AllDay && occurrence.Start.Date == first.Date &&
                    (occurrence.End.Date - first.Date).Days <= 1 ? group : null;
                var start = occurrence.AllDay ? occurrence.Start.Date.AddHours(8) : occurrence.Start;
                var startUtc = occurrence.AllDay ? CalendarRecurrence.ToUtc(start, zone) : occurrence.StartUtc;
                var individualDays = Math.Clamp(Number(item, "individuelleErinnerungTage", 0), 0, 7);
                var standard = !item.TryGetProperty("standardErinnerung", out var standardNode) || standardNode.ValueKind != JsonValueKind.False || individualDays == 0;
                var existing = new HashSet<string>(StringComparer.Ordinal);
                if (individualDays > 0) AddDue(result, id, "individuell", start, start.AddDays(-individualDays), now, includeMissed,
                     zone: zone, endUtc: startUtc, occurrenceUtc: startUtc, copyGroup: copy, legacyKeys: legacyKeys, detached: detached, repairCoordinates: repairCoordinates);
                if (standard) AddDue(result, id, "standard", start, CalendarRecurrence.FromUtc(startUtc.AddMinutes(-lead), zone), now, includeMissed,
                    zone: zone, dueUtc: startUtc.AddMinutes(-lead), endUtc: startUtc, occurrenceUtc: startUtc,
                     copyGroup: copy, legacyKeys: legacyKeys, detached: detached, repairCoordinates: repairCoordinates);
                if (individualDays > 0) existing.Add($"START:{individualDays * 1440}");
                if (standard) existing.Add($"START:{lead}");
                foreach (var alarm in alarms)
                {
                    if (!existing.Add($"{alarm.Related}:{alarm.OffsetMinutes}")) continue;
                    var basisUtc = alarm.Related == "END" ? occurrence.EndUtc : startUtc;
                    var basis = CalendarRecurrence.FromUtc(basisUtc, zone);
                    AddDue(result, id, $"alarm-{alarm.Related.ToLowerInvariant()}-{alarm.OffsetMinutes}",
                        start, CalendarRecurrence.FromUtc(basisUtc.AddMinutes(-alarm.OffsetMinutes), zone), now, includeMissed, basis,
                         zone, basisUtc.AddMinutes(-alarm.OffsetMinutes), basisUtc, startUtc, copy, legacyKeys, detached, repairCoordinates);
                }
                if (titles is not null && occurrence.Summary is not null)
                    foreach (var due in result.Skip(resultStart)) titles[due.Item1] = CalendarRecurrence.TextValue(occurrence.Summary);
                else if (titles is not null && (copy is not null || detached is not null))
                    foreach (var due in result.Skip(resultStart)) titles.TryAdd(due.Item1, Text(item, "titel"));
                if (allDay is not null)
                    foreach (var due in result.Skip(resultStart)) allDay[due.Item1] = occurrence.AllDay;
            }
        }
        var seenCopies = new HashSet<string>(StringComparer.Ordinal);
        return result.Where(row => (!row.Item1.StartsWith(CalendarCopyPrefix, StringComparison.Ordinal) &&
            !row.Item1.StartsWith(DetachedCopyPrefix, StringComparison.Ordinal)) || seenCopies.Add(row.Item1)).ToArray();
    }

    private static IReadOnlyList<CalendarOccurrence> ExpandForReminders(JsonElement item, DateTime lower, DateTime upper,
        CalendarRecurrence.SourceZone zone, bool task, bool overlap, Dictionary<string, string>? errors)
    {
        try { return CalendarRecurrence.Expand(item, lower, upper, zone, task, overlap); }
        catch (Exception error) when (errors is not null && error is InvalidDataException or ArgumentException or FormatException or OverflowException or InvalidOperationException or TimeZoneNotFoundException or InvalidTimeZoneException)
        {
            var identity = Identity(item);
            if (identity.Length == 0) identity = Text(item, "titel") + "|" + Text(item, task ? "faellig" : "datum") + "|" + Text(item, task ? "faelligZeit" : "zeit");
            var id = (task ? "aufgabe:" : "termin:") + identity;
            errors[id] = (error.Data["retryable"] is true ? "pending: " : "error: ") + error.Message;
            return [];
        }
    }

    private void Check(DateTime now)
    {
        if (Interlocked.Exchange(ref running, 1) != 0) return;
        try
        {
            string snapshot;
            lock (gate) { if (!enabled) return; snapshot = data; }
            using var document = JsonDocument.Parse(snapshot);
            var reminder = Child(Child(document.RootElement, "einstellungen"), "erinnerung");
            var keepAppointmentsVisible = reminder.ValueKind == JsonValueKind.Object &&
                reminder.TryGetProperty("autoAusblenden", out var autoDismiss) && autoDismiss.ValueKind == JsonValueKind.False;
            var kind = Text(reminder, "art") is "notification" or "sound" or "both" ? Text(reminder, "art") : "both";
            var style = Text(reminder, "stil") == "magnolie" ? "magnolie" : "system";
            var titles = new Dictionary<string, string>(StringComparer.Ordinal);
            var errors = new Dictionary<string, string>(StringComparer.Ordinal);
            var allDay = new Dictionary<string, bool>(StringComparer.Ordinal);
            var legacyKeys = new Dictionary<string, List<string>>(StringComparer.Ordinal);
            IEnumerable<(string Key, DateTime Start, DateTime Due)> dueItems = AppointmentReminders(snapshot, now, titles, errors, allDay, legacyKeys);
            if (!reminder.TryGetProperty("aufgaben", out var tasksEnabled) || tasksEnabled.ValueKind != JsonValueKind.False)
                dueItems = dueItems.Concat(DueTasks(document.RootElement, reminder, now, titles, errors, allDay));
            dueItems = dueItems.Concat(DueAnniversaries(document.RootElement, reminder, now));
            ExpansionErrors = errors;
            var previousError = LastError;
            var expansionError = errors.Count == 0 ? null : string.Join("\n", errors.OrderBy(value => value.Key).Select(value => value.Key + ": " + value.Value));
            LastError = onceStateError is null ? expansionError : onceStateError +
                (expansionError is null ? "" : "\n" + expansionError);
            var pending = new List<(string Key, ReminderNotice Notice)>();
            var pendingDetachedAliases = new HashSet<string>(StringComparer.Ordinal);
            lock (gate)
                foreach (var key in reported)
                    if (!reportedAt.ContainsKey(key)) { reportedAt[key] = CalendarRecurrence.NowUtc(now); dirty = true; }
            foreach (var due in dueItems)
            {
                if (onceStateError is not null && due.Key.StartsWith(SchoolHolidayOnceReminders.Prefix, StringComparison.Ordinal)) continue;
                lock (gate)
                {
                    var timestamp = CalendarRecurrence.NowUtc(now);
                    var alreadyReported = !reported.Add(due.Key);
                    if (!alreadyReported) { reportedAt[due.Key] = timestamp; dirty = true; }
                    if (legacyKeys.TryGetValue(due.Key, out var aliases))
                    {
                        alreadyReported |= aliases.Any(reported.Contains);
                        if (due.Key.StartsWith(DetachedCopyPrefix, StringComparison.Ordinal))
                            foreach (var alias in aliases)
                            {
                                if (!reported.Add(alias)) continue;
                                reportedAt[alias] = timestamp;
                                dirty = true;
                                if (!alreadyReported) pendingDetachedAliases.Add(alias);
                            }
                    }
                    if (alreadyReported) continue;
                }
                if (due.Key.StartsWith("jahrestag:", StringComparison.Ordinal))
                {
                    pending.Add((due.Key, AnniversaryNotice(document.RootElement, due.Key, due.Start, now, kind, style)));
                    continue;
                }
                var title = titles.GetValueOrDefault(due.Key) ?? FindTitle(document.RootElement, due.Key);
                var when = FormatReminderTime(document.RootElement, due.Start, allDay.GetValueOrDefault(due.Key));
                var task = due.Key.StartsWith("aufgabe:", StringComparison.Ordinal);
                var heading = task ? NativeLocalization.Gettext("Task") : NativeLocalization.Gettext("Appointment");
                pending.Add((due.Key, new ReminderNotice(heading, $"{title}\n{when}", kind, style, !task && keepAppointmentsVisible)));
            }
            if (dirty && !Persist(now))
            {
                // A failed backup write can follow a successfully replaced
                // primary file. Keep one-shot marks in memory on uncertain
                // outcomes, and retry persistence before any later delivery.
                lock (gate)
                {
                    foreach (var item in pending)
                        if (!item.Key.StartsWith(SchoolHolidayOnceReminders.Prefix, StringComparison.Ordinal) || OnceReceiptDefinitelyAbsent(item.Key))
                        { reported.Remove(item.Key); reportedAt.Remove(item.Key); }
                    foreach (var alias in pendingDetachedAliases)
                    { reported.Remove(alias); reportedAt.Remove(alias); }
                }
                return;
            }
            foreach (var item in pending)
            {
                lock (gate) if (!enabled || data != snapshot) break;
                show(item.Notice);
            }
            if (expansionError is not null && expansionError != previousError)
            {
                RotatingLog.Append(statePath + ".log", expansionError);
                show(new ReminderNotice(NativeLocalization.Gettext("Appointment"),
                    NativeLocalization.Gettext("Some recurrence rules cannot be expanded. Their original calendar data was preserved."), "notification", "system"));
            }
        }
        catch (Exception error)
        {
            if (LastError != error.Message)
            {
                LastError = error.Message;
                RotatingLog.Append(statePath + ".log", error.ToString());
                show(new ReminderNotice(NativeLocalization.Gettext("Appointment"),
                    NativeLocalization.Gettext("Some recurrence rules cannot be expanded. Their original calendar data was preserved."), "notification", "system"));
            }
        }
        finally { Volatile.Write(ref running, 0); }
    }

    internal static string FormatReminderTime(JsonElement root, DateTime start, bool allDay)
    {
        var regional = Child(Child(root, "einstellungen"), "regional");
        var culture = CultureInfo.CurrentCulture;
        var region = Text(regional, "formatLocale").Replace('_', '-');
        if (region.Length > 0 && region != "system")
        {
            var language = Text(regional, "language").Replace('_', '-').Split('-')[0];
            if (language.Length > 0 && language != "system")
            {
                var territory = region.Split('-').Skip(1).FirstOrDefault(part => part.Length == 2 || part.All(char.IsDigit));
                region = language + (territory is null ? "" : "-" + territory);
            }
            try { culture = CultureInfo.GetCultureInfo(region); }
            catch (CultureNotFoundException) { /* Keep the system's regional format. */ }
        }
        var date = start.ToString("d", culture);
        if (allDay) return date;
        var pattern = culture.DateTimeFormat.ShortTimePattern;
        if (Text(regional, "hourCycle") == "h12")
        {
            pattern = pattern.Replace('H', 'h');
            if (!pattern.Contains('t')) pattern += " tt";
        }
        else if (Text(regional, "hourCycle") == "h23")
            pattern = pattern.Replace('h', 'H').Replace("tt", "").Replace("t", "").Trim();
        return date + " " + start.ToString(pattern, culture);
    }

    internal static IReadOnlyList<(string Key, DateTime Start, DateTime Due)> DueTasks(
        JsonElement root, JsonElement reminder, DateTime now, Dictionary<string, string>? titles = null, Dictionary<string, string>? errors = null,
        Dictionary<string, bool>? allDay = null)
    {
        if (!root.TryGetProperty("aufgaben", out var tasks) || tasks.ValueKind != JsonValueKind.Array)
            return Array.Empty<(string, DateTime, DateTime)>();
        var includeMissed = reminder.ValueKind != JsonValueKind.Object ||
                            !reminder.TryGetProperty("verpasste", out var missed) || missed.ValueKind != JsonValueKind.False;
        var result = new List<(string, DateTime, DateTime)>();
        var zone = CalendarRecurrence.OrganizerZone(root);
        var nowUtc = CalendarRecurrence.NowUtc(now);
        foreach (var task in tasks.EnumerateArray())
        {
            if (True(task, "erledigt")) continue;
            var (alarms, absolute) = AppointmentAlarms(task);
            var days = Math.Clamp(Number(task, "individuelleErinnerungTage", 0), 0, 7);
            var id = Identity(task); if (id.Length == 0) id = Text(task, "titel") + "|" + Text(task, "faellig");
            var taskId = "aufgabe:" + id;
            if (absolute.Count > 0)
            {
                var dueTime = Text(task, "faelligZeit");
                DateTime? taskDue = DateTime.TryParseExact(Text(task, "faellig") + " " + dueTime, ["yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm", "yyyy-MM-dd "],
                    CultureInfo.InvariantCulture, DateTimeStyles.None, out var dueDate) ? dueDate : null;
                AddAbsoluteDue(result, task, taskId, taskDue, absolute, nowUtc, includeMissed, zone, allDay, dueTime.Length == 0 && taskDue.HasValue);
            }
            if (!True(task, "erinnern") && days == 0 && alarms.Count == 0) continue;
            var span = DateTime.TryParseExact(Text(task, "startDatum"), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var startDay) &&
                DateTime.TryParseExact(Text(task, "faellig"), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var dueDay) ? Math.Max(0, (dueDay - startDay).TotalDays) : 0;
            var lead = Math.Max(8 * 1440, alarms.Count == 0 ? 0 : alarms.Max(alarm => alarm.OffsetMinutes));
            var lag = alarms.Count == 0 ? 0 : Math.Max(0, -alarms.Min(alarm => alarm.OffsetMinutes));
            var lookback = TimeSpan.FromDays(5 + span) + TimeSpan.FromMinutes(lag);
            var lower = lookback.Ticks <= nowUtc.Ticks ? nowUtc.Subtract(lookback) : DateTime.SpecifyKind(DateTime.MinValue, DateTimeKind.Utc);
            var occurrences = ExpandForReminders(task, lower, nowUtc.AddMinutes(lead), zone, true, true, errors);
            foreach (var occurrence in occurrences)
            {
                var resultStart = result.Count;
                var due = Text(task, "faelligZeit").Length == 0 && occurrence.AllDay ? occurrence.End.Date.AddHours(8) : occurrence.End;
                var scheduledDue = occurrence.AllDay ? CalendarRecurrence.ToUtc(due, zone) : occurrence.EndUtc;
                if (True(task, "erinnern") || days > 0)
                    AddDue(result, taskId, days > 0 ? "individuell" : "faellig", due, due.AddDays(-days), now, includeMissed, zone: zone,
                        dueUtc: days == 0 ? scheduledDue : CalendarRecurrence.ToUtc(due.AddDays(-days), zone), endUtc: scheduledDue, occurrenceUtc: scheduledDue);
                foreach (var alarm in alarms)
                {
                    var basis = alarm.Related == "END" ? occurrence.EndUtc : occurrence.StartUtc;
                    var trigger = basis.AddMinutes(-alarm.OffsetMinutes);
                    AddDue(result, taskId, $"alarm-{alarm.Related.ToLowerInvariant()}-{alarm.OffsetMinutes}", due,
                        CalendarRecurrence.FromUtc(trigger, zone), now, includeMissed, zone: zone, dueUtc: trigger,
                        endUtc: basis > trigger ? basis : trigger, occurrenceUtc: occurrence.EndUtc);
                }
                if (titles is not null && occurrence.Summary is not null)
                    foreach (var entry in result.Skip(resultStart)) titles[entry.Item1] = CalendarRecurrence.TextValue(occurrence.Summary);
                if (allDay is not null)
                    foreach (var entry in result.Skip(resultStart)) allDay[entry.Item1] = occurrence.AllDay;
            }
        }
        return result;
    }

    internal static IReadOnlyList<(string Key, DateTime Start, DateTime Due)> DueAnniversaries(
        JsonElement root, JsonElement reminder, DateTime now)
    {
        var settings = Child(reminder, "jahrestage");
        if (settings.ValueKind != JsonValueKind.Object || !settings.TryGetProperty("an", out var active) || active.ValueKind != JsonValueKind.True ||
            !root.TryGetProperty("jahrestage", out var anniversaries) || anniversaries.ValueKind != JsonValueKind.Array)
            return Array.Empty<(string, DateTime, DateTime)>();
        var leadDays = Math.Clamp(Number(settings, "tage", 1), 0, 30);
        var onDay = !settings.TryGetProperty("amTag", out var onDayNode) || onDayNode.ValueKind != JsonValueKind.False;
        var hour = Math.Clamp(Number(settings, "stunde", 8), 0, 23);
        var result = new List<(string, DateTime, DateTime)>();
        var zone = CalendarRecurrence.OrganizerZone(root);
        var localNow = CalendarRecurrence.FromUtc(CalendarRecurrence.NowUtc(now), zone);
        // Linux evaluates each anniversary alarm against the organizer's local
        // clock, not the occasion's end or the generic 72-hour catch-up window.
        void AddAnniversaryDue(string id, string mode, DateTime start, DateTime due)
        {
            var age = localNow - due;
            if (age < TimeSpan.Zero || age > TimeSpan.FromHours(14)) return;
            // Keep the existing receipt coordinate: occurrence (not trigger) and mode.
            var stamp = start.ToString("yyyyMMddHHmm", CultureInfo.InvariantCulture);
            result.Add(($"jahrestag:{id}@{stamp}:{mode}", start, due));
        }

        var groupExcluded = ContactGroupExclusions.Create(root);
        foreach (var item in anniversaries.EnumerateArray())
        {
            if (groupExcluded(item)) continue;
            if (!ExchangeCodec.TryParseCanonicalDate(Text(item, "datum"), out _, out var month, out var day)) continue;
            foreach (var year in new[] { localNow.Year - 1, localNow.Year, localNow.Year + 1 }.Where(year => year is >= 1 and <= 9999))
            {
                var occurrenceDay = month == 2 && day == 29 && !DateTime.IsLeapYear(year) ? 28 : day;
                var occurrence = new DateOnly(year, month, occurrenceDay);
                var start = occurrence.ToDateTime(new TimeOnly(hour, 0));
                var id = Identity(item); if (id.Length == 0) id = Text(item, "name") + $"|{month:00}-{day:00}";
                if (leadDays > 0) AddAnniversaryDue(id, "vorlauf", start, start.AddDays(-leadDays));
                if (onDay || leadDays == 0) AddAnniversaryDue(id, "am-tag", start, start);
            }
        }
        return result;
    }

    // Keep these IDs and legacy English/German aliases aligned with Linux JT_TYPEN.
    private static readonly (string Id, string Message, string German)[] AnniversaryTypes =
    [
        ("birthday", "Birthday", "Geburtstag"),
        ("death-anniversary", "Death anniversary", "Todestag"),
        ("wedding-anniversary", "Wedding anniversary", "Hochzeitstag"),
        ("partnership-anniversary", "Partnership anniversary", "Partnerschaftstag"),
        ("name-day", "Name day", "Namenstag"),
        ("baptism", "Baptism", "Tauftag"),
        ("first-communion", "First Communion", "Kommunion"),
        ("confirmation", "Confirmation", "Konfirmation"),
        ("catholic-confirmation", "Catholic confirmation", "Firmung"),
        ("anniversary", "Anniversary", "Jubiläum"),
        ("club-anniversary", "Club anniversary", "Vereinsjubiläum"),
        ("work-anniversary", "Work anniversary", "Dienstjubiläum"),
        ("founding-day", "Founding day", "Gründungstag"),
        ("memorial-day", "Memorial day", "Gedenktag"),
        ("other", "Other", "Sonstiges")
    ];

    private static string? AnniversaryTypeMessage(string type)
    {
        if (type.Length == 0) return null;
        var alias = string.Join(" ", type.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        // Explicit stored IDs and legacy labels take priority over translated aliases.
        foreach (var entry in AnniversaryTypes)
            if (string.Equals(entry.Id, alias, StringComparison.OrdinalIgnoreCase) ||
                CultureInfo.InvariantCulture.CompareInfo.Compare(entry.Message, alias, CompareOptions.IgnoreCase | CompareOptions.IgnoreNonSpace) == 0 ||
                CultureInfo.InvariantCulture.CompareInfo.Compare(entry.German, alias, CompareOptions.IgnoreCase | CompareOptions.IgnoreNonSpace) == 0)
                return entry.Message;
        // Preserve the existing localized birthday/wedding recognition, then
        // accept other translated labels only if their meaning is unambiguous.
        if (NativeLocalization.IsTranslation("Birthday", alias)) return "Birthday";
        if (NativeLocalization.IsTranslation("Wedding anniversary", alias)) return "Wedding anniversary";
        var matches = AnniversaryTypes.Where(entry => NativeLocalization.IsTranslation(entry.Message, alias)).Take(2).ToArray();
        return matches.Length == 1 ? matches[0].Message : null;
    }

    internal static ReminderNotice AnniversaryNotice(JsonElement root, string key, DateTime occurrence,
        DateTime now, string kind, string style)
    {
        var separator = key.LastIndexOf('@');
        var id = key[10..(separator > 10 ? separator : key.Length)];
        var item = default(JsonElement);
        if (root.TryGetProperty("jahrestage", out var entries) && entries.ValueKind == JsonValueKind.Array)
            foreach (var candidate in entries.EnumerateArray())
                if (Identity(candidate) == id || id == Text(candidate, "name") + "|" + Text(candidate, "datum")[Math.Max(0, Text(candidate, "datum").Length - 5)..])
                { item = candidate; break; }
        var name = Text(item, "name").Trim();
        if (name.Length == 0) name = NativeLocalization.Gettext("Someone");
        var type = Text(item, "typ").Trim();
        var typeMessage = AnniversaryTypeMessage(type);
        var birthday = typeMessage == "Birthday";
        var wedding = typeMessage == "Wedding anniversary";
        var localNow = CalendarRecurrence.FromUtc(CalendarRecurrence.NowUtc(now), CalendarRecurrence.OrganizerZone(root));
        var days = (occurrence.Date - localNow.Date).Days;
        var when = days switch
        {
            0 => NativeLocalization.Gettext("today"),
            1 => NativeLocalization.Gettext("tomorrow"),
            2 => NativeLocalization.Gettext("the day after tomorrow"),
            _ => occurrence.ToString("d", CultureInfo.CurrentCulture)
        };
        var heading = birthday ? days == 0 ? NativeLocalization.Gettext("Birthday today") : NativeLocalization.Gettext("Birthday") :
            wedding ? NativeLocalization.Gettext("Wedding anniversary") : NativeLocalization.Gettext("Anniversary");
        // The general heading is unchanged; the body must retain the actual
        // occasion (including a custom label) even when delivered afterwards.
        var typeLabel = typeMessage is not null ? NativeLocalization.Gettext(typeMessage) :
            type.Length > 0 ? type : heading;
        var body = name + ": " + typeLabel + " — " + when;
        if (birthday && days is >= 0 and <= 2)
        {
            var args = new[] { name, when }; var index = 0;
            body = System.Text.RegularExpressions.Regex.Replace(NativeLocalization.Gettext("%s has a birthday %s."),
                "%s", _ => args[Math.Min(index++, args.Length - 1)]);
        }
        var settings = Child(Child(Child(root, "einstellungen"), "erinnerung"), "jahrestage");
        return new ReminderNotice(heading, body, kind, style, !True(settings, "autoAusblenden"));
    }

    private static void AddDue(List<(string Key, DateTime Start, DateTime Due)> result, string id,
        string mode, DateTime start, DateTime due, DateTime now, bool includeMissed, DateTime? reminderEnd = null,
        CalendarRecurrence.SourceZone? zone = null, DateTime? dueUtc = null, DateTime? endUtc = null, DateTime? occurrenceUtc = null,
        CalendarCopy? copyGroup = null, Dictionary<string, List<string>>? legacyKeys = null, string? detached = null,
        bool repairCoordinates = false)
    {
        var end = reminderEnd ?? start;
        zone ??= CalendarRecurrence.Zone("system");
        var instant = CalendarRecurrence.NowUtc(now);
        var trigger = dueUtc ?? CalendarRecurrence.ToUtc(due, zone);
        var endInstant = endUtc ?? CalendarRecurrence.ToUtc(end, zone);
        if (trigger > endInstant) endInstant = trigger;
        if (!repairCoordinates && (instant < trigger || instant > endInstant.AddHours(72) ||
            !includeMissed && instant > endInstant.AddMinutes(5))) return;
        var stamp = start.ToString(start.Second == 0 ? "yyyyMMddHHmm" : "yyyyMMddHHmmss", CultureInfo.InvariantCulture);
        if (occurrenceUtc is not null && zone.IsAmbiguousTime(DateTime.SpecifyKind(start, DateTimeKind.Unspecified)))
            stamp += ":utc-" + occurrenceUtc.Value.ToString("yyyyMMddHHmmss", CultureInfo.InvariantCulture);
        var key = $"{id}@{stamp}:{mode}";
        if (detached is not null && occurrenceUtc is { } occurrence)
            key = DetachedReminderKey(detached, mode, trigger, occurrence, key, legacyKeys);
        else if (copyGroup is { } copy)
        {
            var copyKey = copy.Key(trigger);
            if (legacyKeys is not null)
            {
                if (!legacyKeys.TryGetValue(copyKey, out var aliases)) legacyKeys.Add(copyKey, aliases = []);
                aliases.Add(key);
                if (copy.Previous is not null) aliases.Add(copy.Key(trigger, copy.Previous));
            }
            key = copyKey;
        }
        result.Add((key, start, due));
    }

    private static void AddAbsoluteDue(List<(string Key, DateTime Start, DateTime Due)> result, JsonElement item,
        string id, DateTime? calendarTime, IReadOnlyList<DateTime> triggers, DateTime nowUtc, bool includeMissed,
        CalendarRecurrence.SourceZone zone, Dictionary<string, bool>? allDay, bool isAllDay,
        string? detached = null, Dictionary<string, List<string>>? legacyKeys = null, bool repairCoordinates = false)
    {
        if (triggers.Count == 0 || Text(item, "icsStatus").Equals("CANCELLED", StringComparison.OrdinalIgnoreCase) ||
            CalendarRecurrence.Properties(item).Any(property => property.Name == "STATUS" &&
                property.Value.Equals("CANCELLED", StringComparison.OrdinalIgnoreCase))) return;
        foreach (var trigger in triggers)
        {
            var age = nowUtc - trigger;
            if (!repairCoordinates && (age < TimeSpan.Zero || age > TimeSpan.FromHours(72) ||
                !includeMissed && age > TimeSpan.FromMinutes(5)))
                continue;
            var due = CalendarRecurrence.FromUtc(trigger, zone);
            var key = $"{id}@{trigger.ToString("yyyyMMddHHmmss", CultureInfo.InvariantCulture)}:alarm-absolute";
            if (detached is not null) key = DetachedReminderKey(detached, "absolute", trigger, null, key, legacyKeys);
            result.Add((key, calendarTime ?? due, due));
            if (allDay is not null) allDay[key] = isAllDay;
        }
    }

    private static string DetachedReminderKey(string digest, string mode, DateTime trigger, DateTime? occurrenceUtc,
        string localKey, Dictionary<string, List<string>>? legacyKeys)
    {
        var occurrence = occurrenceUtc?.Ticks.ToString(CultureInfo.InvariantCulture) ?? "";
        var key = $"{DetachedCopyPrefix}{digest}@{occurrence}:{mode}:{trigger.Ticks.ToString(CultureInfo.InvariantCulture)}";
        if (legacyKeys is not null)
        {
            if (!legacyKeys.TryGetValue(key, out var aliases)) legacyKeys.Add(key, aliases = []);
            aliases.Add(localKey);
        }
        return key;
    }

    internal static Dictionary<string, string[]> CalendarRepairCoordinates(JsonObject book, JsonObject row)
    {
        var element = JsonSerializer.SerializeToElement(row);
        if (!TryStart(element, out var first) || DetachedCopyDigest(element) is not { } digest)
            throw new InvalidDataException("Calendar repair has no exact alarm identity.");
        var profile = new JsonObject
        {
            ["version"] = 1,
            ["nurErinnerungen"] = true,
            ["termine"] = new JsonArray(SelectAppointment(element)),
            ["einstellungen"] = book["einstellungen"]?.DeepClone() ?? new JsonObject()
        };
        var zone = CalendarRecurrence.OrganizerZone(JsonSerializer.SerializeToElement(profile));
        var aliases = new Dictionary<string, List<string>>(StringComparer.Ordinal);
        AppointmentReminders(profile.ToJsonString(), CalendarRecurrence.ToUtc(first, zone), null, null, null, aliases,
            repairCoordinates: true);
        var prefix = DetachedCopyPrefix + digest + "@";
        var result = new Dictionary<string, string[]>(StringComparer.Ordinal);
        foreach (var (key, keys) in aliases)
        {
            if (!key.StartsWith(prefix, StringComparison.Ordinal) || keys.Distinct(StringComparer.Ordinal).Count() != 1)
                throw new InvalidDataException("Calendar repair has ambiguous alarm coordinates.");
            result.Add(key[prefix.Length..], [key, keys[0]]);
        }
        return result;
    }

    private static bool TryStart(JsonElement item, out DateTime start)
    {
        start = default;
        if (!DateOnly.TryParseExact(Text(item, "datum"), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date)) return false;
        var timeText = Text(item, "zeit");
        var time = new TimeOnly(8, 0);
        if (timeText.Length > 0 && !TimeOnly.TryParseExact(timeText, ["HH:mm", "HH:mm:ss"], CultureInfo.InvariantCulture, DateTimeStyles.None, out time)) return false;
        start = date.ToDateTime(time);
        return true;
    }

    private static bool TryEnd(JsonElement item, DateTime start, out DateTime end)
    {
        end = start;
        var dateText = Text(item, "endDatum");
        var date = dateText.Length == 0
            ? DateOnly.FromDateTime(start)
            : DateOnly.TryParseExact(dateText, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsedDate) ? parsedDate : default;
        if (date == default) return false;
        var timeText = Text(item, "endZeit");
        var time = TimeOnly.FromDateTime(start);
        if (timeText.Length > 0 && !TimeOnly.TryParseExact(timeText, ["HH:mm", "HH:mm:ss"], CultureInfo.InvariantCulture, DateTimeStyles.None, out time)) return false;
        end = date.ToDateTime(time);
        return true;
    }

    private static (IReadOnlyList<(int OffsetMinutes, string Related)> Relative, IReadOnlyList<DateTime> Absolute)
        AppointmentAlarms(JsonElement item)
    {
        var result = new List<(int, string)>();
        var absolute = new HashSet<DateTime>();
        if (item.TryGetProperty("alarme", out var values) && values.ValueKind == JsonValueKind.Array)
        foreach (var alarm in values.EnumerateArray().Take(32))
        {
            if (alarm.ValueKind != JsonValueKind.Object ||
                alarm.TryGetProperty("aktiviert", out var enabled) && enabled.ValueKind == JsonValueKind.False ||
                alarm.TryGetProperty("bearbeitbar", out var editable) && editable.ValueKind == JsonValueKind.False ||
                Text(alarm, "aktion") is { Length: > 0 } action && action != "display" ||
                 !alarm.TryGetProperty("offsetMinuten", out var offsetNode) || offsetNode.ValueKind != JsonValueKind.Number ||
                !offsetNode.TryGetInt32(out var offset) || offset is < 0 or > 525600) continue;
            result.Add((offset, string.Equals(Text(alarm, "related"), "END", StringComparison.OrdinalIgnoreCase)
                ? "END" : "START"));
        }
        if (item.TryGetProperty("icsRoundtrip", out var raw) && raw.ValueKind == JsonValueKind.Array)
        {
            var inAlarm = false; var display = false; CalendarRecurrence.Property? trigger = null;
            foreach (var line in raw.EnumerateArray())
            {
                if (line.ValueKind != JsonValueKind.String || CalendarRecurrence.ParseProperty(line.GetString()!) is not { } property) continue;
                if (property.Name == "BEGIN" && property.Value == "VALARM") { inAlarm = true; display = false; trigger = null; }
                else if (inAlarm && property.Name == "ACTION") display = property.Value.Equals("DISPLAY", StringComparison.OrdinalIgnoreCase);
                else if (inAlarm && property.Name == "TRIGGER") trigger = property;
                else if (inAlarm && property.Name == "END" && property.Value == "VALARM")
                {
                    if (display && trigger is { } alarmTrigger)
                    {
                        if (alarmTrigger.Parameter("VALUE").Equals("DATE-TIME", StringComparison.OrdinalIgnoreCase))
                        {
                            if (alarmTrigger.Parameter("TZID").Length == 0 && alarmTrigger.Parameter("RELATED").Length == 0 &&
                                DateTime.TryParseExact(alarmTrigger.Value, "yyyyMMdd'T'HHmmss'Z'", CultureInfo.InvariantCulture,
                                    DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out var instant))
                                absolute.Add(instant);
                        }
                        else if (TryAlarmOffset(alarmTrigger.Value, out var offset))
                            result.Add((offset, alarmTrigger.Parameter("RELATED") == "END" ? "END" : "START"));
                    }
                    inAlarm = false;
                }
            }
        }
        return (result.Distinct().ToArray(), absolute.Order().ToArray());
    }

    private static bool TryAlarmOffset(string value, out int minutes)
    {
        minutes = 0;
        try
        {
            var duration = CalendarRecurrence.Duration(value.TrimStart('-'));
            if (duration.TotalMinutes > 525600) return false;
            minutes = checked((int)Math.Ceiling(duration.TotalMinutes)) * (value.StartsWith('-') ? 1 : -1);
            return true;
        }
        catch (InvalidDataException) { return false; }
    }

    private static string FindTitle(JsonElement root, string key)
    {
        var separator = key.LastIndexOf('@');
        var id = separator > 0 ? key[..separator] : key;
        if (id.StartsWith("aufgabe:", StringComparison.Ordinal))
            return FindItemTitle(root, "aufgaben", id[8..], "titel", NativeLocalization.Gettext("Task"));
        if (id.StartsWith("jahrestag:", StringComparison.Ordinal))
            return FindItemTitle(root, "jahrestage", id[10..], "name", NativeLocalization.Gettext("Anniversary"));
        if (root.TryGetProperty("termine", out var appointments) && appointments.ValueKind == JsonValueKind.Array)
            foreach (var item in appointments.EnumerateArray())
                if (Identity(item) == id || key.StartsWith($"{Text(item, "datum")}|{Text(item, "zeit")}|{Text(item, "titel")}@", StringComparison.Ordinal))
                    return Text(item, "titel") is { Length: > 0 } title ? title : NativeLocalization.Gettext("Appointment");
        return NativeLocalization.Gettext("Appointment");
    }

    private static string FindItemTitle(JsonElement root, string collection, string id, string titleField, string fallback)
    {
        if (root.TryGetProperty(collection, out var items) && items.ValueKind == JsonValueKind.Array)
            foreach (var item in items.EnumerateArray())
                if (Identity(item) == id || id.StartsWith(Text(item, titleField) + "|", StringComparison.Ordinal))
                    return Text(item, titleField) is { Length: > 0 } title ? title : fallback;
        return fallback;
    }

    private bool Persist(DateTime now)
    {
        if (onceStateError is not null) { dirty = false; return true; }
        try
        {
            string[] values;
            Dictionary<string, DateTime> timestamps;
            lock (gate)
            {
                // Follow-up alarms can be delivered long after their occurrence started.
                var cutoff = CalendarRecurrence.NowUtc(now).AddDays(-10);
                foreach (var key in reported.Where(key => !key.StartsWith(SchoolHolidayOnceReminders.Prefix, StringComparison.Ordinal) &&
                    reportedAt.TryGetValue(key, out var timestamp) && timestamp < cutoff).ToArray())
                { reported.Remove(key); reportedAt.Remove(key); }
                values = reported.Order().ToArray();
                timestamps = values.ToDictionary(key => key, key => reportedAt[key], StringComparer.Ordinal);
            }
            store.WriteRecoverableJson(statePath, JsonSerializer.Serialize(new { version = 2, reported = values, reportedAt = timestamps }));
            dirty = false;
            return true;
        }
        catch (Exception error) { LastError = error.Message; return false; }
    }

    private bool OnceReceiptDefinitelyAbsent(string key)
    {
        try
        {
            var actual = store.Read(statePath, 64 * 1024 * 1024);
            if (actual is null) return !File.Exists(AtomicStore.BackupPath(statePath));
            using var document = JsonDocument.Parse(actual);
            var values = document.RootElement.ValueKind == JsonValueKind.Array ? document.RootElement :
                document.RootElement.ValueKind == JsonValueKind.Object && document.RootElement.TryGetProperty("reported", out var saved) ? saved : default;
            return values.ValueKind == JsonValueKind.Array && values.EnumerateArray().All(value =>
                value.ValueKind == JsonValueKind.String && value.GetString() != key);
        }
        catch (Exception) { return false; }
    }

    private static JsonObject[] SelectArray(JsonElement root, string name, Func<JsonElement, bool> include,
        params string[] fields) =>
        root.TryGetProperty(name, out var values) && values.ValueKind == JsonValueKind.Array
            ? values.EnumerateArray().Where(item => item.ValueKind == JsonValueKind.Object && include(item))
                .Select(item => SelectFields(item, fields)).ToArray()
            : Array.Empty<JsonObject>();

    private static JsonObject[] SelectAppointments(JsonElement root, Func<JsonElement, bool> include)
    {
        var country = ConfirmedCalendarCountry(root);
        return root.TryGetProperty("termine", out var values) && values.ValueKind == JsonValueKind.Array
            ? values.EnumerateArray().Where(item => item.ValueKind == JsonValueKind.Object && include(item))
                .Select(item => SelectAppointment(item, country)).ToArray()
            : Array.Empty<JsonObject>();
    }

    private static JsonObject SelectAppointment(JsonElement item, string country = "")
    {
        var result = SelectFields(item, "id", "uid", "icsQuelleId", "syncKalenderUid", "datum", "zeit", "endDatum", "endZeit", "titel",
            "individuelleErinnerungTage", "standardErinnerung", "wiederholung", "icsAusnahmen",
            "icsZusatzDaten", "icsZusatzTermine", "icsAusnahmeTermine", "icsStatus", "icsTimezones");
        result["icsRoundtrip"] = ReminderRaw(item);
        result["icsRangeOverrides"] = ReminderRanges(item);
        if (CalendarCopyGroup(item, country) is { } copy)
        {
            result["calendarCopySha256"] = copy.Digest;
            if (copy.Previous is not null) result["calendarCopyPreviousSha256"] = copy.Previous;
        }
        if (DetachedCopyDigest(item) is { } detached) result[DetachedCopyDigestField] = detached;
        if (!item.TryGetProperty("alarme", out var alarms) || alarms.ValueKind != JsonValueKind.Array) return result;
        var selected = new JsonArray();
        foreach (var alarm in alarms.EnumerateArray().Take(32))
            if (alarm.ValueKind == JsonValueKind.Object &&
                (!alarm.TryGetProperty("bearbeitbar", out var editable) || editable.ValueKind != JsonValueKind.False))
                selected.Add(SelectFields(alarm, "offsetMinuten", "aktiviert", "related", "aktion"));
        result["alarme"] = selected;
        return result;
    }

    private static string ConfirmedCalendarCountry(JsonElement root)
    {
        var place = Child(Child(root, "einstellungen"), "ort");
        var country = Text(place, "land");
        return country == Text(place, "motivLand") ? country : "";
    }

    private static string? AdventAlias(string title, DateOnly day, string country)
    {
        if (country is not ("DE" or "AT") || day.Year < 1950 || day.DayOfWeek != DayOfWeek.Sunday) return null;
        var fourth = new DateOnly(day.Year, 12, 24);
        fourth = fourth.AddDays(-(int)fourth.DayOfWeek);
        var sunday = 4 - (fourth.DayNumber - day.DayNumber) / 7;
        if (sunday is < 1 or > 4) return null;
        var word = new[] { "Erster", "Zweiter", "Dritter", "Vierter" }[sunday - 1];
        return title.Trim().Equals($"{sunday}. Advent", StringComparison.OrdinalIgnoreCase) ||
            title.Trim().Equals($"{word} Advent", StringComparison.OrdinalIgnoreCase) ? $"advent:{sunday}" : null;
    }

    private static CalendarCopy? CalendarCopyGroup(JsonElement item, string country)
    {
        var date = Text(item, "datum");
        var end = Text(item, "endDatum");
        var uid = Text(item, "uid");
        bool HasEntries(string key) => item.TryGetProperty(key, out var value) &&
            value.ValueKind == JsonValueKind.Array && value.GetArrayLength() > 0;
        if (!True(item, "sync") || uid.Length == 0 || !DateOnly.TryParseExact(date, "yyyy-MM-dd",
                CultureInfo.InvariantCulture, DateTimeStyles.None, out var day) ||
            Text(item, "zeit").Length != 0 || Text(item, "endZeit").Length != 0 || end.Length != 0 && end != date ||
            True(item, "vertraulich") || Text(Child(item, "organisator"), "uri").Length != 0 ||
            HasEntries("teilnehmer") || HasEntries("kalenderAnhaenge") ||
            Text(Child(item, "wiederholung"), "art") is not ("" or "none" or "keine") ||
            HasEntries("icsZusatzDaten") || HasEntries("icsZusatzTermine") || HasEntries("icsAusnahmen") ||
            HasEntries("icsAusnahmeTermine") || HasEntries("icsOverrides") || HasEntries("icsRangeOverrides"))
            return null;
        if (HasEntries("alarme") && item.GetProperty("alarme").EnumerateArray().Any(alarm =>
                !True(alarm, "bearbeitbar") || Text(alarm, "aktion") != "display"))
            return null;
        var properties = CalendarRecurrence.Properties(item);
        if (!properties.Any(property => property.Name == "TRANSP" && property.Value.Equals("TRANSPARENT", StringComparison.OrdinalIgnoreCase)) ||
            properties.Any(property => property.Name is "RRULE" or "RDATE" or "EXDATE" or "EXRULE" or "RECURRENCE-ID"))
            return null;
        var evidence = new
        {
            date, uid, title = Text(item, "titel").Normalize(), place = Text(item, "ort").Normalize(),
            notes = Text(item, "notiz").Normalize(), categories = Text(item, "kategorien"),
            accent = Text(item, "akzentFarbe"), provisional = True(item, "vorlaeufig"),
            cost = Text(item, "kostenstelle"), customer = Text(item, "kunde"),
            status = Text(item, "icsStatus"), rawStatus = properties.FirstOrDefault(property => property.Name == "STATUS").Value,
            summary = (string?)properties.FirstOrDefault(property => property.Name == "SUMMARY").Value,
            location = properties.FirstOrDefault(property => property.Name == "LOCATION").Value
        };
        static string Hash<T>(T value) => Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(value)))
            .ToLowerInvariant();
        var original = Hash(evidence);
        var source = Text(item, "icsQuelleId") + Text(item, "syncKalenderUid") + Text(Child(item, "kalenderQuelle"), "id");
        var alias = source.Length == 0 ? null : AdventAlias(evidence.title, day, country);
        if (alias is null) return new CalendarCopy(original);
        var canonicalSummary = evidence.summary is null || AdventAlias(evidence.summary, day, country) == alias
            ? null : evidence.summary;
        return new CalendarCopy(Hash(new { advent = alias, occurrence = evidence with { title = alias, summary = canonicalSummary } }), original);
    }

    internal static string? DetachedCopyDigest(JsonElement item)
    {
        var wireUid = Text(item, "icsSerienUid");
        if (new[] { Text(item, "id"), Text(item, "icsQuelleId"), wireUid }
            .Any(value => value.Length is 0 or > 2048 || value.Any(char.IsControl))) return null;
        if (!item.TryGetProperty("icsRoundtrip", out var lines) || lines.ValueKind != JsonValueKind.Array) return null;
        var rawIds = lines.EnumerateArray().Where(line => line.ValueKind == JsonValueKind.String)
            .Select(line => line.GetString()!).Where(line =>
                line.StartsWith("RECURRENCE-ID:", StringComparison.OrdinalIgnoreCase) ||
                line.StartsWith("RECURRENCE-ID;", StringComparison.OrdinalIgnoreCase)).ToArray();
        if (rawIds.Length != 1 || rawIds[0].Length > 8192 || rawIds[0].Any(char.IsControl)) return null;
        var properties = CalendarRecurrence.Properties(item);
        var identities = properties.Where(property => property.Name == "RECURRENCE-ID").ToArray();
        var wireIds = properties.Where(property => property.Name == "UID").ToArray();
        if (identities.Length != 1 || wireIds.Length > 1 || wireIds.Any(property =>
            property.Parameters.Length != 0 || CalendarRecurrence.TextValue(property.Value) != wireUid)) return null;
        var identity = identities[0];
        var parameters = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var parameter in identity.Parameters)
        {
            var parts = parameter.Split('=', 2);
            if (parts.Length != 2 || parts[0].ToUpperInvariant() is not ("VALUE" or "TZID" or "RANGE") ||
                parts[1].Length == 0 || !parameters.TryAdd(parts[0], identity.Parameter(parts[0]))) return null;
        }
        var stamp = identity.Value;
        var allDay = stamp.Length == 8;
        var utc = stamp.EndsWith('Z');
        var format = allDay ? "yyyyMMdd" : utc ? "yyyyMMdd'T'HHmmss'Z'" : "yyyyMMdd'T'HHmmss";
        if (!DateTime.TryParseExact(stamp, format, CultureInfo.InvariantCulture, DateTimeStyles.None, out _) ||
            parameters.TryGetValue("VALUE", out var type) &&
                !type.Equals(allDay ? "DATE" : "DATE-TIME", StringComparison.OrdinalIgnoreCase) ||
            parameters.TryGetValue("RANGE", out var range) && !range.Equals("THISANDFUTURE", StringComparison.OrdinalIgnoreCase) ||
            parameters.TryGetValue("TZID", out var tzid) && (allDay || utc || tzid.Length == 0)) return null;
        try
        {
            // Only the digest enters the reduced background projection.
            var content = JsonNode.Parse(item.GetRawText())!.AsObject();
            content.Remove("id");
            return Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(content))).ToLowerInvariant();
        }
        catch (ArgumentException) { return null; }
    }

    private static JsonArray ReminderRaw(JsonElement item)
    {
        var result = new JsonArray();
        if (!item.TryGetProperty("icsRoundtrip", out var lines) || lines.ValueKind != JsonValueKind.Array) return result;
        foreach (var line in lines.EnumerateArray())
            if (line.ValueKind == JsonValueKind.String && CalendarRecurrence.ParseProperty(line.GetString()!) is { } property &&
                 (property.Name is "DTSTART" or "DTEND" or "DUE" or "DURATION" or "RRULE" or "RDATE" or "EXDATE" or "EXRULE" or "RECURRENCE-ID" or "STATUS" or "SUMMARY" or "LOCATION" or "ACTION" or "TRIGGER" ||
                 property.Name is "BEGIN" or "END" && property.Value == "VALARM"))
            {
                var parameters = property.Parameters.Where(value => new[] { "TZID", "VALUE", "RELATED", "RANGE" }.Contains(value.Split('=', 2)[0].ToUpperInvariant()));
                result.Add(property.Name + string.Concat(parameters.Select(value => ";" + value)) + ":" + property.Value);
            }
        return result;
    }

    private static JsonArray ReminderRanges(JsonElement item)
    {
        var result = new JsonArray();
        if (!item.TryGetProperty("icsRangeOverrides", out var ranges) || ranges.ValueKind != JsonValueKind.Array) return result;
        foreach (var range in ranges.EnumerateArray().Where(value => value.ValueKind == JsonValueKind.Array))
        {
            using var wrapper = JsonDocument.Parse(new JsonObject { ["icsRoundtrip"] = JsonNode.Parse(range.GetRawText()) }.ToJsonString());
            result.Add(ReminderRaw(wrapper.RootElement));
        }
        return result;
    }

    private static JsonObject SelectFields(JsonElement source, params string[] fields)
    {
        var result = new JsonObject();
        if (source.ValueKind != JsonValueKind.Object) return result;
        foreach (var field in fields)
            if (source.TryGetProperty(field, out var value)) result[field] = JsonNode.Parse(value.GetRawText());
        return result;
    }

    private static JsonElement Child(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var child) && child.ValueKind == JsonValueKind.Object ? child : default;
    private static string Text(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";
    private static int Number(JsonElement element, string name, int fallback) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var number) ? number : fallback;
    private static bool True(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.True;

    private static string Identity(JsonElement item)
    {
        var id = Text(item, "id"); if (id.Length > 0) return id;
        var uid = Text(item, "uid"); if (uid.Length == 0) return "";
        var source = Text(item, "icsQuelleId"); if (source.Length == 0) source = Text(item, "syncKalenderUid");
        return source.Length == 0 ? uid : $"scope:{source.Length}:{source}:{uid}";
    }

    public void Dispose()
    {
        lock (gate) { enabled = false; timer?.Dispose(); timer = null; }
    }

    internal async Task ShutdownAsync()
    {
        System.Threading.Timer? current;
        lock (gate) { enabled = false; current = timer; timer = null; }
        if (current is not null) await current.DisposeAsync().ConfigureAwait(false);
        while (Volatile.Read(ref running) != 0) await Task.Delay(10).ConfigureAwait(false);
    }
}
