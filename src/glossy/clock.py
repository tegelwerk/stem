"""Server clocks.

The API reads time only through a ``Clock``, so tests and toys can swap in a
``MockClock`` that misbehaves on purpose: a fixed offset, a drifting rate,
random jitter, and an artificial response delay.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field


class Clock:
    """Wall clock in UTC milliseconds."""

    def now_ms(self) -> float:
        return time.time() * 1000.0

    async def response_delay(self) -> None:
        """Hook for delaying a clock response; real clocks do nothing."""
        return None


SystemClock = Clock


@dataclass
class MockClock(Clock):
    """A clock with controllable faults.

    offset_ms  constant error added to true time
    drift_ppm  rate error in parts per million, accumulated from ``start``
    jitter_ms  standard deviation of Gaussian noise added to each reading
    delay_ms   artificial delay before a clock response is sent (half before,
               half after reading, so it looks like network latency)
    base       function returning true time in ms (replace for fully virtual time)
    """

    offset_ms: float = 0.0
    drift_ppm: float = 0.0
    jitter_ms: float = 0.0
    delay_ms: float = 0.0
    seed: int | None = None
    base: object = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._start = self._true_now()

    def _true_now(self) -> float:
        if callable(self.base):
            return float(self.base())
        return time.time() * 1000.0

    def now_ms(self) -> float:
        t = self._true_now()
        drift = (t - self._start) * self.drift_ppm * 1e-6
        jitter = self._rng.gauss(0.0, self.jitter_ms) if self.jitter_ms > 0 else 0.0
        return t + self.offset_ms + drift + jitter

    async def response_delay(self) -> None:
        if self.delay_ms > 0:
            await asyncio.sleep(self.delay_ms / 2000.0)

    def configure(self, **kwargs: float) -> None:
        for key in ("offset_ms", "drift_ppm", "jitter_ms", "delay_ms"):
            if key in kwargs and kwargs[key] is not None:
                setattr(self, key, float(kwargs[key]))
        if "drift_ppm" in kwargs:
            self._start = self._true_now()

    def state(self) -> dict[str, float]:
        return {
            "offset_ms": self.offset_ms,
            "drift_ppm": self.drift_ppm,
            "jitter_ms": self.jitter_ms,
            "delay_ms": self.delay_ms,
        }

    @classmethod
    def from_spec(cls, spec: str, seed: int | None = None) -> MockClock:
        """Build from 'offset_ms=250,drift_ppm=100,jitter_ms=5,delay_ms=20'."""
        values: dict[str, float] = {}
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            key, _, val = part.partition("=")
            key = key.strip()
            if key not in {"offset_ms", "drift_ppm", "jitter_ms", "delay_ms"}:
                raise ValueError(f"unknown mock clock field: {key!r}")
            values[key] = float(val)
        return cls(seed=seed, **values)
