using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed record RemoteContact(string Id, string ETag, long Modified, JsonObject Data, bool Owned);

internal sealed record ContactSyncCounts(int Imported, int Exported, int Updated, int Deleted, int Errors, int Conflicts = 0)
{
    internal string Report(string name) =>
        $"{name}: {Imported} importiert, {Exported} exportiert, {Updated} aktualisiert, {Deleted} gelöscht" +
         (Errors > 0 ? $", {Errors} Fehler." : ".") +
         (Conflicts > 0 ? $" {NativeLocalization.Gettext("Conflict")}: {Conflicts}." : "");
}

internal sealed record ContactSyncResult(JsonArray Contacts, JsonArray Tombstones, ContactSyncCounts Counts);

internal interface IContactRemote
{
    bool SupportsYearlessBirthdays => true;
    // Optional spelling repair is not a reason to assume unknown write grants.
    bool? CanWrite => null;
    Task<IReadOnlyList<RemoteContact>> ReadAsync(CancellationToken cancellationToken);
    Task<RemoteContact> CreateAsync(string uid, JsonObject contact, CancellationToken cancellationToken);
    Task<RemoteContact> UpdateAsync(RemoteContact remote, string uid, JsonObject contact, CancellationToken cancellationToken);
    Task DeleteAsync(RemoteContact remote, string uid, CancellationToken cancellationToken);
}

internal static class ContactFields
{
    internal static bool NormalizeBirthday(JsonObject contact)
    {
        // Some contact providers use the leap year 1604 when only month/day
        // are known. This is a birthday rule, not a general date conversion.
        var value = Text(contact, "geburtstag");
        if (!ExchangeCodec.TryParseCanonicalDate(value, out var date, out _, out _) || date is null ||
            (date.Value.Year != 1604 && contact["geburtstagJahrUnbekannt"]?.GetValue<bool>() != true)) return false;
        contact["geburtstag"] = "--" + value[5..];
        contact["geburtstagJahrUnbekannt"] = true;
        return true;
    }

    internal static readonly string[] Names =
    {
        "nachname", "vorname", "anzeigename", "firma", "strasse", "plz", "ort", "land", "telefon", "mobil",
        "telefone", "email", "emails", "emailEintraege", "anschriften", "geburtstag",
        "geburtstagJahrUnbekannt", "jubilaeum", "jubilaeumJahrUnbekannt", "notiz", "foto", "kontaktpersonName", "kontaktpersonTelefon",
        "kontaktpersonStatus", "kontaktpersonen", "sozialeMedien", "vcardRoundtrip"
    };

    internal static string WebsiteLine(string value) => "URL:" + value.Replace("\\", "\\\\", StringComparison.Ordinal)
        .Replace("\r", "", StringComparison.Ordinal).Replace("\n", "\\n", StringComparison.Ordinal)
        .Replace(";", "\\;", StringComparison.Ordinal).Replace(",", "\\,", StringComparison.Ordinal);

