"""Explicit registrations for the model-free office extension tools."""
import importlib
from collections.abc import Mapping

from .core.office_specs import MODULE_MAP, TOOL_SPECS as SPECS


def _owner(mode):
    return importlib.import_module(f".core.{MODULE_MAP[mode]}", __package__)


class _OfficeGuides(Mapping):
    def __getitem__(self, mode):
        return _owner(mode).GUIDES[mode]

    def __contains__(self, mode):
        return mode in SPECS

    def __iter__(self):
        return iter(SPECS)

    def __len__(self):
        return len(SPECS)


GUIDES = _OfficeGuides()


def run(mode, sources, folder, options, progress=None, cancel=None):
    return _owner(mode).run(mode, sources, folder, options, progress, cancel)


def validate(mode, options, sources=None):
    return _owner(mode).validate(mode, options, sources)


def build_example(mode, folder):
    return _owner(mode).build_example(mode, folder)
