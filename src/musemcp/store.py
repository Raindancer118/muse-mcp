from collections import OrderedDict
from threading import Lock

from .models import Hit

_PREFIX = {"web": "w", "pinterest": "p", "free": "f", "music-ref": "m", "audio": "a", "score": "s"}


class Store:
    """Short ids (w12, p3, f40) for hits so the model can refer back to them. Shared by all sessions of one
    server process; ids are never reused, old ones fall out LRU."""

    def __init__(self, cap: int = 5000):
        self.cap = cap
        self._hits: OrderedDict[str, Hit] = OrderedDict()
        self._by_url: dict[str, str] = {}
        self._n = 0
        self._lock = Lock()

    def add(self, hit: Hit) -> str:
        with self._lock:
            if (known := self._by_url.get(hit.media_url)) and known in self._hits:
                hit.id = known
                self._hits[known] = hit  # newest metadata wins
                self._hits.move_to_end(known)
                return known
            self._n += 1
            hit.id = f"{_PREFIX.get(hit.kind, 'x')}{self._n}"
            self._hits[hit.id] = hit
            self._by_url[hit.media_url] = hit.id
            while len(self._hits) > self.cap:
                old_id, old = self._hits.popitem(last=False)
                self._by_url.pop(old.media_url, None)
            return hit.id

    def get(self, hid: str) -> Hit | None:
        with self._lock:
            h = self._hits.get(hid.strip())
            if h:
                self._hits.move_to_end(h.id)
            return h