    internal static IEnumerable<string> Websites(JsonObject contact)
    {
        foreach (var line in (contact["vcardRoundtrip"] as JsonArray ?? []).OfType<JsonValue>())
        {
            var match = System.Text.RegularExpressions.Regex.Match(line.ToString(), @"^(?:[A-Za-z0-9-]+\.)?URL(?:;[^:]*)?:(.*)$", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (match.Success)
            {
                var value = System.Text.RegularExpressions.Regex.Replace(match.Groups[1].Value, @"\\([,;\\])", "$1").Trim();
                if (value.Length > 0 && !value.Any(char.IsControl)) yield return value;
            }
        }
    }

    // UI contacts can omit nested defaults which a vCard reader materializes.
    // Empty parameters are not content; nonempty provider extensions still are.
    internal static string ContentHash(JsonObject contact) => SyncBaseline.Hash(ContentProjection(contact), Names);

    internal static string ConflictContentHash(JsonObject contact)
        => SyncBaseline.Hash(ConflictProjection(contact), Names.Append("gruppen").ToArray());

    internal static JsonObject ConflictProjection(JsonObject contact)
    {
        var groups = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var line in (contact["vcardRoundtrip"] as JsonArray ?? []).OfType<JsonValue>())
        {
            if (!line.TryGetValue<string>(out var text)) continue;
            var match = System.Text.RegularExpressions.Regex.Match(text, @"^(?:[A-Za-z0-9-]+\.)?CATEGORIES(?:;[^:]*)?:(.*)$", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (!match.Success) continue;
            var part = new System.Text.StringBuilder(); var escaped = false;
            foreach (var character in match.Groups[1].Value + ",") {
                if (escaped) { part.Append(character is 'n' or 'N' ? ' ' : character); escaped = false; }
                else if (character == '\\') escaped = true;
                else if (character == ',') {
                    var value = ContactGroupExclusions.GroupKey(System.Text.RegularExpressions.Regex.Replace(part.ToString(), @"[\x00-\x1f\x7f]", " "));
                    if (value.Length > 0 && value != "my contacts") groups.Add(value);
                    part.Clear();
                }
                else part.Append(character);
            }
        }
        var copy = contact.DeepClone().AsObject();
        copy["foto"] = "";
        if (copy["vcardRoundtrip"] is JsonArray lines)
            copy["vcardRoundtrip"] = new JsonArray(lines.Where(line => line is JsonValue value && value.TryGetValue<string>(out var text) &&
                !System.Text.RegularExpressions.Regex.IsMatch(text, @"^(?:[A-Za-z0-9-]+\.)?(?:PHOTO|REV|PRODID|VERSION|UID|N|FN|TEL|EMAIL|ADR|BDAY|ORG|NOTE|X-ABLABEL|X-EVOLUTION-WEBDAV-ETAG|CATEGORIES)[;:]", System.Text.RegularExpressions.RegexOptions.IgnoreCase))
                .Select(line => line!.DeepClone()).ToArray());
        var projection = ContentProjection(copy);
        projection["gruppen"] = new JsonArray(groups.Select(value => JsonValue.Create(value)).ToArray());
        return projection;
    }

    internal static bool NonConflicting(JsonNode? left, JsonNode? right)
    {
        static bool Empty(JsonNode? value) => value is null || value.ToJsonString() is "\"\"" or "[]" or "{}" or "false" or "0";
        if (Empty(left) || Empty(right)) return true;
        if (left is JsonObject a && right is JsonObject b) return a.All(pair => NonConflicting(pair.Value, b[pair.Key]));
        if (left is JsonArray x && right is JsonArray y)
            return x.All(value => y.Any(other => JsonNode.DeepEquals(value, other))) || y.All(value => x.Any(other => JsonNode.DeepEquals(value, other)));
        return JsonNode.DeepEquals(left, right);
    }

    // Separate classification from the exact persisted content/baseline hashes.
    // Only field labels/types/roles are optional here; actual contact values,
    // group membership, photos and unknown provider properties remain content.
    private static JsonObject LabelComparison(JsonObject contact, bool valuesOnly, string homeCountry, bool sourceTransliteration)
    {
        var projection = ComparisonProjection(contact, homeCountry);
        if (sourceTransliteration)
        {
            static void Fold(JsonObject obj, string field)
            {
                if (obj[field] is JsonValue value && value.TryGetValue<string>(out var text))
                    obj[field] = text.Replace("ß", "ss", StringComparison.Ordinal).Replace("ẞ", "SS", StringComparison.Ordinal);
            }
            foreach (var field in new[] { "vorname", "nachname", "anzeigename", "firma", "strasse", "ort", "land" }) Fold(projection, field);
            foreach (var row in (projection["anschriften"] as JsonArray ?? []).OfType<JsonObject>())
                foreach (var field in new[] { "strasse", "ort", "region", "land" }) Fold(row, field);
        }
        projection["foto"] = Text(contact, "foto");
        foreach (var field in new[] { "telefone", "emailEintraege", "anschriften" })
        {
            if (projection[field] is not JsonArray rows) continue;
            var comparable = rows.Select(row =>
            {
                var copy = row?.DeepClone();
                if (valuesOnly && copy is JsonObject value)
                    foreach (var label in new[] { "label", "typen", "rolle" }) value.Remove(label);
                if (!valuesOnly && copy is JsonObject labelled)
                {
                    var types = (labelled["typen"] as JsonArray ?? []).Select(type => type?.GetValue<string>() ?? "").ToArray();
                    var home = Text(labelled, "rolle") == "private" || new[] { "Home", "Home phone", "Private", "Privat", "Zuhause" }
                        .Any(alias => NativeLocalization.IsTranslation(alias, Text(labelled, "label")));
                    if (types.Length == 0)
                    {
                        var inferred = home ? "HOME" : new[] { "Mobile", "Mobil", "Handy" }.Any(alias => NativeLocalization.IsTranslation(alias, Text(labelled, "label"))) ? "CELL" :
                            new[] { "Work", "Work phone", "Arbeit" }.Any(alias => NativeLocalization.IsTranslation(alias, Text(labelled, "label"))) ? "WORK" : "";
                        if (inferred.Length > 0) { labelled["typen"] = new JsonArray(inferred); labelled.Remove("label"); types = [inferred]; }
                    }
                    if (home && types.SequenceEqual(new[] { "HOME" })) { labelled.Remove("rolle"); labelled.Remove("label"); }
                }
                return copy;
            }).ToArray();
            projection[field] = new JsonArray(comparable.GroupBy(row => row is null ? "null" :
                Convert.ToHexString(MagnolienbaumCrypto.Canonical(row)), StringComparer.Ordinal)
                .OrderBy(group => group.Key, StringComparer.Ordinal).Select(group => group.First()).ToArray());
        }
        return projection;
    }

    internal static bool SameLabelValues(JsonObject left, JsonObject right, string homeCountry = "", bool sourceTransliteration = false) =>
        JsonNode.DeepEquals(LabelComparison(left, true, homeCountry, sourceTransliteration), LabelComparison(right, true, homeCountry, sourceTransliteration));

    internal static bool SameLabelMetadata(JsonObject left, JsonObject right, string homeCountry = "", bool sourceTransliteration = false) =>
        JsonNode.DeepEquals(LabelComparison(left, false, homeCountry, sourceTransliteration), LabelComparison(right, false, homeCountry, sourceTransliteration));

    // Comparison only: never use country-dependent keys as persisted baselines.
    internal static JsonObject ComparisonProjection(JsonObject contact, string homeCountry)
        => ConflictProjection(ContactComparisonValues(contact, homeCountry));

    private static JsonObject ContactComparisonValues(JsonObject contact, string homeCountry)
    {
        var copy = contact.DeepClone().AsObject();
        foreach (var row in (copy["telefone"] as JsonArray ?? []).OfType<JsonObject>())
            row["wert"] = IdentityNumberKey(Text(row, "wert"), homeCountry);
        foreach (var field in new[] { "telefon", "mobil" })
            if (copy.ContainsKey(field)) copy[field] = IdentityNumberKey(Text(copy, field), homeCountry);
        NormalizeEmailAddresses(copy);
        return copy;
    }

    internal static bool NormalizeEmailAddresses(JsonObject contact, bool apply = true)
    {
        var changed = false;
        void Address(JsonObject obj, string field)
        {
            if (obj[field] is not JsonValue item || !item.TryGetValue<string>(out var value)) return;
            var lower = ExchangeCodec.EmailAddressSpelling(value).Trim().ToLowerInvariant();
            if (!lower.Contains('@')) return;
            if (lower == value) return;
            changed = true;
            if (apply) obj[field] = lower;
        }
        Address(contact, "email");
        if (contact["emails"] is JsonArray emails)
            for (var i = 0; i < emails.Count; i++)
                if (emails[i] is JsonValue item && item.TryGetValue<string>(out var value))
                {
                    var lower = ExchangeCodec.EmailAddressSpelling(value).Trim().ToLowerInvariant();
                    if (!lower.Contains('@') || lower == value) continue;
                    changed = true; if (apply) emails[i] = lower;
                }
        foreach (var row in (contact["emailEintraege"] as JsonArray ?? []).OfType<JsonObject>()) Address(row, "wert");
        return changed;
    }

    internal static string ComparisonKey(JsonObject contact, string homeCountry) =>
        SyncBaseline.Hash(ContentProjection(ContactComparisonValues(contact, homeCountry)), Names);

    internal static JsonObject MergeAdditions(JsonObject existing, JsonObject incoming)
    {
        JsonNode? Merge(JsonNode? a, JsonNode? b)
        {
            if (a is null || a.ToJsonString() is "\"\"" or "[]" or "{}") return b?.DeepClone();
            if (b is null || b.ToJsonString() is "\"\"" or "[]" or "{}") return a.DeepClone();
            if (a is JsonObject left && b is JsonObject right)
            {
                var result = left.DeepClone().AsObject();
                foreach (var pair in right) result[pair.Key] = Merge(left[pair.Key], pair.Value);
                return result;
            }
            if (a is JsonArray x && b is JsonArray y)
                return new JsonArray(x.Concat(y.Where(value => !x.Any(old => JsonNode.DeepEquals(old, value)))).Select(value => value?.DeepClone()).ToArray());
            return a.DeepClone();
        }
        return Merge(existing, incoming)!.AsObject();
    }

    internal static JsonObject ContentProjection(JsonObject contact)
    {
        static JsonNode? Normalize(JsonNode? value)
        {
            if (value is JsonObject obj)
            {
                var result = new JsonObject();
                foreach (var property in obj)
                {
                    var normalized = Normalize(property.Value);
                    if (normalized is null || normalized.ToJsonString() is "\"\"" or "[]" or "{}" or "false" or "0") continue;
                    result[property.Key] = normalized;
                }
                return result;
            }
            if (value is JsonArray array) return new JsonArray(array.Select(Normalize).ToArray());
            return value?.DeepClone();
        }
        var copy = new JsonObject();
        foreach (var name in Names) if (contact.ContainsKey(name)) copy[name] = Normalize(contact[name]);
        foreach (var person in (copy["kontaktpersonen"] as JsonArray ?? []).OfType<JsonObject>()) person.Remove("kontaktId");
        NormalizeBirthday(copy);
        foreach (var (date, unknown) in new[] { ("geburtstag", "geburtstagJahrUnbekannt"), ("jubilaeum", "jubilaeumJahrUnbekannt") })
            if (ExchangeCodec.TryParseCanonicalDate(Text(copy, date), out _, out _, out _)) copy.Remove(unknown);
        var display = Text(copy, "anzeigename");
        var derived = string.Join(' ', new[] { Text(copy, "vorname"), Text(copy, "nachname") }.Where(value => value.Length > 0));
        if (display == derived || display.Length > 0 && derived.Length == 0 && display == Text(copy, "firma")) copy.Remove("anzeigename");
        foreach (var category in new[] { "telefone", "emailEintraege", "anschriften" })
            foreach (var phone in (copy[category] as JsonArray ?? []).OfType<JsonObject>())
            {
                var types = (phone["typen"] as JsonArray ?? []).Select(node => node?.GetValue<string>()?.ToUpperInvariant() ?? "")
                    .Select(value => value == "MOBILE" ? "CELL" : value)
                    .Where(value => value.Length > 0 && value != "PREF").Distinct().Order(StringComparer.Ordinal).ToArray();
                if (types.All(value => value is "VOICE" or "CELL" or "HOME" or "WORK")) types = types.Where(value => value != "VOICE").ToArray();
                if (category == "emailEintraege") types = types.Where(value => value != "INTERNET").ToArray();
                var messages = types.Contains("FAX") ? new[] { "Fax" } : types.Contains("PAGER") ? ["Pager"] :
                    types.Contains("CELL") ? ["Mobile", "Mobil", "Handy"] :
                    types.Contains("WORK") ? ["Work phone", "Work", "Arbeit"] :
                    types.Contains("HOME") ? ["Home phone", "Home", "Private", "Privat", "Zuhause"] :
                    category == "telefone" ? ["Phone", "Landline", "Telefon", "Festnetz"] :
                    category == "emailEintraege" ? ["Email", "E-Mail", "E-mail"] : ["Address", "Adresse"];
                if (messages.Any(message => NativeLocalization.IsTranslation(message, Text(phone, "label")))) phone.Remove("label");
                if (types.Length == 0) phone.Remove("typen");
                else phone["typen"] = new JsonArray(types.Select(value => JsonValue.Create(value)).ToArray());
                if (category == "telefone") phone["wert"] = NumberKey(Text(phone, "wert"));
                if (category == "emailEintraege") phone["wert"] = Text(phone, "wert").ToLowerInvariant();
            }
        if (copy["telefone"] is JsonArray structuredPhones)
            foreach (var field in new[] { "telefon", "mobil" })
                if (structuredPhones.OfType<JsonObject>().Any(phone => Text(phone, "wert") == NumberKey(Text(copy, field)))) copy.Remove(field);
        if (copy["emailEintraege"] is JsonArray structuredEmails)
        {
            var addresses = structuredEmails.OfType<JsonObject>().Select(email => Text(email, "wert")).ToHashSet(StringComparer.OrdinalIgnoreCase);
            if (addresses.Contains(Text(copy, "email"))) copy.Remove("email");
            if (copy["emails"] is JsonArray emails && emails.All(email => addresses.Contains(email?.GetValue<string>() ?? ""))) copy.Remove("emails");
        }
        if (copy["anschriften"] is JsonArray structuredAddresses && structuredAddresses.OfType<JsonObject>().Any(address =>
                new[] { "strasse", "plz", "ort", "land" }.All(field => Text(copy, field).Length == 0 || Text(copy, field) == Text(address, field))))
            foreach (var field in new[] { "strasse", "plz", "ort", "land" }) copy.Remove(field);
        copy["vcardRoundtrip"] = ExchangeCodec.UnrepresentedContactProperties(copy);
        return Normalize(copy)!.AsObject();
    }

    private static string NumberKey(string value)
    {
        var number = System.Text.RegularExpressions.Regex.Replace(value, @"[\s()./\-]", "");
        return number.StartsWith("00", StringComparison.Ordinal) ? "+" + number[2..] : number;
    }

    internal static bool ContainsContent(JsonNode? complete, JsonNode? partial, string field = "", string homeCountry = "")
    {
        if (partial is null || partial.ToJsonString() is "\"\"" or "[]" or "{}" or "false" or "0") return true;
        if (complete is null) return false;
        if (JsonNode.DeepEquals(complete, partial)) return true;
        if (complete is JsonObject obj && partial is JsonObject other)
            return other.Where(pair => field != "kontaktpersonen" || pair.Key != "kontaktId")
                .All(pair => ContainsContent(obj[pair.Key], pair.Value, field.Length == 0 ? pair.Key : field + "." + pair.Key, homeCountry));
        if (complete is JsonArray array && partial is JsonArray subset)
            return subset.All(item => array.Any(candidate => ContainsContent(candidate, item, field, homeCountry)));
        if (field == "telefone.wert" && complete is JsonValue fullNumber && partial is JsonValue shortNumber &&
            fullNumber.TryGetValue<string>(out var a) && shortNumber.TryGetValue<string>(out var b) && homeCountry.Length > 0)
            return IdentityNumberKey(a, homeCountry) == IdentityNumberKey(b, homeCountry);
        if (field is "geburtstag" or "jubilaeum" && complete is JsonValue date && partial is JsonValue monthDay &&
            date.TryGetValue<string>(out var full) && monthDay.TryGetValue<string>(out var part) && part.StartsWith("--", StringComparison.Ordinal) &&
            full.Length == 10 && ExchangeCodec.TryParseCanonicalDate(full, out _, out _, out _)) return full[4..] == part[1..];
        return false;
    }

    private static string IdentityNumberKey(string number, string homeCountry)
    {
        var text = System.Text.RegularExpressions.Regex.Replace(number.Trim(), @"^tel:", "", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        text = System.Text.RegularExpressions.Regex.Replace(text, @"^\+{2,}(?=\d)", "+");
        var extension = System.Text.RegularExpressions.Regex.Match(text, @"(?:;ext=|\b(?:ext|extension|durchwahl)\b|[x#])\s*(\d+)\s*$", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        var suffix = extension.Success ? "x" + extension.Groups[1].Value : "";
        if (extension.Success) text = text[..extension.Index];
        if (text.Length > 128 || !System.Text.RegularExpressions.Regex.IsMatch(text, @"^\+?[0-9()./\s-]+$")) return NumberKey(number);
        if (text.StartsWith("00", StringComparison.Ordinal)) text = "+" + text[2..];
        var country = homeCountry.Trim().ToUpperInvariant();
        // Unknown country is not permission to apply the default DE setting.
        if (text.StartsWith('+') || PhoneNumbers.PhoneNumberUtil.GetInstance().GetSupportedRegions().Contains(country))
            try
            {
                var utility = PhoneNumbers.PhoneNumberUtil.GetInstance();
                var parsed = utility.Parse(text, country);
                if (text.StartsWith('+') || utility.IsPossibleNumber(parsed))
                    return utility.Format(parsed, PhoneNumbers.PhoneNumberFormat.E164) + suffix;
            }
            catch (PhoneNumbers.NumberParseException) { }
        return NumberKey(text) + suffix;
    }

    internal static HashSet<string> StrongKeys(JsonObject contact, string homeCountry = "")
    {
        var result = new HashSet<string>(StringComparer.Ordinal);
        foreach (var number in (contact["telefone"] as JsonArray ?? []).OfType<JsonObject>().Select(item => Text(item, "wert"))
            .Concat(new[] { Text(contact, "telefon"), Text(contact, "mobil") }))
        {
            var key = IdentityNumberKey(number, homeCountry);
            if (key.Any(char.IsDigit)) result.Add("phone:" + key);
        }
        foreach (var email in (contact["emailEintraege"] as JsonArray ?? []).OfType<JsonObject>().Select(item => Text(item, "wert"))
            .Concat((contact["emails"] as JsonArray ?? []).OfType<JsonValue>().Select(value => value.GetValue<string>()))
            .Append(Text(contact, "email"))) if (email.Contains('@')) result.Add("email:" + email.Trim().ToLowerInvariant());
        return result;
    }

    internal static bool Dirty(JsonObject contact, JsonObject? mapping, JsonObject? remote = null)
    {
        var hash = ContentHash(contact);
        if (mapping?["inhaltFormat"]?.GetValue<string>() == "windows-contact-2" &&
            mapping["inhaltSha256"] is JsonValue baseline && baseline.TryGetValue<string>(out var saved)) return saved != hash;
        // A legacy exact baseline still proves an unchanged local card. An
        // equivalent remote value can also establish the new semantic baseline.
        if (!SyncBaseline.Dirty(contact, mapping, Names)) return false;
        return remote is null || hash != ContentHash(remote);
    }

    internal static void RememberPhoto(JsonObject target, string photo, params string[] sources)
    {
        static string Clean(string value) => value.Length <= 3600000 &&
            System.Text.RegularExpressions.Regex.IsMatch(value, @"^data:image/(?:jpeg|png|webp|gif);base64,[A-Za-z0-9+/=\s]+$", System.Text.RegularExpressions.RegexOptions.IgnoreCase)
                ? System.Text.RegularExpressions.Regex.Replace(value, @"\s", "") : "";
        photo = Clean(photo);
        if (photo.Length == 0) return;
        var images = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);
        void Add(string value, IEnumerable<string> origins)
        {
            value = Clean(value); if (value.Length == 0) return;
            if (!images.TryGetValue(value, out var known)) images[value] = known = new(StringComparer.Ordinal);
            foreach (var origin in origins) if (!string.IsNullOrWhiteSpace(origin)) known.Add(origin.Length > 256 ? origin[..256] : origin);
        }
        static IEnumerable<string> Origins(JsonNode? value) => (value as JsonArray ?? []).OfType<JsonValue>()
            .Select(item => item.TryGetValue<string>(out var text) ? text : "");
        var current = Clean(Text(target, "foto"));
        Add(current, Origins(target["fotoQuellen"]));
        foreach (var choice in (target["fotoAlternativen"] as JsonArray ?? []).OfType<JsonObject>())
            Add(Text(choice, "foto"), Origins(choice["quellen"]));
        Add(photo, sources);
        static JsonArray List(IEnumerable<string> values) => new(values.Select(value => (JsonNode?)JsonValue.Create(value)).ToArray());
        target["fotoQuellen"] = List(images.GetValueOrDefault(current) ?? []);
        target["fotoAlternativen"] = new JsonArray(images.Where(pair => pair.Key != current).Select(pair => (JsonNode?)new JsonObject {
            ["foto"] = pair.Key, ["quellen"] = List(pair.Value) }).ToArray());
    }

    internal static JsonObject CopyRemoteFields(JsonObject target, JsonObject source, string provider = "")
    {
        var linkedPeople = (target["kontaktpersonen"] as JsonArray ?? []).OfType<JsonObject>()
            .Where(person => Text(person, "kontaktId").Length > 0).Select(person => person.DeepClone().AsObject()).ToArray();
        var oldPhoto = Text(target, "foto");
        var oldOrigins = (target["fotoQuellen"] as JsonArray ?? []).OfType<JsonValue>()
            .Select(value => value.TryGetValue<string>(out var text) ? text : "").ToArray();
        foreach (var name in Names)
        {
            if (name == "foto" && target["fotoManuell"] is JsonValue manualPhoto &&
                manualPhoto.TryGetValue<bool>(out var manual) && manual) continue;
            if (provider is "windows-contacts" or "microsoft-graph")
            {
                if (name is "foto" or "emailEintraege" or "kontaktpersonName" or "kontaktpersonTelefon" or
                    "kontaktpersonStatus" or "kontaktpersonen" or "sozialeMedien" or "vcardRoundtrip") continue;
                if (provider == "microsoft-graph" && name is "anzeigename" or "jubilaeum" or "jubilaeumJahrUnbekannt") continue;
            }
            var dateField = name switch { "geburtstagJahrUnbekannt" => "geburtstag", "jubilaeumJahrUnbekannt" => "jubilaeum", _ => name };
            if (dateField is "geburtstag" or "jubilaeum" && Text(source, dateField).Length == 0 && Text(target, dateField).Length > 0) continue;
            if (name == "anzeigename" && !source.ContainsKey(name)) continue;
            target[name] = source[name]?.DeepClone();
        }
        if (linkedPeople.Length > 0)
        {
            var people = target["kontaktpersonen"] as JsonArray;
            if (people is null) target["kontaktpersonen"] = people = new JsonArray();
            foreach (var linked in linkedPeople)
            {
                if (people.OfType<JsonObject>().Any(person => Text(person, "kontaktId") == Text(linked, "kontaktId") &&
                        Text(person, "status") == Text(linked, "status"))) continue;
                var portable = linked.DeepClone().AsObject(); portable.Remove("kontaktId");
                var same = people.OfType<JsonObject>().Where(person => {
                    var copy = person.DeepClone().AsObject(); copy.Remove("kontaktId"); return JsonNode.DeepEquals(copy, portable);
                }).ToArray();
                if (same.Length == 1) same[0]["kontaktId"] = Text(linked, "kontaktId");
                else people.Add(linked);
            }
        }
        NormalizeBirthday(target);
        NormalizeEmailAddresses(target);
        if (Text(target, "foto") != oldPhoto)
        {
            target["fotoQuellen"] = new JsonArray();
            RememberPhoto(target, oldPhoto, oldOrigins);
        }
        if (provider is not ("windows-contacts" or "microsoft-graph")) RememberPhoto(target, Text(source, "foto"), "system");
        return target;
    }

    internal static string Text(JsonObject value, string name) => value[name]?.GetValue<string>()?.Trim() ?? "";

    internal static JsonObject? Source(JsonObject value, string source)
    {
        return value["syncQuellen"] is JsonObject all && all[source] is JsonObject item ? item : null;
    }

    internal static void SetSource(JsonObject value, string source, RemoteContact remote, bool remoteBaseline = false)
    {
        var baseline = remoteBaseline ? remote.Data : value;
        if (remoteBaseline && source is "windows-contacts" or "microsoft-graph")
            baseline = CopyRemoteFields(value.DeepClone().AsObject(), remote.Data, source);
        var all = value["syncQuellen"] as JsonObject ?? new JsonObject();
        value["syncQuellen"] = all;
        all[source] = new JsonObject
        {
            ["id"] = remote.Id, ["etag"] = remote.ETag, ["geaendert"] = remote.Modified,
            ["eigen"] = remote.Owned,
            ["inhaltFormat"] = "windows-contact-2",
            ["inhaltSha256"] = ContentHash(baseline),
            ["fernInhaltSha256"] = ContentHash(remote.Data)
        };
        value["sync"] = true;
        if (value["syncKonflikte"] is JsonObject pending)
        {
            pending.Remove(source);
            if (pending.Count == 0) value.Remove("syncKonflikte");
        }
    }
}

internal static class ContactCleanupPlan
{
    private sealed record Candidate(JsonObject[] Cards, JsonObject Complete);

    private static IEnumerable<Candidate> Candidates(JsonObject[] contacts, string homeCountry)
    {
        string Name(JsonObject card) => string.Join('\u001f', new[] { "vorname", "nachname", "firma" }
            .Select(field => ContactFields.Text(card, field).ToUpperInvariant()));
        foreach (var named in contacts.GroupBy(Name, StringComparer.Ordinal))
        {
            var cards = named.ToArray();
            if (cards.Length < 2) continue;
            var common = ContactFields.StrongKeys(cards[0], homeCountry);
            foreach (var card in cards.Skip(1)) common.IntersectWith(ContactFields.StrongKeys(card, homeCountry));
            var projected = cards.Select(ContactFields.ContentProjection).ToArray();
            var complete = common.Count == 0 ? -1 : Array.FindIndex(projected,
                candidate => projected.All(part => ContactFields.ContainsContent(candidate, part, homeCountry: homeCountry)));
            if (complete >= 0) yield return new Candidate(cards, cards[complete]);
            else foreach (var exact in cards.GroupBy(ContactFields.ContentHash, StringComparer.Ordinal).Where(group => group.Count() > 1))
                yield return new Candidate(exact.ToArray(), exact.First());
        }
    }

    internal static JsonObject Create(System.Text.Json.JsonElement profile, string homeCountry = "DE")
    {
        var groups = new JsonArray();
        var source = profile.TryGetProperty("einstellungen", out var settings) && settings.TryGetProperty("sync", out var sync) &&
            sync.TryGetProperty("adressbuchUid", out var selected) && selected.ValueKind == System.Text.Json.JsonValueKind.String
            ? selected.GetString() ?? "" : "";
        var raw = profile.TryGetProperty("kontakte", out var values) && values.ValueKind == System.Text.Json.JsonValueKind.Array ? values.GetRawText() : "[]";
        var fingerprint = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(raw))).ToLowerInvariant();
        homeCountry = PhoneRegionInfo.HomeCountry(homeCountry);
        var result = new JsonObject { ["format"] = 1, ["source"] = source, ["homeCountry"] = homeCountry, ["fingerprint"] = fingerprint, ["groups"] = groups };
        if (!NextcloudDavSelection.IsAddressBook(source)) return result;
        if (profile.TryGetProperty("syncNachRestore", out var restore) && restore.ValueKind == System.Text.Json.JsonValueKind.Object &&
            new[] { "additiv", "loeschungsfrei" }.Any(field => restore.TryGetProperty(field, out var flag) && flag.ValueKind == System.Text.Json.JsonValueKind.True)) return result;
        var contacts = JsonNode.Parse(raw)!.AsArray().OfType<JsonObject>().ToArray();
        var metadata = new HashSet<string>(new[] { "id", "uid", "geaendert", "sync", "syncQuellen", "baumKontakt", "importBindungen", "importHerkunfte", "importKonflikt", "kontaktAliase", "fotoAlternativen", "fotoQuellen", "fotoManuell" }, StringComparer.Ordinal);
        foreach (var candidate in Candidates(contacts, homeCountry))
        {
            var cards = candidate.Cards;
            var desiredHash = ContactFields.ContentHash(candidate.Complete);
            if (cards.Any(card => card["fotoManuell"] is JsonValue manual && manual.TryGetValue<bool>(out var pinned) && pinned &&
                ContactFields.Text(card, "foto") != ContactFields.Text(candidate.Complete, "foto"))) continue;
            if (cards.Any(card => ContactFields.Text(card, "id").Length == 0 || card["importKonflikt"]?.GetValue<bool>() == true ||
                    card["syncKonflikte"] is JsonObject { Count: > 0 }) ||
                cards.Select(card => ContactFields.Text(card, "id")).Distinct(StringComparer.Ordinal).Count() != cards.Length) continue;
            var first = cards[0];
            var strong = new[] { "email", "telefon", "mobil" }.Any(field => ContactFields.Text(first, field).Length > 0) ||
                new[] { "emailEintraege", "telefone" }.Any(field => first[field] is JsonArray entries && entries.OfType<JsonObject>().Any(entry => ContactFields.Text(entry, "wert").Length > 0));
            if (!strong) continue;
            var treeIds = cards.Select(card => card["baumKontakt"] is JsonObject tree ? ContactFields.Text(tree, "freigabeId") : "")
                .Where(value => value.Length > 0).Distinct(StringComparer.Ordinal).ToArray();
            if (treeIds.Length > 1 || cards.Select(card => card["baumKontakt"]?["entscheidungHash"]?.GetValue<string>() ?? "")
                .Where(value => value.Length > 0).Distinct(StringComparer.Ordinal).Count() > 1) continue;
            var treeBindings = cards.Select(card => card["baumKontakt"]).OfType<JsonObject>().ToArray();
            // A primary share ID alone cannot establish equivalence of multiple
            // independent bindings. Leave differing binding sets for review.
            if (treeBindings.Any(tree => tree["weitere"] is JsonArray { Count: > 0 }) &&
                treeBindings.Skip(1).Any(tree => !JsonNode.DeepEquals(treeBindings[0], tree))) continue;
            var unknown = cards.SelectMany(card => card.Select(pair => pair.Key)).Distinct(StringComparer.Ordinal)
                .Where(field => !metadata.Contains(field) && !ContactFields.Names.Contains(field));
            if (unknown.Any(field => field is "__proto__" or "prototype" or "constructor" || cards.Select(card => card[field]?.ToJsonString() ?? "null")
                .Where(value => value is not ("null" or "\"\"" or "[]" or "{}" or "false" or "0")).Distinct(StringComparer.Ordinal).Count() > 1)) continue;
            var bindings = cards.Where(card => ContactFields.Source(card, source) is JsonObject map && ContactFields.Text(map, "id").Length > 0).ToArray();
            if (bindings.Length == 0 || bindings.Any(card => ContactFields.Text(ContactFields.Source(card, source)!, "etag").Length == 0)) continue;
            var otherSources = cards.SelectMany(card => (card["syncQuellen"] as JsonObject ?? []).Select(pair => pair.Key))
                .Where(key => key != source).Distinct(StringComparer.Ordinal);
            if (otherSources.Any(key => cards.Select(card => ContactFields.Source(card, key)).OfType<JsonObject>()
                .Select(map => ContactFields.Text(map, "id")).Where(value => value.Length > 0).Distinct(StringComparer.Ordinal).Count() > 1)) continue;
            var keeper = cards.OrderByDescending(card => card["baumKontakt"] is JsonObject)
                .ThenByDescending(card => card["baumKontakt"]?["version"]?.GetValue<long>() ?? 0).First();
            var contentHolder = cards.All(card => ContactFields.ContentHash(card) == desiredHash) ? keeper : candidate.Complete;
            // Retain the provider's original record when Magnolie previously exported a redundant copy.
            var provider = bindings.OrderBy(card => ContactFields.Text(card, "uid").StartsWith("mag-", StringComparison.Ordinal))
                .ThenBy(card => ReferenceEquals(card, keeper) ? 0 : 1).First();
            var keptMapping = ContactFields.Source(provider, source)!;
            static JsonArray Strings(IEnumerable<JsonNode?> values) => new(values.OfType<JsonValue>()
                .Select(value => value.TryGetValue<string>(out var text) ? text : "").Where(value => value.Length > 0)
                .Distinct(StringComparer.Ordinal).Select(value => JsonValue.Create(value)).ToArray());
            var combinedSources = new JsonObject();
            foreach (var card in cards.Reverse())
                foreach (var pair in card["syncQuellen"] as JsonObject ?? []) combinedSources[pair.Key] = pair.Value?.DeepClone();
            combinedSources[source] = keptMapping.DeepClone();
            var combined = new JsonObject { ["syncQuellen"] = combinedSources, ["sync"] = true,
                ["importBindungen"] = Strings(cards.SelectMany(card => card["importBindungen"] as JsonArray ?? [])),
                ["importHerkunfte"] = Strings(cards.SelectMany(card => card["importHerkunfte"] as JsonArray ?? [])),
                ["kontaktAliase"] = new JsonObject {
                    ["ids"] = Strings(cards.SelectMany(card => (card["kontaktAliase"]?["ids"] as JsonArray ?? [])
                        .Append(card["id"]))),
                    ["uids"] = Strings(cards.SelectMany(card => (card["kontaktAliase"]?["uids"] as JsonArray ?? [])
                        .Append(card["uid"])))
                }
            };
            if (keeper["baumKontakt"] is JsonObject tree)
            {
                var mergedTree = tree.DeepClone().AsObject();
                mergedTree["partner"] = Strings(cards.SelectMany(card => card["baumKontakt"]?["partner"] as JsonArray ?? []));
                mergedTree["staende"] = Strings(cards.SelectMany(card => card["baumKontakt"]?["staende"] as JsonArray ?? []));
                combined["baumKontakt"] = mergedTree;
            }
            var gallery = new JsonObject { ["foto"] = contentHolder["foto"]?.DeepClone(),
                ["fotoQuellen"] = contentHolder["fotoQuellen"]?.DeepClone() ?? new JsonArray() };
            static string[] PhotoSources(JsonNode? sources) => (sources as JsonArray ?? []).OfType<JsonValue>()
                .Select(value => value.TryGetValue<string>(out var text) ? text : "").ToArray();
            foreach (var card in cards)
            {
                ContactFields.RememberPhoto(gallery, ContactFields.Text(card, "foto"), PhotoSources(card["fotoQuellen"]));
                foreach (var image in (card["fotoAlternativen"] as JsonArray ?? []).OfType<JsonObject>())
                    ContactFields.RememberPhoto(gallery, ContactFields.Text(image, "foto"), PhotoSources(image["quellen"]));
            }
            combined["fotoAlternativen"] = gallery["fotoAlternativen"]?.DeepClone() ?? new JsonArray();
            combined["fotoQuellen"] = gallery["fotoQuellen"]?.DeepClone() ?? new JsonArray();
            combined["fotoManuell"] = cards.Any(card => card["fotoManuell"] is JsonValue manual && manual.TryGetValue<bool>(out var pinned) && pinned);
            foreach (var field in unknown)
                if (keeper[field] is null) combined[field] = cards.Select(card => card[field]).FirstOrDefault(value => value is not null)?.DeepClone();
            var deletions = new JsonArray();
            foreach (var duplicate in bindings.GroupBy(card => ContactFields.Text(ContactFields.Source(card, source)!, "id"), StringComparer.Ordinal))
            {
                if (duplicate.Key == ContactFields.Text(keptMapping, "id")) continue;
                var removed = duplicate.First();
                var removedMapping = ContactFields.Source(removed, source)!;
                deletions.Add(new JsonObject { ["mapping"] = removedMapping.DeepClone(),
                    ["keeperId"] = ContactFields.Text(keptMapping, "id"),
                    ["contentHash"] = ContactFields.Text(removedMapping, "fernInhaltSha256") is { Length: 64 } remoteHash ? remoteHash : ContactFields.ContentHash(removed),
                    ["keeperHash"] = ContactFields.Text(keptMapping, "fernInhaltSha256") is { Length: 64 } keeperHash ? keeperHash : ContactFields.ContentHash(provider),
                    ["desiredHash"] = desiredHash });
            }
            groups.Add(new JsonObject { ["keepId"] = ContactFields.Text(keeper, "id"),
                ["ids"] = new JsonArray(cards.Select(card => JsonValue.Create(ContactFields.Text(card, "id"))).ToArray()),
                ["metadata"] = combined, ["mapping"] = keptMapping.DeepClone(), ["deletions"] = deletions,
                ["contentFromId"] = ContactFields.Text(contentHolder, "id"),
                ["contentFields"] = new JsonArray(ContactFields.Names.Select(field => JsonValue.Create(field)).ToArray()) });
        }
        return result;
    }
}

