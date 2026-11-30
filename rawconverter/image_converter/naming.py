"""Output path construction. Originals are never touched."""
from __future__ import annotations

import os

from ..formats import output_extension
from .output_settings import (
    OutputSettings,
    STRUCTURE_BY_FORMAT,
    STRUCTURE_MIRROR,
)


def target_directory(source: str, settings: OutputSettings,
                     common_root: str | None = None) -> str:
    """Folder the converted file belongs in."""
    base = settings.output_dir or os.path.dirname(os.path.abspath(source))
    if settings.structure == STRUCTURE_BY_FORMAT:
        return os.path.join(base, settings.format.upper())
    if settings.structure == STRUCTURE_MIRROR:
        source_dir = os.path.dirname(os.path.abspath(source))
        if common_root:
            root = os.path.abspath(common_root)
            try:
                relative = os.path.relpath(source_dir, root)
            except ValueError:
                relative = ""
            if relative and not relative.startswith(".."):
                return os.path.join(base, relative)
        return base
    return base


def build_name(source: str, settings: OutputSettings) -> str:
    """File name with prefix, suffix and the target extension."""
    stem = os.path.splitext(os.path.basename(source))[0]
    name = f"{settings.prefix}{stem}{settings.suffix}"
    name = "".join(c for c in name if c not in '<>:"/\\|?*').strip() or stem
    return name + output_extension(settings.format)


def unique_path(path: str, taken: set[str] | None = None) -> str:
    """Append ``_1``, ``_2`` ... until the path is free. Never overwrites."""
    reserved = {p.lower() for p in (taken or set())}
    if not os.path.exists(path) and path.lower() not in reserved:
        return path
    stem, extension = os.path.splitext(path)
    index = 1
    while True:
        candidate = f"{stem}_{index}{extension}"
        if not os.path.exists(candidate) and candidate.lower() not in reserved:
            return candidate
        index += 1


def resolve_output_path(source: str, settings: OutputSettings,
                        common_root: str | None = None,
                        taken: set[str] | None = None) -> str:
    """Full destination path, guaranteed not to be the source file."""
    directory = target_directory(source, settings, common_root)
    path = os.path.join(directory, build_name(source, settings))
    if os.path.abspath(path).lower() == os.path.abspath(source).lower():
        stem, extension = os.path.splitext(path)
        path = f"{stem}_converted{extension}"
    if settings.overwrite:
        return path
    return unique_path(path, taken)


def common_root_of(paths) -> str | None:
    """Deepest folder shared by every source file, for mirrored output."""
    directories = [os.path.dirname(os.path.abspath(p)) for p in paths]
    if not directories:
        return None
    try:
        return os.path.commonpath(directories)
    except ValueError:
        return None
