using System.Globalization;
using System.Runtime.InteropServices;
using MagnolieOrganizer.Windows;

CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo("de-AT");
var visited = new List<string>();
Check("regional fallback", WindowsSpellChecker.SupportedLanguage("de", tag =>
{
    visited.Add(tag);
    return tag == "de";
}) == "de" && visited.SequenceEqual(new[] { "de-AT", "de-DE", "de" }));

ExpectProbe("accepted", 0, "READY language=de-AT word=Haus", (word, language) =>
{
    if (word != "Haus" || language != "de") throw new Exception("Unexpected probe input");
    return (true, [], "de-AT");
});
ExpectProbe("word rejected", 1, "ERROR language=de-DE word=Haus rejected", (_, _) => (false, [], "de-DE"));
ExpectProbe("unavailable", 2, "BLOCKED candidates=de-AT,de-DE,de", (_, language) =>
{
    WindowsSpellChecker.SupportedLanguage(language, tag => tag == "en-US");
    throw new Exception("English must not satisfy the German probe");
});
ExpectProbe("factory fault", 1, "ERROR", (_, language) =>
{
    WindowsSpellChecker.SupportedLanguage(language, _ => throw new COMException("factory fault"));
    throw new Exception("Expected factory fault");
});
ExpectProbe("matching message alone", 1, "ERROR", (_, _) =>
    throw new InvalidOperationException("No Windows dictionary is installed for this language."));

Check("S_FALSE/end", !WindowsSpellChecker.HasSpellingError(1, null));
Check("S_OK/error", WindowsSpellChecker.HasSpellingError(0, new object()));
foreach (var (name, hresult, value) in new (string, int, object?)[]
{
    ("E_FAIL", unchecked((int)0x80004005), null), ("S_OK/null", 0, null),
    ("S_FALSE/object", 1, new object()), ("unexpected success", 9, null)
})
{
    ExpectProbe(name, 1, "ERROR", (_, _) =>
        (!WindowsSpellChecker.HasSpellingError(hresult, value), [], "de-DE"));
}

static void ExpectProbe(string name, int expectedExit, string prefix,
    Func<string, string, (bool Correct, string[] Suggestions, string LanguageTag)> check)
{
    using var output = new StringWriter();
    using var diagnostics = new StringWriter();
    var code = WindowsSpellChecker.ProbeGermanDictionary(check, output, diagnostics);
    var (reported, silent) = expectedExit == 0 ? (output, diagnostics) : (diagnostics, output);
    Check(name, code == expectedExit && reported.ToString().StartsWith(prefix, StringComparison.Ordinal) &&
        silent.ToString() == string.Empty);
}

static void Check(string name, bool success)
{
    if (!success) throw new Exception($"Failed: {name}");
    Console.WriteLine($"PASS fixture: {name}");
}
