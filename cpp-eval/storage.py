"""Bounded-memory input access and exact, collision-keyed deduplication indexes."""
from contextlib import contextmanager
import mmap
from pathlib import Path
import sqlite3
import struct


@contextmanager
def mapped_input(path):
    with Path(path).open("rb") as stream:
        if Path(path).stat().st_size:
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                yield data
        else:
            yield b""


def lengths_from_file(path):
    with Path(path).open("rb") as stream:
        while block := stream.read(8*8192):
            if len(block) % 8:
                raise RuntimeError("Truncated uint64 length stream")
            for value, in struct.iter_unpack("<Q", block):
                yield value


class ExactIndex:
    """Exact SHA-256/length keys; SQLite is an untimed quality-stage option."""
    def __init__(self, backend="memory", max_entries=1000000, path=None, max_bytes=0):
        if backend not in ("memory", "sqlite") or max_entries < 0 or max_bytes < 0:
            raise ValueError("Invalid exact-index settings")
        if backend == "memory" and not max_entries:
            raise ValueError("An in-memory index requires an explicit entry cap")
        self.backend, self.max_entries, self.max_bytes = backend, max_entries, max_bytes
        self.count, self.operations = 0, 0
        self.keys, self.connection = set(), None
        self.path = Path(path) if path else None
        if backend == "sqlite":
            if self.path is None or self.path.exists():
                raise ValueError("SQLite index needs a new output path")
            self.connection = sqlite3.connect(self.path)
            self.connection.execute("PRAGMA cache_size=-2048")
            self.connection.execute("CREATE TABLE chunks (digest BLOB NOT NULL, size INTEGER NOT NULL, PRIMARY KEY(digest,size)) WITHOUT ROWID")

    def add(self, digest, size):
        key = (bytes.fromhex(digest), size)
        self.operations += 1
        if self.connection is None:
            if key in self.keys:
                return False
            if self.max_entries and self.count >= self.max_entries:
                raise RuntimeError("Exact dedup index cap exceeded")
            self.keys.add(key)
        else:
            cursor = self.connection.execute("INSERT OR IGNORE INTO chunks VALUES (?,?)", key)
            if not cursor.rowcount:
                return False
            if self.max_entries and self.count >= self.max_entries:
                raise RuntimeError("Exact dedup index cap exceeded")
            if self.count % 4096 == 0:
                self.connection.commit()
                pages = self.connection.execute("PRAGMA page_count").fetchone()[0]
                page_size = self.connection.execute("PRAGMA page_size").fetchone()[0]
                if self.max_bytes and pages*page_size > self.max_bytes:
                    raise RuntimeError("SQLite dedup index byte cap exceeded")
        self.count += 1
        return True

    def __len__(self):
        return self.count

    def close(self):
        if self.connection is not None:
            try:
                self.connection.commit()
                pages = self.connection.execute("PRAGMA page_count").fetchone()[0]
                page_size = self.connection.execute("PRAGMA page_size").fetchone()[0]
                if self.max_bytes and pages*page_size > self.max_bytes:
                    raise RuntimeError("SQLite dedup index byte cap exceeded")
            finally:
                self.connection.close()
                self.connection = None
        self.keys.clear()
