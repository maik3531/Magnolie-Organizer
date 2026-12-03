"""Verify the bundled spelling runtime with the AppDir's own Python."""

from pathlib import Path
import sys


def main(appdir):
    import enchant

    lib = appdir / "usr/lib"
    if not Path(enchant.__file__).resolve().is_relative_to(lib / "python3/dist-packages"):
        raise RuntimeError("The spelling binding is not part of the AppDir")
    broker = enchant.Broker()
    providers = {provider.name: Path(provider.file).resolve() for provider in broker.describe()}
    expected = {name: lib / "enchant-2" / f"enchant_{name}.so"
                for name in ("aspell", "hspell", "hunspell")}
    if providers != expected:
        raise RuntimeError(f"Unexpected spelling providers: {providers}")
    pairs = (("en_US", "dictionary", "dictionarry"),
             ("de_DE", "Schmetterling", "Schmetterlingg"))
    for locale, correct, wrong in pairs:
        dictionary = broker.request_dict(locale)
        if (dictionary.provider.name != "hunspell" or not dictionary.check(correct)
                or dictionary.check(wrong) or correct not in dictionary.suggest(wrong)):
            raise RuntimeError(f"Bundled spelling failed for {locale}")
    required = {lib / "libenchant-2.so.2", lib / "libaspell.so.15",
                lib / "libhunspell-1.7.so.0", *expected.values()}
    mapped = {Path(path) for line in Path("/proc/self/maps").read_text().splitlines()
              if (path := line.split(maxsplit=5)[-1]).startswith("/")}
    if not required <= mapped:
        raise RuntimeError(f"Spelling libraries missing from the AppDir mappings: {required - mapped}")
    print("AppDir: private Enchant providers and German/English Hunspell passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
