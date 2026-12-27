using System.Globalization;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;

namespace MagnolieOrganizer.Windows;

internal sealed class WindowsDictionaryMissingException(string message) : InvalidOperationException(message) { }

internal static class WindowsSpellChecker
{
    internal static (bool Correct, string[] Suggestions, string LanguageTag) Check(string word, string language)
    {
        var checker = Create(language, out var languageTag);
        object? errors = null;
        object? suggestions = null;
        object? error = null;
        try
        {
            RequireSuccess(checker.Check(word, out var errorEnumerator));
            errors = errorEnumerator;
            var result = errorEnumerator.Next(out error);
            if (!HasSpellingError(result, error)) return (true, Array.Empty<string>(), languageTag);
            Throw(checker.Suggest(word, out var suggestionEnumerator));
            suggestions = suggestionEnumerator;
            var values = new List<string>();
            var buffer = new string[1];
            while (values.Count < 8 && suggestionEnumerator.Next(1, buffer, nint.Zero) == 0)
                if (!string.IsNullOrWhiteSpace(buffer[0]) && !buffer[0].Equals(word, StringComparison.Ordinal) && !values.Contains(buffer[0], StringComparer.Ordinal))
                    values.Add(buffer[0]);
            return (false, values.ToArray(), languageTag);
        }
        finally
        {
            Release(suggestions); Release(error); Release(errors); Release(checker);
        }
    }

    internal static bool HasSpellingError(int result, object? error)
    {
        if (result == 1 && error is null) return false; // S_FALSE: enumeration exhausted.
        RequireSuccess(result);
        if (error is null) throw new InvalidOperationException("IEnumSpellingError.Next returned S_OK without an error object.");
        return true;
    }

    internal static int ProbeGermanDictionary(
        Func<string, string, (bool Correct, string[] Suggestions, string LanguageTag)> check,
        TextWriter output, TextWriter diagnostics)
    {
        try
        {
            var result = check("Haus", "de");
            if (!result.Correct)
            {
                diagnostics.WriteLine($"ERROR language={result.LanguageTag} word=Haus rejected");
                return 1;
            }
            output.WriteLine($"READY language={result.LanguageTag} word=Haus");
            return 0;
        }
        catch (WindowsDictionaryMissingException error)
        {
            diagnostics.WriteLine($"BLOCKED candidates={string.Join(",", LanguageCandidates("de").Distinct())} {error.Message}");
            return 2;
        }
        catch (Exception error)
        {
            diagnostics.WriteLine($"ERROR language=de word=Haus {error.GetType().Name} (0x{error.HResult:X8}): {error.Message}");
            return 1;
        }
    }

    internal static void Add(string word, string language)
    {
        var checker = Create(language, out _);
        try { Throw(checker.Add(word)); }
        finally { Release(checker); }
    }

    private static ISpellChecker Create(string language, out string languageTag)
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException(T("Windows spell checking is available only on Windows."));
        var factory = (ISpellCheckerFactory)(object)new SpellCheckerFactoryCom();
        try
        {
            languageTag = SupportedLanguage(language, candidate =>
            {
                RequireSuccess(factory.IsSupported(candidate, out var supported));
                return supported;
            });
            RequireSuccess(factory.CreateSpellChecker(languageTag, out var checker));
            return checker;
        }
        finally { Release(factory); }
    }

    private static IEnumerable<string> LanguageCandidates(string language)
    {
        var basis = language.Equals("de", StringComparison.OrdinalIgnoreCase) ? "de" : "en";
        var current = CultureInfo.CurrentUICulture.Name;
        if (current.StartsWith(basis + "-", StringComparison.OrdinalIgnoreCase)) yield return current;
        yield return basis == "de" ? "de-DE" : "en-US";
        yield return basis;
    }

    // The same language selection boundary is testable without creating COM objects.
    internal static string SupportedLanguage(string language, Func<string, bool> isSupported)
    {
        foreach (var candidate in LanguageCandidates(language).Distinct(StringComparer.OrdinalIgnoreCase))
            if (isSupported(candidate)) return candidate;
        throw new WindowsDictionaryMissingException(T("No Windows dictionary is installed for this language."));
    }

    private static string T(string message) => NativeLocalization.Gettext(message);

    private static void RequireSuccess(int result)
    {
        Throw(result);
        if (result != 0) throw new InvalidOperationException($"Unexpected Windows spell checker HRESULT 0x{result:X8}.");
    }

    private static void Throw(int result) { if (result < 0) Marshal.ThrowExceptionForHR(result); }
    private static void Release(object? value) { if (OperatingSystem.IsWindows() && value is not null && Marshal.IsComObject(value)) Marshal.FinalReleaseComObject(value); }

    [ComImport, Guid("7AB36653-1796-484B-BDFA-E74F1DB7C1DC")]
    private sealed class SpellCheckerFactoryCom { }

    [ComImport, Guid("8E018A9D-2415-4677-BF08-794EA61F94BB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface ISpellCheckerFactory
    {
        [PreserveSig] int get_SupportedLanguages(out IEnumString value);
        [PreserveSig] int IsSupported([MarshalAs(UnmanagedType.LPWStr)] string languageTag, [MarshalAs(UnmanagedType.Bool)] out bool value);
        [PreserveSig] int CreateSpellChecker([MarshalAs(UnmanagedType.LPWStr)] string languageTag, out ISpellChecker value);
    }

    [ComImport, Guid("B6FD0B71-E2BC-4653-8D05-F197E412770B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface ISpellChecker
    {
        [PreserveSig] int get_LanguageTag([MarshalAs(UnmanagedType.LPWStr)] out string value);
        [PreserveSig] int Check([MarshalAs(UnmanagedType.LPWStr)] string text, out IEnumSpellingError value);
        [PreserveSig] int Suggest([MarshalAs(UnmanagedType.LPWStr)] string word, out IEnumString value);
        [PreserveSig] int Add([MarshalAs(UnmanagedType.LPWStr)] string word);
    }

    [ComImport, Guid("803E3BD4-2828-4410-8290-418D1D73C762"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IEnumSpellingError
    {
        [PreserveSig] int Next([MarshalAs(UnmanagedType.Interface)] out object? value);
    }
}
