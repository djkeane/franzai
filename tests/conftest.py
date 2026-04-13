"""pytest konfiguráció – projekt gyökér hozzáadása a sys.path-hoz."""

from __future__ import annotations

import pathlib
import sys

# Biztosítja, hogy a src csomag importálható legyen PYTHONPATH beállítás nélkül is
_PROJECT_ROOT = pathlib.Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
