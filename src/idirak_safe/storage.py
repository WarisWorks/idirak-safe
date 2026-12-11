"""Small local-file helpers with safe defaults."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile


def _sync_directory(directory: Path) -> None:
    """Best-effort flush of a directory entry; unsupported on some platforms."""

    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _publish_without_replacing(temporary: Path, target: Path) -> None:
    """Move a finished temporary file to ``target`` only if it does not exist.

    A hard link is the only portable operation that both publishes a complete
    file and refuses to replace an existing one in a single step. Where the
    filesystem cannot create hard links, such as FAT or exFAT removable media,
    no equally safe fallback exists: reserving the name and then renaming over
    it leaves a window in which another writer's file could be replaced or
    deleted, and writing directly into the reserved name can leave a partial
    transcript after a crash. The write is therefore refused instead.
    """

    exists_message = f"output already exists: {target}; pass --force to replace it"
    try:
        os.link(temporary, target)
    except FileExistsError as error:
        raise FileExistsError(exists_message) from error
    except OSError as error:
        if os.path.lexists(target):
            raise FileExistsError(exists_message) from error
        raise OSError(
            "this output filesystem does not support creating a new file without "
            "a risk of replacing another file; write to a different filesystem, "
            "or pass --force to accept atomic replacement of the output path"
        ) from error


def atomic_write_text(
    path: str | Path,
    content: str,
    *,
    overwrite: bool = False,
) -> None:
    """Atomically write UTF-8 text in an existing local directory.

    New files inherit the private permissions of ``mkstemp``. Existing files
    are never replaced unless ``overwrite`` is explicitly enabled. The complete
    content is flushed to a same-directory temporary file first, so a failure
    never leaves a partial transcript at ``path``.
    """

    target = Path(path)
    parent = target.parent
    if not parent.is_dir():
        raise FileNotFoundError(f"output directory does not exist: {parent}")
    if target.is_dir():
        raise IsADirectoryError(f"output path is a directory: {target}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

        if overwrite:
            os.replace(temporary, target)
        else:
            _publish_without_replacing(temporary, target)
        _sync_directory(parent)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
