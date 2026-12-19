# Author: Vito Foderà
# Created: 2026-10-22

"""YAML settings loaded into dataclasses and validated.

See ``schema.py`` for the sections, ``loader.py`` for their conversion and
``yaml_file.py`` for the reading of the file.
"""

from .loader import load_settings, settings_from_dict, validate
from .schema import Settings, SettingsError

__all__ = ['Settings', 'SettingsError', 'load_settings', 'settings_from_dict', 'validate']
