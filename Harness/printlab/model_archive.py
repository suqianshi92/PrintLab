"""Content-addressed copies of downloaded originals; never remove the source."""
from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

from . import core

MODEL_TYPES = {'.3mf', '.stl', '.step', '.stp', '.gcode', '.amf'}


def _linked(path):
    try:
        attributes = getattr(path.lstat(), 'st_file_attributes', 0)
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(attributes & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0))


def _destination(base, relative):
    lexical = base / relative
    for item in (lexical, *lexical.parents):
        if (item == base or item.is_relative_to(base)) and _linked(item):
            raise core.WorkflowError('Linked archive destinations are not allowed')
    return core.safe_path(base, relative, require_file=False)


def category(path):
    if path.name.lower().endswith('.gcode.3mf') or path.suffix.lower() == '.gcode':
        return 'Sliced'
    if path.suffix.lower() in MODEL_TYPES:
        return 'Models'
    if path.suffix.lower() == '.zip':
        try:
            with zipfile.ZipFile(path) as archive:
                if any(Path(name).suffix.lower() in MODEL_TYPES for name in archive.namelist()):
                    return 'Bundles'
        except zipfile.BadZipFile:
            pass
    return None


def archive_downloads(source=None):
    source = Path(source if source is not None else Path.home() / 'Downloads').expanduser()
    if _linked(source) or not source.is_dir():
        raise core.WorkflowError('Download source must be an existing non-linked directory')
    source = source.resolve()
    target = _destination(core.ROOT, 'Library/References/DownloadedModels')
    with core.lock('downloaded-models'):
        target.mkdir(parents=True, exist_ok=True)
        index = _destination(target, 'index.json')
        records = core.read_json(index, {})
        if not isinstance(records, dict):
            raise core.WorkflowError('Model archive index is invalid')
        # Validate stored paths even when no newly scanned file matches them.
        for key, record in records.items():
            if (not re.fullmatch('[0-9a-f]{64}', key) or not isinstance(record, dict)
                    or not isinstance(record.get('file'), str)):
                raise core.WorkflowError('Model archive entry is invalid')
            _destination(target, record['file'])
        found = added = skipped_links = 0
        for directory, dirs, names in os.walk(source, followlinks=False):
            parent = Path(directory)
            for name in list(dirs):
                folder = parent / name
                if _linked(folder) or folder.resolve() == target:
                    dirs.remove(name)
                    skipped_links += int(_linked(folder))
            for name in sorted(names):
                path = parent / name
                if _linked(path):
                    skipped_links += 1
                    continue
                if not path.is_file():
                    continue
                kind = category(path)
                if kind is None:
                    continue
                found += 1
                sha = core.digest(path)
                record = dict(records.get(sha, {}))
                relative = record.get('file', (Path(kind) / sha / path.name).as_posix())
                dest = _destination(target, relative)
                if not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    fd, temp_name = tempfile.mkstemp(dir=dest.parent, prefix='.copy-')
                    os.close(fd)
                    temp = Path(temp_name)
                    try:
                        shutil.copy2(path, temp)
                        if core.digest(temp) != sha or core.digest(path) != sha:
                            raise core.WorkflowError('Download changed while being archived')
                        os.replace(temp, dest)
                    finally:
                        temp.unlink(missing_ok=True)
                    added += 1
                if not dest.is_file() or core.digest(dest) != sha:
                    raise core.WorkflowError('Archived original checksum mismatch')
                previous = record.get('downloads', [])
                if not isinstance(previous, list) or not all(isinstance(item, str) for item in previous):
                    raise core.WorkflowError('Archive source-name history is invalid')
                record.update(file=relative, downloads=sorted(set(previous) | {path.relative_to(source).as_posix()}))
                records[sha] = record
        core.write_json(index, records)
    return {'matched': found, 'added': added, 'unique': len(records), 'skipped_links': skipped_links,
            'index': str(index), 'originals_preserved': True, 'print_authorized': False}


def archive(source=None):
    """CLI entry point; retains the descriptive function for existing callers."""
    return archive_downloads(source)
