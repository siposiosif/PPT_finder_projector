"""Bounded cache of serialized local results. No deck bodies are retained here."""
from collections import OrderedDict
import json
import threading

from app.core.config import search_roots


class SongSearch:
    MAX_BYTES = 2 * 1024 * 1024
    MAX_ENTRIES = 64

    def __init__(self, indexer):
        self.indexer = indexer
        self._lock = threading.Lock()
        self._entries = OrderedDict()
        self._size = 0

    def response(self, query):
        with self.indexer.lock:
            generation = self.indexer.generation
        roots = search_roots(generation)
        key = generation, roots, query
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return self._entries[key]

        results, numeric = self.indexer.search(query, limit=100)
        # Only return cached metadata within the configured directory boundaries.
        # Opening, revealing or previewing a deck always validates its live path.
        with self.indexer.lock:
            allowed = [r for r in results if self.indexer.resolved_paths.get(r["path"], "").startswith(roots)]
            current = self.indexer.generation
        payload = json.dumps({"results": allowed, "is_numeric": numeric},
                             ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if current == generation and len(payload) <= self.MAX_BYTES:
            with self._lock:
                if key not in self._entries:
                    self._entries[key] = payload
                    self._size += len(payload)
                    while len(self._entries) > self.MAX_ENTRIES or self._size > self.MAX_BYTES:
                        self._size -= len(self._entries.popitem(last=False)[1])
        return payload
