using System.Text;
using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal static class BridgeDispatcherContract
{
    internal const int MaximumCharacters = 384 * 1024 * 1024;
    internal const int MaximumUtf8Bytes = 384 * 1024 * 1024;
    private static readonly UTF8Encoding StrictUtf8 = new(false, true);
    private static readonly IReadOnlyDictionary<string, Schema> Schemas = new Dictionary<string, Schema>(StringComparer.Ordinal)
    {
        ["bereit"] = S(), ["entsperren"] = S(T("kennwort")),
        ["reminder_privacy_status"] = S(T("requestId")),
        ["password_status"] = S(T("requestId")),
        ["mcp_antwort"] = S(T("session"), T("invocation"), new Field("response", true, [JsonValueKind.Object, JsonValueKind.Null])),
        ["kennwort_setzen"] = S(T("alt"), T("neu"), O("sicherungen", JsonValueKind.True, JsonValueKind.False), O("sicherungsordner", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String), O("expectedBookRevision", JsonValueKind.String)),
        ["kennwort_entfernen"] = S(T("alt"), O("sicherungsordner", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String), O("expectedBookRevision", JsonValueKind.String)),
        ["speichern"] = S(N("id"), T("text"), O("kontaktePruefen", JsonValueKind.True, JsonValueKind.False),
            O("baumSyncLauf", JsonValueKind.Object, JsonValueKind.Null), O("kontaktOriginalLauf", JsonValueKind.String),
            O("notesOriginalLauf", JsonValueKind.String), O("personalConnectionLauf", JsonValueKind.Object)),
        ["contributor_pruefen"] = S(T("key")), ["beenden"] = S(), ["beenden_bereit"] = S(), ["beenden_abgebrochen"] = S(),
        ["notes_original_save_cancel"] = S(T("token")),
        ["notes_original_ready"] = S(T("token"), B("bereit")),
        ["notes_setup_prepared"] = S(T("token"), B("bereit"), T("standSha256")),
        ["ablage_kopieren"] = S(T("text")), ["ablage_holen"] = S(), ["sicherung"] = S(T("pfad"), T("kennwort"), O("requestId", JsonValueKind.String)), ["sicherung_waehlen"] = S(),
        ["sicherung_pruefen"] = S(T("pfad"), T("kennwort"), O("requestId", JsonValueKind.String)),
        ["sicherung_wiederherstellen"] = S(T("pfad"), T("kennwort"), O("sicherungsordner", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)), ["journal_liste"] = S(O("requestId", JsonValueKind.String)), ["journal_erzeugen"] = S(O("requestId", JsonValueKind.String)), ["journal_manuell"] = S(O("requestId", JsonValueKind.String)),
        ["cloud_sicherung_status"] = S(O("requestId", JsonValueKind.String)), ["cloud_sicherung_kennwort"] = S(T("kennwort"), O("requestId", JsonValueKind.String)), ["cloud_sicherung_test"] = S(O("requestId", JsonValueKind.String), O("sourceToken", JsonValueKind.String)),
        ["journal_vorschau"] = S(O("snapshotId", JsonValueKind.String), O("id", JsonValueKind.String), O("requestId", JsonValueKind.String), O("verify", JsonValueKind.True, JsonValueKind.False)), ["journal_intervall"] = S(T("intervall")), ["journal_anzahl"] = S(N("maximum")),
        ["journal_einstellungen_setzen"] = S(T("intervall"), T("modus"), N("maximum"), N("tage"), O("requestId", JsonValueKind.String)),
        ["journal_aufbewahrung"] = S(T("modus"), N("maximum"), N("tage")),
        ["journal_loeschen"] = S(O("snapshotId", JsonValueKind.String), O("id", JsonValueKind.String), O("snapshotIds", JsonValueKind.Array), O("expectedRevisions", JsonValueKind.Object), O("requestId", JsonValueKind.String)), ["journal_wiederherstellen"] = S(O("snapshotId", JsonValueKind.String), O("id", JsonValueKind.String), O("bereiche", JsonValueKind.Array), O("modus", JsonValueKind.String), O("expectedRevision", JsonValueKind.String), O("requestId", JsonValueKind.String)),
        ["mutations_snapshot"] = S(T("token"), T("reason")), ["gesamtarchiv_waehlen"] = S(), ["gesamtarchiv_pruefen"] = S(T("pfad"), T("kennwort"), O("requestId", JsonValueKind.String)),
        ["gesamtarchiv_importieren"] = S(T("pfad"), T("kennwort"), T("modus"), O("sicherungsordner", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)), ["gesamtarchiv_exportieren"] = S(T("kennwort"), O("pfad", JsonValueKind.String), O("requestId", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False)),
        ["ordner_waehlen"] = S(O("pfad", JsonValueKind.String)), ["drucken"] = S(O("html", JsonValueKind.String), O("requestId", JsonValueKind.String)),
        ["notiz_anhang_datei"] = S(N("id"), T("daten"), T("name"), O("aktion", JsonValueKind.String), O("pfad", JsonValueKind.String), O("requestId", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False)),
        ["zeichenblatt_svg_speichern"] = S(T("svg"), T("name")),
        ["zeichenblatt_exportieren"] = S(T("svg"), T("png"), T("name"), O("json", JsonValueKind.String)),
        ["zeichenblatt_svg_pruefen"] = S(T("requestId"), T("svg")),
        ["zeichenblatt_pdf_oeffnen"] = S(T("requestId"), T("daten"), N("seite")),
        ["update_oeffnen"] = S(T("url")), ["handbuch_herunterladen"] = S(T("url"), T("sha256"), O("version", JsonValueKind.String), O("platform", JsonValueKind.String)),
        ["handbuch_oeffnen"] = S(), ["protokoll_zeigen"] = S(), ["medikament_suchen"] = S(T("name")),
        ["mail"] = S(T("email"), T("name")), ["karte"] = S(J("kontakt"), T("land"), O("dienst", JsonValueKind.String), O("route", JsonValueKind.True, JsonValueKind.False), O("absender", JsonValueKind.String)),
        ["sozial"] = S(T("dienst"), T("wert"), O("aktionArt", JsonValueKind.String), O("aktionZiel", JsonValueKind.String), O("land", JsonValueKind.String)),
        ["update_pruefen"] = S(O("requestId", JsonValueKind.String)), ["update_herunterladen"] = S(), ["update_installieren"] = S(),
        ["wetter"] = S(T("ort"), B("ohneOrtAbrufen"), N("kennung")),
        ["zeitzone_erkennen"] = S(T("requestId"), J("expectedRegional"), O("expectedBookSource", JsonValueKind.String)),
        ["feiertage"] = S(T("land"), T("region"), A("regionen"), B("regionErforderlich"), A("jahre"), B("ferien"), O("requestId", JsonValueKind.String)), ["regional_einstellungen"] = S(J("regional"), O("requestId", JsonValueKind.String), O("expectedRegional", JsonValueKind.Object), O("expectedBookSource", JsonValueKind.String)), ["regional_einstellungen_status"] = S(O("requestId", JsonValueKind.String)), ["import"] = S(O("art", JsonValueKind.String), O("daten", JsonValueKind.String), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)),
        ["import_lokal"] = S(O("guiImportId", JsonValueKind.String), O("bereich", JsonValueKind.String), O("quelle", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)), ["export"] = S(T("art"), A("daten"), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False)), ["brief"] = S(J("kontakt"), O("absender", JsonValueKind.String), O("layout", JsonValueKind.String), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False), O("open_with_registered_app", JsonValueKind.True, JsonValueKind.False)),
        ["adressen_ods"] = S(T("titel"), A("spalten"), A("zeilen"), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False), O("open_with_registered_app", JsonValueKind.True, JsonValueKind.False)),
        ["planer_ods"] = S(T("layout"), N("jahr"), O("monat", JsonValueKind.Number), T("titel"), A("spalten"), A("zeilen"), A("stile"), A("inhalte"), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False), O("open_with_registered_app", JsonValueKind.True, JsonValueKind.False)),
        ["gesundheit_ods"] = S(A("tabellen"), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False), O("open_with_registered_app", JsonValueKind.True, JsonValueKind.False)),
        ["zeit_ods"] = S(J("sheet"), O("requestId", JsonValueKind.String), O("pfad", JsonValueKind.String), O("overwrite", JsonValueKind.True, JsonValueKind.False), O("open_with_registered_app", JsonValueKind.True, JsonValueKind.False)),
        ["eds_status"] = S(O("requestId", JsonValueKind.String)),
        ["kontakt_originalquellen_freigabe"] = S(T("requestId")), ["kontakt_originalquellen_widerrufen"] = S(O("dauerhaft", JsonValueKind.True, JsonValueKind.False)),
        ["kontakt_originalquellen_update"] = S(T("requestId"), T("standSha256")),
        ["sync"] = S(T("transactionId"), J("wahl"), J("daten"), O("mcp", JsonValueKind.True, JsonValueKind.False)), ["sync_commit"] = S(T("transactionId"), O("requestId", JsonValueKind.String)), ["graph_client_id_speichern"] = S(T("clientId")), ["graph_anmelden"] = S(), ["graph_abmelden"] = S(),
        ["thunderbird_einrichten"] = S(),
        ["internet_konto_anmelden"] = S(T("anbieter"), O("email", JsonValueKind.String)),
        ["internet_konten_status"] = S(O("manual", JsonValueKind.True), O("initial", JsonValueKind.True, JsonValueKind.False), O("requestId", JsonValueKind.String)),
        ["internet_konten_mcp"] = S(T("requestId"), T("action"), O("provider", JsonValueKind.String), O("account", JsonValueKind.String), O("email", JsonValueKind.String), O("name", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)),
        ["internet_konto_verwalten"] = S(T("anbieter"), T("konto"), T("aktion"), O("name", JsonValueKind.String)),
        ["lo_benutzer"] = S(), ["tray_einstellungen"] = S(J("einstellungen"), O("requestId", JsonValueKind.String), O("expectedState", JsonValueKind.Object)), ["tray_status"] = S(O("requestId", JsonValueKind.String)), ["tray_zaehler"] = S(N("anzahl")),
        ["tray_darstellung_test"] = S(T("connection"), T("mode"), B("sync")), ["tray_darstellung_test_ende"] = S(),
        ["background_settings_get"] = S(O("requestId", JsonValueKind.String)), ["background_settings_set"] = S(J("settings"), O("requestId", JsonValueKind.String), O("expectedSettings", JsonValueKind.Object)),
        ["rechtschreibung"] = S(B("an"), O("sprache", JsonValueKind.String)), ["vorschlaege"] = S(T("wort"), T("kennung"), O("sprache", JsonValueKind.String), O("requestId", JsonValueKind.String)), ["wort_merken"] = S(T("wort"), O("sprache", JsonValueKind.String), O("requestId", JsonValueKind.String)),
        ["baum_stand"] = S(), ["baum_ein"] = S(B("an"), T("name")), ["baum_suchen"] = S(), ["baum_paaren"] = S(T("adresse"), O("port", JsonValueKind.Number, JsonValueKind.String), O("fingerabdruck", JsonValueKind.String), O("anfrage", JsonValueKind.True, JsonValueKind.False)),
        ["baum_mcp"] = S(T("requestId"), J("request")),
        ["telefon_mcp"] = S(T("requestId"), J("request")),
        ["kde_mcp"] = S(T("requestId"), J("request")),
        ["notiz_versand"] = S(T("requestId"), J("request")),
        ["baum_bestaetigen"] = S(T("kennung"), B("ja"), O("fingerabdruck", JsonValueKind.String)), ["baum_entfernen"] = S(T("kennung")),
        ["baum_partner_einstellungen"] = S(T("kennung"), B("vertraut"), B("kontakte"), B("kontaktLoeschen"), T("fernAdresse"), O("fernPort", JsonValueKind.Number, JsonValueKind.String)),
        ["baum_weitergabe_erlauben"] = S(T("kennung"), T("fingerabdruck"), B("erlaubt")),
        ["baum_weitergeben"] = S(T("kennung"), T("ziel"), T("fingerabdruck"), T("zielFingerabdruck")),
        ["baum_weitergabe_annehmen"] = S(T("id"), B("ja")),
        ["baum_delegieren"] = S(T("kennung"), J("aufgabe")), ["baum_teilen"] = S(T("kennung"), T("art"), J("inhalt")), ["baum_rueckmeldung"] = S(T("kennung"), J("stand")),
        ["baum_eingang_geleert"] = S(A("ids")), ["baum_paarungsdatei_erzeugen"] = S(T("adresse"), O("port", JsonValueKind.Number, JsonValueKind.String)),
        ["baum_paarungsdatei_importieren"] = S(), ["baum_internet_adresse"] = S(),
        ["baum_briefkasten_status"] = S(O("requestId", JsonValueKind.String)), ["baum_briefkasten_pruefen"] = S(),
        ["baum_dav_pruefen"] = S(T("requestId"), T("expectedRevision")),
        ["dav_originale_ordner_pruefen"] = S(T("requestId"), T("expectedRevision"), A("remote")),
        ["baum_mailbox_schreibpruefen"] = S(T("requestId"), T("expectedRevision")),
        ["graph_konto_stand"] = S(T("requestId")),
        ["graph_konto_aendern"] = S(T("requestId"), T("action"), T("expectedRevision"), O("clientId", JsonValueKind.String)),
        ["graph_mcp_start"] = S(T("requestId"), T("flowId"), T("expectedClientId"), B("openBrowser")),
        ["graph_mcp_status"] = S(T("requestId"), T("flowId")),
        ["graph_mcp_cancel"] = S(T("requestId"), T("flowId")),
        ["baum_briefkasten_speichern"] = S(B("davAktiv"), B("briefkastenAktiv"), T("url"), T("benutzer"), T("anwendungskennwort"), B("kennwortLoeschen"), O("kontoArt", JsonValueKind.String), O("requestId", JsonValueKind.String), O("expectedRevision", JsonValueKind.String)),
        ["erinnerung_zeigen"] = S(T("kopf"), T("rumpf"), T("art"), T("stil"), O("autoAusblenden", JsonValueKind.True, JsonValueKind.False)), ["erinnerung_einrichten"] = S(B("an"), B("wecken"), O("vorlauf", JsonValueKind.String, JsonValueKind.Number), O("termine", JsonValueKind.Array), O("requestId", JsonValueKind.String)),
        ["telefon_stand"] = S(), ["telefon_verbindung_stand"] = S(),
        ["telefon_webcam_stand"] = S(T("requestId")),
        ["telefon_webcam_start"] = S(T("requestId"), T("peer")),
        ["telefon_webcam_stop"] = S(T("requestId"), T("run")),
        ["telefon_medien"] = S(T("requestId"), T("device_id"), T("action"), O("media_type", JsonValueKind.String),
            O("version", JsonValueKind.String, JsonValueKind.Null), O("operation_id", JsonValueKind.String), O("automatic", JsonValueKind.True, JsonValueKind.False), O("catalog_id", JsonValueKind.String), O("album_id", JsonValueKind.String),
            O("after", JsonValueKind.Number), O("photos", JsonValueKind.True, JsonValueKind.False), O("videos", JsonValueKind.True, JsonValueKind.False), O("skip_deletions", JsonValueKind.True, JsonValueKind.False),
            O("field", JsonValueKind.String), O("value", JsonValueKind.String, JsonValueKind.True, JsonValueKind.False),
            O("granted", JsonValueKind.True, JsonValueKind.False), O("backup_id", JsonValueKind.String), O("location_id", JsonValueKind.String)),
        ["telefon_kontaktfotos"] = S(T("requestId"), T("device_id"), O("uids", JsonValueKind.Array), O("includePhoto", JsonValueKind.True, JsonValueKind.False)),
        ["telefon_kontakte"] = S(T("requestId"), T("device_id"), O("uids", JsonValueKind.Array)),
        ["telefon_kontaktgruppen"] = S(T("requestId"), T("device_id"), T("fingerprint"), T("action"), T("uid"), O("token", JsonValueKind.String), O("groups", JsonValueKind.Array)),
        ["telefon_kontaktwerte"] = S(T("requestId"), T("device_id"), T("fingerprint"), T("action"), T("uid"), O("token", JsonValueKind.String), O("field_names", JsonValueKind.Array), O("fields", JsonValueKind.Object)),
        ["telefon_kontaktgruppentitel"] = S(T("requestId"), T("device_id"), T("fingerprint"), T("action"), T("uid"), T("old_title"), T("new_title"), O("token", JsonValueKind.String), O("group_id", JsonValueKind.String), O("account", JsonValueKind.Object)),
        ["kde_zeichnen"] = S(T("token"), T("device_id"), B("enabled")),
        ["kde_medien_geraete"] = S(T("requestId")),
        ["kde_player_stand"] = S(T("requestId")),
        ["kde_player_waehlen"] = S(T("requestId"), T("slot"), T("application")),
        ["kde_player_datei"] = S(T("requestId"), T("slot")),
        ["kde_player_titel"] = S(T("requestId"), T("slot"), O("track", JsonValueKind.String), O("token", JsonValueKind.String)),
        ["kde_input_stand"] = S(T("requestId")),
        ["kde_input_einstellungen"] = S(T("requestId"), B("enabled"), T("device_id")),
        ["kde_input_senden"] = S(T("requestId"), T("device_id"), T("token"), J("body")),
        ["kde_receive_settings"] = S(B("files"), T("deviceId"), T("directory"), B("chooseEach"),
            B("clipboard"), B("automaticClipboard")),
        ["kde_receive_directory"] = S(T("requestId"), T("directory")),
        ["kde_receive_angebot"] = S(T("id")),
        ["kde_receive_decide"] = S(T("id"), B("accept")),
        // Only affirmative file decisions open the chooser. Rejections use kde_receive_decide.
        ["kde_receive_ziel_waehlen"] = S(T("id"), new Field("accept", true, [JsonValueKind.True])),
        ["kde_medien_stand"] = S(T("requestId"), T("device_id")),
        ["kde_medien_aktion"] = S(T("requestId"), T("device_id"), T("token"), T("player"), T("action"), O("value", JsonValueKind.Number)),
        ["telefon_ein"] = S(B("an")), ["telefon_verbindung_ein"] = S(B("an")),
        ["telefon_pairing_oeffnen"] = S(), ["telefon_verbinden"] = S(), ["telefon_pairing_abbrechen"] = S(),
        ["telefon_pairing_bestaetigen"] = S(B("ja"), O("attemptId", JsonValueKind.String), O("kennung", JsonValueKind.String)),
        ["telefon_paarung_bestaetigen"] = S(T("kennung"), B("ja")),
        ["telefon_entfernen"] = S(T("kennung")), ["telefon_status_anfordern"] = S(T("kennung"), T("requestId")), ["telefon_oeffnen"] = S(T("kennung")),
        ["telefon_entwickler_diagnose"] = S(T("kennung"), T("requestId")),
        ["kde_dateisystem_stand"] = S(T("requestId")),
        ["kde_dateisystem_oeffnen"] = S(T("requestId"), T("device_id"), T("token")),
        ["telefon_freigabe"] = S(T("kennung"), T("name"), B("an")),
        ["telefon_freigaben"] = S(B("smsEmpfangen"), B("benachrichtigungen")),
        ["telefon_waehlen"] = S(T("nummer"), T("clientRef"), O("land", JsonValueKind.String), O("kennung", JsonValueKind.String)),
        ["telefon_annehmen"] = S(T("kennung"), T("callRef"), T("commandRef")),
        ["telefon_auflegen"] = S(T("kennung"), T("callRef"), T("commandRef"), N("revision")),
        ["telefon_bluetooth_schalten"] = S(O("kennung", JsonValueKind.String), O("an", JsonValueKind.True, JsonValueKind.False), O("adresse", JsonValueKind.String)),
        ["telefon_sms_benachrichtigen"] = S(T("name"), T("text"), T("nummer"), T("kennung"), T("foto"), T("stil"), N("dauer")),
        ["telefon_meldung_anzeigen"] = S(T("app"), T("titel"), T("text")),
        ["telefon_anruf_anzeigen"] = S(T("kennung"), T("callRef"), N("revision"), T("state"), T("name"), T("nummer"),
            T("foto"), T("stil"), N("dauer"), B("annehmen"), B("leiser")),
        ["telefon_anruf_lautstaerke_wiederherstellen"] = S(T("callRef")),
        ["personal_sync_einstellungen"] = S(T("kennung"), B("eigen"), B("autoWlan")),
        ["personal_sync_notizrichtung"] = S(T("kennung"), T("modus")),
        ["personal_sync_gemeinsam_initialisieren"] = S(T("kennung"), T("fingerabdruck"), J("initial")),
        ["personal_sync_gemeinsam_start"] = S(T("kennung"), T("fingerabdruck"), J("initial")),
        ["personal_sync_gemeinsam_aendern"] = S(T("kennung"), T("fingerabdruck"), J("initial"), T("feld"),
            new Field("wert", true, [JsonValueKind.String, JsonValueKind.True, JsonValueKind.False]), O("requestId", JsonValueKind.String)),
        ["personal_sync_betrieb"] = S(T("kennung"), B("autoWlan"), B("loeschungenAuslassen")),
        ["personal_sync_desktop_features"] = S(B("customTab"), B("baumAktiv")),
        ["personal_sync_senden"] = S(T("kennung"), T("art"), J("inhalt")),
        ["eigenes_profil_office"] = S(T("requestId"), T("operation"), J("felder"), T("stamp")),
        ["eigenes_profil_telefon"] = S(T("requestId"), T("kennung")),
        ["personal_sync_lauf_senden"] = S(T("kennung"), J("request"), A("batches"), A("sources"), O("report", JsonValueKind.Object), O("commit", JsonValueKind.Object)),
        ["personal_sync_attachment_index"] = S(T("kennung"), T("runId"), B("reply"), T("recordsHash"), A("sources")),
        ["telefon_personal_sync_commit"] = S(T("kennung"), T("messageId"), T("token"), B("erfolgreich"), O("outcome", JsonValueKind.String)),
        ["telefon_personal_connection_prepare"] = S(T("kennung"), T("fingerprint"), T("requestId")),
        ["telefon_personal_connection_start"] = S(T("kennung"), T("token"), T("sha256"), J("request"), A("batches")),
        ["telefon_personal_connection_reply"] = S(T("kennung"), T("messageId"), T("token"), A("batches"), N("conflicts"), N("oversized")),
        ["kde_sms_senden"] = S(T("nummer"), T("text"), T("land"), T("clientRef"), T("device_id"), T("device_fingerprint")),
        ["kde_pairing_start"] = S(O("kennung", JsonValueKind.String), O("erneuern", JsonValueKind.True, JsonValueKind.False)),
        ["kde_pairing_complete"] = S(O("kennung", JsonValueKind.String), O("erneuern", JsonValueKind.True, JsonValueKind.False)),
        ["kde_paaren"] = S(O("kennung", JsonValueKind.String), O("erneuern", JsonValueKind.True, JsonValueKind.False)),
        ["kde_pairing_confirm"] = S(B("ja")), ["kde_paarung_bestaetigen"] = S(T("kennung"), B("ja")),
        ["kde_reconnect"] = S(), ["kde_entfernen"] = S(T("kennung"))
    };

    internal static JsonDocument Parse(string raw)
    {
        ValidateSize(raw.Length, 0);
        int bytes;
        try { bytes = StrictUtf8.GetByteCount(raw); }
        catch (EncoderFallbackException error) { throw new InvalidDataException("Bridge-Nachricht enthält ungültigen Text.", error); }
        ValidateSize(raw.Length, bytes);
        JsonDocument document;
        try { document = JsonDocument.Parse(raw, new JsonDocumentOptions { AllowTrailingCommas = false, CommentHandling = JsonCommentHandling.Disallow, MaxDepth = 64 }); }
        catch (JsonException error) { throw new InvalidDataException("Bridge-Nachricht ist kein gültiges JSON.", error); }
        try
        {
            RejectDuplicates(document.RootElement);
            if (document.RootElement.ValueKind != JsonValueKind.Object || !document.RootElement.TryGetProperty("cmd", out var commandNode) || commandNode.ValueKind != JsonValueKind.String) throw new InvalidDataException("Bridge-Envelope ungültig.");
            var command = commandNode.GetString() ?? "";
            if (!Schemas.TryGetValue(command, out var schema)) throw new InvalidDataException("Unbekannter Bridge-Befehl.");
            ValidateSchema(document.RootElement, schema);
            if (command == "internet_konten_status" && document.RootElement.TryGetProperty("manual", out _) &&
                !document.RootElement.TryGetProperty("requestId", out _)) throw new InvalidDataException();
            if (command == "internet_konten_status" && document.RootElement.TryGetProperty("requestId", out var statusId) &&
                ((document.RootElement.TryGetProperty("initial", out var initialStatus) && initialStatus.ValueKind == JsonValueKind.True) ||
                 !System.Text.RegularExpressions.Regex.IsMatch(statusId.GetString()!, @"\Agui-status:[1-9][0-9]{0,15}:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z")))
                throw new InvalidDataException("Invalid follow-up status requestId.");
            if (command == "import_lokal" && document.RootElement.TryGetProperty("guiImportId", out var guiId) &&
                (!System.Text.RegularExpressions.Regex.IsMatch(guiId.GetString()!, @"\Agui-import:[1-9][0-9]{0,15}:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\z") ||
                 document.RootElement.TryGetProperty("requestId", out _) ||
                 document.RootElement.TryGetProperty("expectedRevision", out _) ||
                 document.RootElement.TryGetProperty("quelle", out _) ||
                 !document.RootElement.TryGetProperty("bereich", out var area) ||
                 area.GetString() is not ("thunderbird" or "kontakte")))
                throw new InvalidDataException("Local import scope or GUI request ID");
            if (command == "update_pruefen" && document.RootElement.TryGetProperty("requestId", out var checkId) &&
                !System.Text.RegularExpressions.Regex.IsMatch(checkId.GetString()!, @"\A[a-zA-Z0-9._:-]{1,128}\z"))
                throw new InvalidDataException("Update requestId");
            return document;
        }
        catch { document.Dispose(); throw; }
    }

    // Routing hint for JSON.stringify's save envelope, not validation. The worker
    // must still call Parse before it reads or changes any profile state.
    internal static bool IsCompactSaveEnvelope(string raw) =>
        raw.StartsWith("{\"cmd\":\"speichern\",", StringComparison.Ordinal);

    internal static void ValidateSize(int characters, int utf8Bytes)
    {
        if (characters < 0 || utf8Bytes < 0 || characters > MaximumCharacters || utf8Bytes > MaximumUtf8Bytes) throw new InvalidDataException("Bridge-Nachricht ist zu groß.");
    }

    private static void ValidateSchema(JsonElement value, Schema schema)
    {
        var allowed = schema.Fields.ToDictionary(item => item.Name, StringComparer.Ordinal); allowed["cmd"] = new Field("cmd", true, [JsonValueKind.String]);
        foreach (var property in value.EnumerateObject())
        {
            if (!allowed.TryGetValue(property.Name, out var field) || !field.Kinds.Contains(property.Value.ValueKind)) throw new InvalidDataException("Bridge-Feld ungültig.");
        }
        foreach (var field in allowed.Values) if (field.Required && !value.TryGetProperty(field.Name, out _)) throw new InvalidDataException("Bridge-Feld fehlt.");
    }

    private static void RejectDuplicates(JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            var names = new HashSet<string>(StringComparer.Ordinal);
            foreach (var property in value.EnumerateObject()) { if (!names.Add(property.Name)) throw new InvalidDataException("Doppeltes Bridge-Feld."); RejectDuplicates(property.Value); }
        }
        else if (value.ValueKind == JsonValueKind.Array) foreach (var item in value.EnumerateArray()) RejectDuplicates(item);
    }

    private static Schema S(params Field[] fields) => new(fields);
    private static Field T(string name) => new(name, true, [JsonValueKind.String]);
    private static Field B(string name) => new(name, true, [JsonValueKind.True, JsonValueKind.False]);
    private static Field N(string name) => new(name, true, [JsonValueKind.Number]);
    private static Field J(string name) => new(name, true, [JsonValueKind.Object]);
    private static Field A(string name) => new(name, true, [JsonValueKind.Array]);
    private static Field O(string name, params JsonValueKind[] kinds) => new(name, false, kinds);
    private sealed record Schema(Field[] Fields);
    private sealed record Field(string Name, bool Required, JsonValueKind[] Kinds);
}