// A separate format, never a redefinition of the shipped windows-1 hash.
// Contacts continue to use SyncBaseline unchanged.
internal static class CalendarSyncBaseline
{
    internal static string Format(bool tasks = false) => tasks ? "windows-task-2" : "windows-calendar-2";
    internal static bool Current(JsonObject? mapping, bool tasks = false) =>
        mapping is not null && ContactFields.Text(mapping, "inhaltFormat") == Format(tasks) &&
        ContactFields.Text(mapping, "inhaltSha256").Length > 0;

    internal static string Hash(JsonObject value, IEnumerable<string> fields, bool tasks = false)
    {
        var projection = value.DeepClone().AsObject();
        var colour = value["akzentFarbe"]?.GetValue<string>() ?? "";
        projection["akzentFarbe"] = System.Text.RegularExpressions.Regex.IsMatch(colour, "^#[0-9a-fA-F]{6}$") ? colour.ToLowerInvariant() : "";
        if (value["icsRoundtrip"] is JsonArray raw)
        {
            var kept = new JsonArray(); var depth = 0;
            foreach (var node in raw)
            {
                var line = node?.GetValue<string>() ?? "";
                if (line.StartsWith("BEGIN:", StringComparison.OrdinalIgnoreCase)) depth++;
                if (depth != 0 || !line.StartsWith("X-MAGNOLIE-ACCENT-COLOR:", StringComparison.OrdinalIgnoreCase)) kept.Add(node?.DeepClone());
                if (line.StartsWith("END:", StringComparison.OrdinalIgnoreCase)) depth = Math.Max(0, depth - 1);
            }
            projection["icsRoundtrip"] = kept;
        }
        if (tasks) projection["icsElternUid"] = value.ContainsKey("icsElternUid") ? value["icsElternUid"]?.DeepClone() : value["elternUid"]?.DeepClone();
        return SyncBaseline.Hash(projection, fields.Concat(tasks ? new[] { "akzentFarbe", "kategorien", "icsElternUid" } : new[] { "akzentFarbe" }).Distinct(StringComparer.Ordinal));
    }

