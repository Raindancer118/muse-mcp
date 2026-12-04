from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .licenses import License

Kind = Literal["web", "pinterest", "free"]


@dataclass
class Hit:
    source: str
    title: str
    image_url: str
    thumb_url: str | None = None
    page_url: str | None = None
    width: int | None = None
    height: int | None = None
    creator: str | None = None
    license: License | None = None  # None = unknown, inspiration only
    kind: Kind = "web"
    extra: dict = field(default_factory=dict)
    id: str | None = None

    @property
    def preview_url(self) -> str:
        return self.thumb_url or self.image_url

    @property
    def size(self) -> str:
        return f"{self.width}×{self.height}" if self.width and self.height else "?"
