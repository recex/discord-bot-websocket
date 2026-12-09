"""Exponential backoff com jitter."""
from __future__ import annotations

import random


class ExponentialBackoff:
    """delay = min(maximum, base * factor**tentativa), com "equal jitter".

    Com jitter, o valor fica em [teto/2, teto], evitando que muitos clientes
    reconectem ao mesmo tempo sem cair perto de zero.
    """

    def __init__(
        self,
        base: float = 1.0,
        maximum: float = 60.0,
        factor: float = 2.0,
        jitter: bool = True,
        rng: random.Random | None = None,
    ) -> None:
        if base <= 0 or maximum < base or factor < 1:
            raise ValueError("Parâmetros de backoff inválidos")
        self.base = base
        self.maximum = maximum
        self.factor = factor
        self.jitter = jitter
        self._rng = rng or random.Random()
        self._attempt = 0

    @property
    def attempt(self) -> int:
        return self._attempt

    def next_delay(self) -> float:
        exponent = min(self._attempt, 64)  # evita OverflowError
        ceiling = min(self.maximum, self.base * (self.factor**exponent))
        self._attempt += 1
        if not self.jitter:
            return ceiling
        return ceiling / 2 + self._rng.uniform(0, ceiling / 2)

    def reset(self) -> None:
        self._attempt = 0