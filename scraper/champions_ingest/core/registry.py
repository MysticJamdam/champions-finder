"""Source discovery.

Every `Source` subclass defined under `champions_ingest.sources` is picked up
automatically, so adding a source is genuinely one file with no wiring.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil

from ..sources.base import HttpSource, Source


def discover() -> dict[str, type[Source]]:
    from .. import sources

    found: dict[str, type[Source]] = {}
    for mod in pkgutil.iter_modules(sources.__path__):
        if mod.name == "base":
            continue
        module = importlib.import_module(f"{sources.__name__}.{mod.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, Source)
                and obj not in (Source, HttpSource)
                and obj.__module__ == module.__name__
                and getattr(obj, "key", None)
            ):
                found[obj.key] = obj
    return found