    internal static bool Dirty(JsonObject value, JsonObject? mapping, IEnumerable<string> fields,
        JsonObject? unchangedRemote = null, bool tasks = false, JsonObject? observedRemote = null)
    {
        var names = fields as string[] ?? fields.ToArray();
        var hash = Hash(value, names, tasks);
        if (Current(mapping, tasks) && hash == ContactFields.Text(mapping!, "inhaltSha256")) return false;
        if (LegacyCoversDifference(value, mapping, observedRemote ?? unchangedRemote, tasks))
            return SyncBaseline.Dirty(value, mapping, names, unchangedRemote);
        // Unknown/legacy hashes do not cover colour. Only current content
        // equality with the observed remote can establish a clean baseline.
        return unchangedRemote is null || hash != Hash(unchangedRemote, names, tasks);
    }

    internal static bool LegacyCoversDifference(JsonObject value, JsonObject? mapping,
        JsonObject? remote, bool tasks = false)
    {
        // Preserve the already supported location-only legacy normalization,
        // but never extend its authority to a field absent from windows-1.
        // Equality of *all* added fields is independent evidence, not an old
        // hash's claim that colour/category/parent differences are clean.
        return remote is not null && mapping is not null &&
            ContactFields.Text(mapping, "inhaltFormat") == "windows-1" &&
            ContactFields.Text(mapping, "inhaltSha256").Length == 64 &&
            Hash(value, Array.Empty<string>(), tasks) == Hash(remote, Array.Empty<string>(), tasks);
    }
}

