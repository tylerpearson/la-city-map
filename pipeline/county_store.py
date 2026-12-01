"""Read-only access to an LA-style roll and shape store (the LA adapter's, counties/la/config.STORE, written
by counties/la/fetch.py).

Both tables hold zlib-compressed JSON keyed by AIN. Rows are streamed one at a time, so
callers decide what to keep in memory.
"""
import json
import sqlite3
import zlib


class Store:
    def __init__(self, path):
        # Read-only, so a build can run while fetch.py is still writing.
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)

    def roll(self):
        """Yield each roll row as a dict of fetch.ROLL_FIELDS."""
        for (blob,) in self.db.execute("SELECT data FROM roll"):
            yield json.loads(zlib.decompress(blob))

    def shapes(self):
        """Yield (ain, geometry JSON text) without parsing the geometry."""
        for ain, blob in self.db.execute("SELECT ain, data FROM shapes"):
            yield ain, zlib.decompress(blob).decode()

    def close(self):
        self.db.close()
