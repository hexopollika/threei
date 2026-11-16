"""Read-only diagnostic availability shared with consumer panels."""
from dataclasses import dataclass
from typing import Literal


STALE_REASON = 'Source or settings changed; run diagnostics again.'


@dataclass(frozen=True, slots=True)
class readiness_t:
    status: Literal['Available', 'Missing', 'Stale']
    reason: str