internal static class SyncBaseline
{
    internal static string Hash(JsonObject value, IEnumerable<string> fields)
    {
        var projection = new JsonObject();
        foreach (var field in fields)
        {
            var node = value[field];
            // The frontend materializes empty/default fields when saving imported records.
            if (node is null || node.ToJsonString() is "\"\"" or "[]" or "{}" or "false" or "0") continue;
            projection[field] = node.DeepClone();
        }
        return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
            MagnolienbaumCrypto.Canonical(projection))).ToLowerInvariant();
    }

    internal static bool Dirty(JsonObject value, JsonObject? mapping, IEnumerable<string> fields,
        JsonObject? unchangedRemote = null)
    {
        var names = fields as string[] ?? fields.ToArray();
        var hash = Hash(value, names);
        if (mapping?["inhaltFormat"]?.GetValue<string>() == "windows-1" &&
            mapping["inhaltSha256"] is JsonValue baseline && baseline.TryGetValue<string>(out var saved))
        {
            if (saved == hash || unchangedRemote is not null && hash == Hash(unchangedRemote, names)) return false;
            // Older native ICS readers kept LOCATION only in opaque metadata;
            // the frontend already projected the same location into `ort`.
            // Accept that exact old fingerprint, not a genuine location edit.
            if (names.Contains("ort") && names.Contains("icsRoundtrip") && value["ort"] is JsonValue location &&
                location.TryGetValue<string>(out var current) && ExchangeCodec.CalendarRoundtripLocation(value) is { } projected &&
                current.Trim() == projected)
            {
                var legacy = value.DeepClone().AsObject(); legacy.Remove("ort");
                if (Hash(legacy, names) == saved) return false;
            }
            return true;
        }
        // Shipped mappings have no content baseline. Only an unchanged remote
        // revision can establish one without hiding an unsynchronized local edit.
        return unchangedRemote is null || hash != Hash(unchangedRemote, names);
    }

    internal static void RequireDeletionRevision(JsonObject? mapping, string etag)
    {
        if (string.IsNullOrWhiteSpace(etag) || mapping?["etag"]?.GetValue<string>() != etag)
            throw new InvalidOperationException("Das DAV-Objekt wurde gleichzeitig geändert.");
    }

    internal static bool ContainsSavedResult(JsonObject result, JsonObject saved)
    {
        if (result["syncEpoch"] is not null && !JsonNode.DeepEquals(result["syncEpoch"], saved["syncEpoch"])) return false;
        var contactsOnly = false;
        if (result.ContainsKey("syncScope"))
        {
            if (result["syncScope"] is not JsonObject scope || !NextcloudSyncJournal.IsValidScope(scope) ||
                result["syncAbgleichBasis"] is not JsonObject || saved["syncAbgleichNachweis"] is not JsonObject)
                return false;
            contactsOnly = scope["calendarIds"] is JsonArray { Count: 0 };
        }
        if (result["syncAbgleichBasis"] is JsonObject basis && saved["syncAbgleichNachweis"] is JsonObject current)
        {
            if (!JsonNode.DeepEquals(result["transactionId"], current["transactionId"])) return false;
            result = result.DeepClone().AsObject();
            foreach (var field in new[] { "termine", "aufgaben", "kontakte", "jahrestage" })
            {
                if (basis[field] is not JsonArray before || current[field] is not JsonArray local || result[field] is not JsonArray remote) return false;
                if (contactsOnly && field != "kontakte")
                {
                    if (!JsonNode.DeepEquals(before, remote) || !JsonNode.DeepEquals(local, saved[field])) return false;
                    result[field] = local.DeepClone();
                    continue;
                }
                var reconciled = field switch
                {
                    "kontakte" => ReconcileContacts(before, local, remote),
                    "jahrestage" => ReconcileAnniversaries(before, local, remote),
                    _ => Reconcile(before, local, remote)
                };
                if (reconciled is null) return false;
                result[field] = reconciled;
            }
            foreach (var field in new[] { "termine", "aufgaben", "kontakte" })
            {
                if (basis["geloescht"]?[field] is not JsonArray before || current["geloescht"]?[field] is not JsonArray local || result["geloescht"]?[field] is not JsonArray remote) return false;
                if (field == "kontakte")
                {
                    if (saved["geloescht"]?[field] is not JsonArray marks ||
                        !ContainsSavedContactDeletions(before, local, remote, marks)) return false;
                    result["geloescht"]![field] = marks.DeepClone();
                }
                else if (contactsOnly)
                {
                    if (!JsonNode.DeepEquals(before, remote) ||
                        !JsonNode.DeepEquals(local, saved["geloescht"]?[field])) return false;
                    result["geloescht"]![field] = local.DeepClone();
                }
                else result["geloescht"]![field] = Reconcile(before, local, remote);
            }
        }
        // The frontend retires its own in-progress marker when adopting a
        // completed result. A matching durable handoff proves which transaction
        // it adopted; no domain fields, mappings or other commit markers are optional.
        var transaction = result["transactionId"] is JsonValue transactionValue && transactionValue.TryGetValue<string>(out var text) ? text : "";
        if (transaction is { Length: 64 } && transaction.All(Uri.IsHexDigit) && result["syncAbgleichBasis"] is JsonObject &&
            saved["syncAbgleichNachweis"] is JsonObject markerProof && JsonNode.DeepEquals(markerProof["transactionId"], result["transactionId"]) &&
            result["syncMetadaten"] is JsonObject expectedMetadata && expectedMetadata["nextcloud"] is JsonObject expectedProgress &&
            JsonNode.DeepEquals(expectedProgress["ausstehendeTransaktion"], result["transactionId"]) &&
            saved["syncMetadaten"] is JsonObject savedMetadata && savedMetadata["nextcloud"] is JsonObject savedProgress && !savedProgress.ContainsKey("ausstehendeTransaktion"))
        {
            result = result.DeepClone().AsObject();
            result["syncMetadaten"]!["nextcloud"]!.AsObject().Remove("ausstehendeTransaktion");
        }
        return new[] { "termine", "aufgaben", "kontakte", "jahrestage", "geloescht", "letzterSync", "letzteSyncs", "syncMetadaten" }
            .All(field => result.ContainsKey(field) && saved.ContainsKey(field) && ContainsProjection(result[field], saved[field]));
    }

    internal static bool ContainsProjection(JsonNode? expected, JsonNode? actual)
    {
        // Accept frontend defaults and redundant DAV/ICS fields, not missing domain content or mappings.
        if (expected is JsonObject obj) return actual is JsonObject other && obj.All(pair =>
            other.ContainsKey(pair.Key) ? ContainsProjection(pair.Value, other[pair.Key]) :
            pair.Value is null || pair.Value.ToJsonString() is "\"\"" or "[]" or "{}" or "false" or "0" ||
            (pair.Key is "davHref" or "davEtag") && obj["syncQuellen"] is JsonObject ||
            pair.Key == "icsStatus" && obj["icsRoundtrip"] is JsonArray ||
            obj.ContainsKey("art") && (pair.Key == "rruleForm" || pair.Key == "intervall" && pair.Value.ToJsonString() == "1"));
        if (expected is JsonArray array) return actual is JsonArray otherArray && array.Count == otherArray.Count &&
            array.Zip(otherArray).All(pair => ContainsProjection(pair.First, pair.Second));
        return JsonNode.DeepEquals(expected, actual);
    }

    internal static bool ContainsSavedContactDeletions(JsonArray before, JsonArray latest, JsonArray result, JsonArray saved)
    {
        if (before.Concat(latest).Concat(result).Concat(saved).Any(node => node is not JsonObject ||
            node["syncQuellen"] is not (null or JsonObject))) return false;
        var expected = ReconcileContactDeletions(before, latest, result);
        var actual = ContactDeletionBindings(saved).ToArray();
        return actual.Length == expected.Count &&
            actual.Select(binding => binding.Key).Distinct(StringComparer.Ordinal).Count() == actual.Length &&
            actual.All(binding => expected.TryGetValue(binding.Key, out var mark) &&
                JsonNode.DeepEquals(mark["syncQuellen"], binding.Value["syncQuellen"]) &&
                ContainsProjection(mark, binding.Value));
    }

    private static IEnumerable<KeyValuePair<string, JsonObject>> ContactDeletionBindings(JsonArray marks)
    {
        foreach (var mark in marks.OfType<JsonObject>())
        {
            var sources = mark["syncQuellen"] as JsonObject;
            IEnumerable<(string? Source, JsonNode? Binding)> bindings = sources is { Count: > 0 }
                ? sources.Select(pair => ((string?)pair.Key, pair.Value)) : [(null, null)];
            foreach (var (source, binding) in bindings)
            {
                var identity = new JsonArray(mark["uid"]?.DeepClone(), mark["zeit"]?.DeepClone(),
                    mark["kontaktDuplikat"]?.DeepClone(), source,
                    (binding as JsonObject)?["id"]?.DeepClone() ?? JsonValue.Create(""));
                var key = Convert.ToHexString(MagnolienbaumCrypto.Canonical(identity));
                var projected = mark.DeepClone().AsObject();
                projected["syncQuellen"] = source is null ? new JsonObject() : new JsonObject { [source] = binding?.DeepClone() };
                yield return new(key, projected);
            }
        }
    }

    private static Dictionary<string, JsonObject> ReconcileContactDeletions(JsonArray before, JsonArray latest, JsonArray result)
    {
        // Mirror the WebView's three-way merge per binding, without depending on mark grouping.
        static Dictionary<string, JsonObject> Index(JsonArray marks) => ContactDeletionBindings(marks)
            .GroupBy(binding => binding.Key, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.Last().Value, StringComparer.Ordinal);
        var old = Index(before);
        var local = Index(latest);
        var expected = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        bool Changed(string key, JsonObject item) =>
            !JsonNode.DeepEquals(old.GetValueOrDefault(key)?["syncQuellen"], item["syncQuellen"]);
        foreach (var (key, item) in Index(result))
        {
            if (local.Remove(key, out var current)) expected[key] = Changed(key, current) ? current : item;
            else if (!old.ContainsKey(key)) expected[key] = item;
        }
        foreach (var (key, item) in local)
            if (Changed(key, item)) expected[key] = item;
        return expected;
    }

    private static JsonArray Reconcile(JsonArray baseline, JsonArray current, JsonArray remote)
    {
        static string Key(JsonObject item) => ContactFields.Text(item, "uid") is { Length: > 0 } uid ? uid : ContactFields.Text(item, "id");
        return ReconcileBy(baseline, current, remote, Key);
    }

    // Keep calendar/import identities separate, including first binding by the same local ID.
    // The existing contact and deletion proof contracts are not changed.
    internal static JsonArray? ReconcileAnniversaries(JsonArray baseline, JsonArray current, JsonArray remote)
    {
        static string Text(JsonObject item, string field) =>
            item[field] is JsonValue value && value.TryGetValue<string>(out var text) ? text : "";
        JsonArray[] lists = [baseline, current, remote];
        var byId = new Dictionary<(string Id, string Uid), HashSet<string>>();
        var byUid = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);
        foreach (var list in lists)
            foreach (var node in list)
            {
                if (node is not JsonObject item) return null;
                var source = Text(item, "syncKalenderUid");
                var uid = Text(item, "uid");
                var id = Text(item, "id");
                if (source.Length == 0 || uid.Length == 0) continue;
                if (!byUid.TryGetValue(uid, out var sources)) byUid[uid] = sources = new(StringComparer.Ordinal);
                sources.Add(source);
                if (id.Length == 0) continue;
                if (!byId.TryGetValue((id, uid), out var ownSources)) byId[(id, uid)] = ownSources = new(StringComparer.Ordinal);
                ownSources.Add(source);
            }
        string? Key(JsonObject item)
        {
            var uid = Text(item, "uid");
            var id = Text(item, "id");
            if (uid.Length == 0)
                return id.Length == 0 ? null : System.Text.Json.JsonSerializer.Serialize(new[] { "id", id });
            var source = Text(item, "syncKalenderUid");
            if (source.Length == 0)
            {
                var known = id.Length != 0 ? byId.GetValueOrDefault((id, uid)) : byUid.GetValueOrDefault(uid);
                if (known is { Count: > 1 }) return null;
                if (known is { Count: 1 }) source = known.Single();
                else
                {
                    if (item["kalenderQuelle"] is not (null or JsonObject)) return null;
                    source = Text(item, "icsQuelleId");
                    if (source.Length == 0 && item["kalenderQuelle"] is JsonObject origin)
                        source = Text(origin, "id");
                }
            }
            return System.Text.Json.JsonSerializer.Serialize(new[] { "uid", source, uid });
        }
        foreach (var list in lists)
        {
            var keys = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in list.OfType<JsonObject>())
                if (Key(item) is not string key || !keys.Add(key)) return null;
        }
        return ReconcileBy(baseline, current, remote, item => Key(item)!);
    }

    internal static JsonArray? ReconcileContacts(JsonArray baseline, JsonArray current, JsonArray remote)
    {
        static string Text(JsonObject card, string name) =>
            card[name] is JsonValue value && value.TryGetValue<string>(out var text) ? text : "";
        JsonArray[] lists = [baseline, current, remote];
        var ambiguous = new HashSet<string>(StringComparer.Ordinal);
        foreach (var list in lists)
        {
            var uids = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in list)
            {
                if (item is not JsonObject card) return null;
                var uid = Text(card, "uid");
                if (uid.Length > 0 && !uids.Add(uid)) ambiguous.Add(uid);
            }
        }
        string Key(JsonObject card)
        {
            var uid = Text(card, "uid");
            if (uid.Length > 0 && !ambiguous.Contains(uid)) return "uid:" + uid;
            var id = Text(card, "id");
            return id.Length > 0 ? "id:" + id : "";
        }
        foreach (var list in lists)
        {
            var keys = new HashSet<string>(StringComparer.Ordinal);
            foreach (var card in list.OfType<JsonObject>())
            {
                var key = Key(card);
                if (key.Length == 0 || !keys.Add(key)) return null;
            }
        }
        return ReconcileBy(baseline, current, remote, Key);
    }

    private static JsonArray ReconcileBy(JsonArray baseline, JsonArray current, JsonArray remote, Func<JsonObject, string> keyFor)
    {
        var before = baseline.OfType<JsonObject>().ToDictionary(keyFor, StringComparer.Ordinal);
        var local = current.OfType<JsonObject>().ToDictionary(keyFor, StringComparer.Ordinal);
        var result = new JsonArray();
        foreach (var item in remote.OfType<JsonObject>())
        {
            var key = keyFor(item); before.TryGetValue(key, out var original); local.Remove(key, out var now);
            if (original is not null && now is null) continue;
            var merged = item.DeepClone().AsObject();
            if (now is not null && !JsonNode.DeepEquals(original, now))
                foreach (var field in (original?.Select(pair => pair.Key) ?? []).Concat(now.Select(pair => pair.Key)).Distinct())
                {
                    if (JsonNode.DeepEquals(original?[field], now[field])) continue;
                    if (now.ContainsKey(field)) merged[field] = now[field]?.DeepClone();
                    else merged.Remove(field);
                }
            result.Add(merged);
        }
        foreach (var (key, item) in local)
            if (!JsonNode.DeepEquals(before.GetValueOrDefault(key), item)) result.Add(item.DeepClone());
        return result;
    }
}

