from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .licenses import License

Kind = Literal["web", "pinterest", "free", "music-ref", "audio", "score"]


@dataclass
class Hit:
    source: str
    title: str
    media_url: str
    thumb_url: str | None = None
    page_url: str | None = None
    width: int | None = None
    height: int | None = None
    creator: str | None = None
    duration: float | None = None  # seconds, audio only
    license: License | None = None  # None = unknown, inspiration only
    kind: Kind = "web"
    extra: dict = field(default_factory=dict)
    id: str | None = None

    @property
    def preview_url(self) -> str:
        return self.thumb_url or self.media_url

    @property
    def size(self) -> str:
        if self.duration:
            m, sec = divmod(round(self.duration), 60)
            return f"{m}:{sec:02d}"
        return f"{self.width}×{self.height}" if self.width and self.height else "?"
