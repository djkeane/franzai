"""Singleton config loader – reads config/franz.cfg once at import time."""

from __future__ import annotations

import configparser
import pathlib

_CFG_PATH = pathlib.Path(__file__).parent.parent / "config" / "franz.cfg"

cfg = configparser.ConfigParser()
cfg.read(_CFG_PATH)
