namespace MagnolieOrganizer.Windows;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 0)
        {
            Console.WriteLine("ERROR DictionaryPreflight takes no arguments.");
            return 1;
        }
        return WindowsSpellChecker.ProbeGermanDictionary(WindowsSpellChecker.Check, Console.Out, Console.Out);
    }
}

// The standalone probe needs no application profile or translation catalog.
internal static class NativeLocalization
{
    internal static string Gettext(string message) => message;
}
