"""Query several sources at once, keep only hits passing the license policy, interleave them fairly."""
import asyncio

from ..licenses import allowed
from ..models import Hit
from ..net import NetError


def interleave(groups: list[list[Hit]]) -> list[Hit]:
    out, seen, i = [], set(), 0
    while any(i < len(g) for g in groups):
        for g in groups:
            if i < len(g) and g[i].media_url not in seen:
                seen.add(g[i].media_url)
                out.append(g[i])
        i += 1
    return out


async def fan_out(registry: dict, names: list[str], limit: int, gate: str | None, timeout: float = 25,
                  **kwargs) -> tuple[list[Hit], list[str]]:
    """registry: name -> async fn(n=..., **kwargs). gate: license policy, None = no gate (inspiration)."""
    unknown = [s for s in names if s not in registry]
    if unknown:
        raise ValueError(f"unknown sources {unknown}, available: {list(registry)}")
    if not names:
        return [], []
    per = max(4, -(-limit * 2 // len(names)))

    async def run(name):
        try:
            hits = await asyncio.wait_for(registry[name](n=per, **kwargs), timeout)
            return [h for h in hits if gate is None or allowed(h.license, gate)], None
        except (NetError, asyncio.TimeoutError, KeyError, TypeError, ValueError, IndexError) as e:
            return [], f"{name}: {type(e).__name__} {e}".strip()

    results = await asyncio.gather(*(run(n) for n in names))
    notes = [err for _, err in results if err]
    return interleave([hits for hits, _ in results])[:limit], notes
