"""Import the installed Organizer implementation without running its CLI."""

import importlib.machinery
import importlib.util
from pathlib import Path
import sys


def load_organizer(program="/usr/share/magnolie-organizer/python/magnolie-organizer"):
    path = Path(program).resolve(strict=True)
    sys.path.insert(0, str(path.parent))
    loader = importlib.machinery.SourceFileLoader("magnolie_installiert", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module