internal sealed class ContactSyncEngine
{
    internal async Task<ContactSyncResult> SyncAsync(string source, JsonArray contacts, JsonArray tombstones,
        long lastSync, IContactRemote remoteStore, CancellationToken cancellationToken = default,
        bool additiveOnly = false, Func<Task>? beforeMutation = null, string homeCountry = "")
    {
        additiveOnly |= remoteStore.CanWrite == false;
        var local = new JsonArray(contacts.Select(item => item?.DeepClone()).ToArray());
        var dead = new JsonArray(tombstones.Select(item => item?.DeepClone()).ToArray());
        var unresolvedMarks = dead.OfType<JsonObject>()
            .Where(item => item["kontaktUidUngeklaert"] is JsonValue value &&
                value.TryGetValue<bool>(out var unresolved) && unresolved).ToHashSet();
        var unresolvedUids = unresolvedMarks
            .Select(item => ContactFields.Text(item, "uid")).Where(uid => uid.Length > 0)
            .ToHashSet(StringComparer.Ordinal);
        IEnumerable<JsonObject> DeletionMarks() => dead.OfType<JsonObject>().Where(mark => !unresolvedMarks.Contains(mark));
        var received = await remoteStore.ReadAsync(cancellationToken).ConfigureAwait(false);
        var birthdayRepairs = new HashSet<string>(StringComparer.Ordinal);
        // Remember the uncorrected wire state separately: a normalized content
        // baseline must not hide a repair still owed to the remote source.
        var remote = received.Select(item =>
        {
            var data = item.Data.DeepClone().AsObject();
            if (ContactFields.NormalizeBirthday(data) && remoteStore.SupportsYearlessBirthdays) birthdayRepairs.Add(item.Id);
            return item with { Data = data };
        }).ToArray();
        foreach (var item in local.OfType<JsonObject>())
        { ContactFields.NormalizeBirthday(item); ContactFields.NormalizeEmailAddresses(item); }
        if (remote.Any(item => string.IsNullOrWhiteSpace(item.Id)) || remote.Select(item => item.Id).Distinct(StringComparer.Ordinal).Count() != remote.Length)
            throw new InvalidDataException(NativeLocalization.Gettext("The Nextcloud response was incomplete."));
        var remoteById = remote.ToDictionary(item => item.Id, StringComparer.Ordinal);
        var mappedIds = local.OfType<JsonObject>()
            .Select(card => (Id: ContactFields.Source(card, source)?["id"]?.GetValue<string>(),
                Uid: card["sync"] is JsonValue flag && flag.TryGetValue<bool>(out var enabled) && enabled
                    ? ContactFields.Text(card, "uid") : ""))
            .Where(item => !string.IsNullOrWhiteSpace(item.Id)).GroupBy(item => item.Id!, StringComparer.Ordinal)
            .Where(group => group.Count() == 1).ToDictionary(group => group.Key, group => group.First().Uid, StringComparer.Ordinal);
        if (!additiveOnly)
            foreach (var tombstone in DeletionMarks().ToArray())
            {
                var uid = ContactFields.Text(tombstone, "uid");
                if (uid.Length == 0 || tombstone["kontaktDuplikat"] is JsonObject ||
                    ContactFields.Source(tombstone, source)?["id"]?.GetValue<string>() is not string id ||
                    !remoteById.ContainsKey(id) ||
                    !mappedIds.TryGetValue(id, out var liveUid) || liveUid != uid)
                    continue;
                // A saved live card supersedes an ordinary delete of the same provider row.
                var sources = tombstone["syncQuellen"]!.AsObject();
                sources.Remove(source);
                if (sources.Count == 0) dead.Remove(tombstone);
            }
        if (!additiveOnly && NextcloudDavSelection.IsAddressBook(source))
            foreach (var tombstone in DeletionMarks())
            {
                var mapping = ContactFields.Source(tombstone, source);
                if (mapping?["id"]?.GetValue<string>() is string id && remoteById.TryGetValue(id, out var other))
                {
                    if (tombstone["kontaktDuplikat"] is JsonObject proof)
                    {
                        var keeperId = ContactFields.Text(proof, "keeperId");
                        var expected = ContactFields.Text(proof, "contentHash");
                        var keeperHash = ContactFields.Text(proof, "keeperHash") is { Length: 64 } prior ? prior : expected;
                        var desiredHash = ContactFields.Text(proof, "desiredHash") is { Length: 64 } desired ? desired : expected;
                        if (ContactFields.Text(proof, "source") != source || keeperId == id || expected.Length != 64 ||
                            !remoteById.TryGetValue(keeperId, out var keeper) || other.ETag.Length == 0 ||
                            ContactFields.ContentHash(other.Data) != expected ||
                            ContactFields.ContentHash(keeper.Data) is var currentKeeper && currentKeeper != keeperHash && currentKeeper != desiredHash ||
                            !local.OfType<JsonObject>().Any(card => ContactFields.Text(ContactFields.Source(card, source) ?? new JsonObject(), "id") == keeperId))
                            throw new InvalidOperationException("Die Kontaktkopien wurden gleichzeitig geändert; nichts wurde entfernt.");
                    }
                    else SyncBaseline.RequireDeletionRevision(mapping, other.ETag);
                }
            }
        var reservedIds = local.Concat(dead).OfType<JsonObject>()
            .Select(item => ContactFields.Source(item, source)?["id"]?.GetValue<string>())
            .Where(id => !string.IsNullOrWhiteSpace(id)).ToHashSet(StringComparer.Ordinal);
        reservedIds.UnionWith(remote.Where(item => unresolvedUids.Contains(ContactFields.Text(item.Data, "uid")))
            .Select(item => item.Id));
        var sameContent = remote.GroupBy(item => ContactFields.ComparisonKey(item.Data, homeCountry), StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.ToArray(), StringComparer.Ordinal);
        var imported = 0; var exported = 0; var updated = 0; var deleted = 0; var errors = 0; var conflicts = 0;

        foreach (var item in local.OfType<JsonObject>().ToArray())
        {
            cancellationToken.ThrowIfCancellationRequested();
            var uid = ContactFields.Text(item, "uid");
            if (uid.Length == 0) { uid = $"mag-{Guid.NewGuid():N}@magnolie-organizer"; item["uid"] = uid; }
            var mapping = ContactFields.Source(item, source);
            var originalMapping = mapping?.DeepClone();
            var remoteId = mapping?["id"]?.GetValue<string>() ?? "";
            if (remoteId.Length == 0 && sameContent.TryGetValue(ContactFields.ComparisonKey(item, homeCountry), out var equal))
            {
                // A different provider UID does not make otherwise identical
                // contact data a new person. Names alone remain ambiguous.
                var hasContactDetails = new[] { "email", "telefon", "mobil" }.Any(field => ContactFields.Text(item, field).Length > 0) ||
                    new[] { "emails", "emailEintraege", "telefone" }.Any(field => item[field] is JsonArray entries && entries.Any(entry =>
                        entry is JsonValue text && text.TryGetValue<string>(out var value) && !string.IsNullOrWhiteSpace(value) ||
                        entry is JsonObject detail && ContactFields.Text(detail, "wert").Length > 0));
                var available = equal.Where(other => remoteById.ContainsKey(other.Id) && !reservedIds.Contains(other.Id)).ToArray();
                var sameUid = available.Where(other => ContactFields.Text(other.Data, "uid") == uid).Take(2).ToArray();
                // Windows .contact deletion ownership is tied to its embedded
                // Magnolie UID; do not infer a different identity there.
                var candidates = sameUid.Length > 0 ? sameUid : source != "windows-contacts" && hasContactDetails ? available.Take(2).ToArray() : [];
                if (candidates.Length == 1)
                {
                    var same = candidates[0];
                    ContactFields.SetSource(item, source, same);
                    mapping = ContactFields.Source(item, source); remoteId = same.Id;
                    mappedIds[remoteId] = uid; reservedIds.Add(remoteId);
                }
                else if (source != "windows-contacts" && hasContactDetails)
                {
                    // An existing equal source record is not permission to create
                    // another one just because a local duplicate already owns it.
                    continue;
                }
            }
            if (additiveOnly && remoteId.Length == 0)
            {
                var matches = remoteById.Values.Where(value => ContactFields.Text(value.Data, "uid") == uid).ToArray();
                if (matches.Length == 1)
                {
                    var other = matches[0]; remoteById.Remove(other.Id);
                    if (other.Modified > (item["geaendert"]?.GetValue<long>() ?? 0))
                    {
                        ContactFields.CopyRemoteFields(item, other.Data, source); item["geaendert"] = other.Modified;
                    }
                    ContactFields.SetSource(item, source, other, remoteBaseline: true);
                }
                continue;
            }
            if (remoteId.Length > 0 && !mappedIds.ContainsKey(remoteId))
            {
                remoteById.Remove(remoteId);
                errors++;
                continue;
            }
            if (remoteId.Length > 0 && mappedIds.ContainsKey(remoteId))
            {
                if (!remoteById.Remove(remoteId, out var other))
                {
                    if (additiveOnly) { if (mapping is not null) mapping["inhaltSha256"] = ""; continue; }
                    if (!ContactFields.Dirty(item, mapping)) { local.Remove(item); deleted++; continue; }
                    if (beforeMutation is not null) await beforeMutation();
                    try { var made = await remoteStore.CreateAsync(uid, item, cancellationToken); ContactFields.SetSource(item, source, made); exported++; }
                    catch { errors++; }
                    continue;
                }
                ContactFields.RememberPhoto(item, ContactFields.Text(other.Data, "foto"), "system");
                var localTime = item["geaendert"]?.GetValue<long>() ?? 0;
                var priorEtag = mapping?["etag"]?.GetValue<string>() ?? "";
                var remoteChanged = priorEtag.Length > 0 || other.ETag.Length > 0
                    ? priorEtag != other.ETag : (mapping?["geaendert"]?.GetValue<long>() ?? lastSync) != other.Modified;
                var localChanged = ContactFields.Dirty(item, mapping, other.Data);
                var localProjection = ContactFields.ConflictProjection(item);
                var remoteProjection = ContactFields.ConflictProjection(other.Data);
                var sourceTransliteration = originalMapping is JsonObject original && ContactFields.Text(original, "id") == remoteId;
                var sameLabelValues = ContactFields.SameLabelValues(item, other.Data, homeCountry, sourceTransliteration);
                // Membership sets must use the source baseline, never additive union.
                var sameContact = sameLabelValues || JsonNode.DeepEquals(localProjection["gruppen"], remoteProjection["gruppen"]) &&
                    ContactFields.NonConflicting(localProjection, remoteProjection);
                var incomingData = sameContact ? ContactFields.MergeAdditions(item, other.Data) : other.Data;
                var conflictingChanges = remoteChanged && localChanged && !sameContact;
                if (sameContact && item["syncKonflikte"] is JsonObject resolved)
                {
                    resolved.Remove(source);
                    if (resolved.Count == 0) item.Remove("syncKonflikte");
                }
                var repairBirthday = birthdayRepairs.Contains(other.Id) ||
                    ContactFields.Text(item, "geburtstag").Length > 0 && ContactFields.Text(other.Data, "geburtstag").Length == 0 &&
                    (remoteStore.SupportsYearlessBirthdays || !ContactFields.Text(item, "geburtstag").StartsWith("--", StringComparison.Ordinal));
                var wroteRemote = false;
                if (sameLabelValues)
                {
                    if (ContactFields.SameLabelMetadata(item, other.Data, homeCountry, sourceTransliteration))
                        ContactFields.SetSource(item, source, other, remoteBaseline: additiveOnly);
                    else
                    {
                        var clockLimit = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() + 300000;
                        // An unchanged original source revision is not a newer
                        // user edit merely because our own prior write is recent.
                        var incomingNewer = remoteChanged && localTime > 0 && localTime <= clockLimit &&
                            other.Modified > 0 && other.Modified <= clockLimit && other.Modified > localTime;
                        if (incomingNewer)
                        {
                            ContactFields.CopyRemoteFields(item, other.Data, source); item["geaendert"] = other.Modified;
                            ContactFields.SetSource(item, source, other, remoteBaseline: additiveOnly); updated++;
                        }
                        else if (additiveOnly) ContactFields.SetSource(item, source, other, remoteBaseline: true);
                        else
                        {
                            if (beforeMutation is not null) await beforeMutation();
                            try
                            {
                                var changed = await remoteStore.UpdateAsync(other, uid, item, cancellationToken);
                                ContactFields.SetSource(item, source, changed); updated++; wroteRemote = true;
                            }
                            catch { errors++; }
                        }
                    }
                }
                else if (additiveOnly)
                {
                    if (other.Modified > localTime)
                    {
                        ContactFields.CopyRemoteFields(item, incomingData, source); item["geaendert"] = other.Modified;
                    }
                    ContactFields.SetSource(item, source, other, remoteBaseline: true);
                }
                else if (conflictingChanges)
                {
                    // A competing version is a decision on the existing person,
                    // not a new person that should be uploaded with a fresh UID.
                    var pending = item["syncKonflikte"] as JsonObject ?? new JsonObject();
                    var remoteMapping = new JsonObject();
                    ContactFields.SetSource(remoteMapping, source, other, remoteBaseline: true);
                    pending[source] = new JsonObject { ["kontakt"] = other.Data.DeepClone(),
                        ["mapping"] = ContactFields.Source(remoteMapping, source)!.DeepClone() };
                    item["syncKonflikte"] = pending;
                    conflicts++;
                }
                else if (remoteChanged)
                {
                    ContactFields.CopyRemoteFields(item, incomingData, source); item["geaendert"] = other.Modified;
                    ContactFields.SetSource(item, source, other); updated++;
                }
                else if (localChanged)
                {
                    if (beforeMutation is not null) await beforeMutation();
                    try { var changed = await remoteStore.UpdateAsync(other, uid, item, cancellationToken); ContactFields.SetSource(item, source, changed); updated++; wroteRemote = true; }
                    catch { errors++; }
                }
                else ContactFields.SetSource(item, source, other);
                if (!additiveOnly && (repairBirthday || remoteStore.CanWrite == true && ContactFields.NormalizeEmailAddresses(other.Data, apply: false)) && !wroteRemote && !conflictingChanges && errors == 0)
                {
                    if (beforeMutation is not null) await beforeMutation();
                    try { var changed = await remoteStore.UpdateAsync(other, uid, item, cancellationToken); ContactFields.SetSource(item, source, changed); updated++; }
                    catch
                    {
                        // A cosmetic repair receipt cannot be fabricated from
                        // the original uppercase wire record after a failed CAS.
                        if (item["syncQuellen"] is JsonObject sources)
                        {
                            if (originalMapping is null) sources.Remove(source);
                            else sources[source] = originalMapping.DeepClone();
                        }
                        errors++;
                    }
                }
                continue;
            }
            if (!additiveOnly)
            {
                if (beforeMutation is not null) await beforeMutation();
                try { var made = await remoteStore.CreateAsync(uid, item, cancellationToken); ContactFields.SetSource(item, source, made); remoteById.Remove(made.Id); exported++; }
                catch { errors++; }
            }
        }

        if (!additiveOnly && errors == 0 && conflicts == 0)
            foreach (var tombstone in DeletionMarks().ToArray())
            {
                var mapping = ContactFields.Source(tombstone, source);
                var id = mapping?["id"]?.GetValue<string>() ?? "";
                var other = id.Length > 0 ? remote.FirstOrDefault(item => item.Id == id) : null;
                if (other is null)
                {
                    if (tombstone["kontaktDuplikat"] is JsonObject proof && ContactFields.Text(proof, "source") == source)
                    {
                        var sources = tombstone["syncQuellen"] as JsonObject;
                        sources?.Remove(source);
                        if (sources is null || sources.Count == 0) dead.Remove(tombstone);
                    }
                    continue;
                }
                remoteById.Remove(id);
                if (beforeMutation is not null) await beforeMutation();
                try
                {
                    await remoteStore.DeleteAsync(other, ContactFields.Text(tombstone, "uid"), cancellationToken);
                    var sources = tombstone["syncQuellen"] as JsonObject;
                    sources?.Remove(source);
                    if (sources is null || sources.Count == 0) dead.Remove(tombstone);
                    deleted++;
                }
                catch { errors++; break; }
            }

        string ContactName(JsonObject card) => string.Join('\u001f', new[] { "vorname", "nachname", "firma" }.Select(field => ContactFields.Text(card, field).ToUpperInvariant()));
        var identityIndex = new Dictionary<string, HashSet<JsonObject>>(StringComparer.Ordinal);
        void IndexCard(JsonObject card)
        {
            var name = ContactName(card);
            foreach (var key in ContactFields.StrongKeys(card, homeCountry).Select(key => "value:" + name + ":" + key)
                .Concat((card["kontaktAliase"]?["uids"] as JsonArray ?? []).Select(uid => "alias:" + uid?.GetValue<string>())))
            {
                if (!identityIndex.TryGetValue(key, out var cards)) identityIndex[key] = cards = [];
                cards.Add(card);
            }
        }
        foreach (var card in local.OfType<JsonObject>()) IndexCard(card);
        foreach (var other in remoteById.Values)
        {
            var incomingUid = ContactFields.Text(other.Data, "uid");
            if (unresolvedUids.Contains(incomingUid)) continue;
            var keys = ContactFields.StrongKeys(other.Data, homeCountry).Select(key => "value:" + ContactName(other.Data) + ":" + key)
                .Append("alias:" + incomingUid);
            var matches = keys.SelectMany(key => identityIndex.GetValueOrDefault(key) ?? []).Distinct().ToArray();
            if (matches.Length == 1 && ContactFields.NonConflicting(ContactFields.ConflictProjection(matches[0]), ContactFields.ConflictProjection(other.Data)))
            {
                var existing = matches[0];
                ContactFields.CopyRemoteFields(existing, ContactFields.MergeAdditions(existing, other.Data), source);
                ContactFields.RememberPhoto(existing, ContactFields.Text(other.Data, "foto"), "system");
                var aliases = existing["kontaktAliase"] as JsonObject ?? new JsonObject();
                var uids = aliases["uids"] as JsonArray ?? new JsonArray();
                if (incomingUid.Length > 0 && incomingUid != ContactFields.Text(existing, "uid") && !uids.Any(uid => uid?.GetValue<string>() == incomingUid)) uids.Add(incomingUid);
                aliases["uids"] = uids; existing["kontaktAliase"] = aliases;
                IndexCard(existing);
                continue;
            }
            if (matches.Length == 1)
            {
                var existing = matches[0];
                var mappingHolder = new JsonObject();
                ContactFields.SetSource(mappingHolder, source, other, remoteBaseline: true);
                var pending = existing["syncKonflikte"] as JsonObject ?? new JsonObject();
                pending[source] = new JsonObject { ["kontakt"] = other.Data.DeepClone(),
                    ["mapping"] = ContactFields.Source(mappingHolder, source)!.DeepClone() };
                existing["syncKonflikte"] = pending;
                conflicts++;
                continue;
            }
            var item = other.Data.DeepClone().AsObject();
            ContactFields.NormalizeEmailAddresses(item);
            item["id"] = Guid.NewGuid().ToString("N");
            if (ContactFields.Text(item, "uid").Length == 0)
                item["uid"] = $"mag-{Guid.NewGuid():N}@magnolie-organizer";
            item["geaendert"] = other.Modified;
            var importedRemote = other;
            if (!additiveOnly && (birthdayRepairs.Contains(other.Id) || remoteStore.CanWrite == true && ContactFields.NormalizeEmailAddresses(other.Data, apply: false)))
            {
                if (beforeMutation is not null) await beforeMutation();
                try { importedRemote = await remoteStore.UpdateAsync(other, ContactFields.Text(item, "uid"), item, cancellationToken); updated++; }
                catch { errors++; }
            }
            ContactFields.SetSource(item, source, importedRemote);
            local.Add(item); imported++;
            IndexCard(item);
        }

        return new ContactSyncResult(local, dead, new ContactSyncCounts(imported, exported, updated, deleted, errors, conflicts));
    }
}
