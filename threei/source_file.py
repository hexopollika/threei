"""File revision binding shared by readers and diagnostic consumers."""
from pathlib import Path


def file_stamp(path: str) -> tuple[int, int] | None:
    try:
        value = Path(path).stat()
        return value.st_mtime_ns, value.st_size
    except OSError:
        return None
