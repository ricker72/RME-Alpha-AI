"""Core utils — parity con threads.h, mt_rand, object_pool, con_vector, enums/const.

Sin hilos falsos: wrappers honestos y deterministas para tests.
"""
from __future__ import annotations

import random
from typing import Generic, Iterable, TypeVar

UPSTREAM = "source/threads.h, source/mt_rand.cpp/h, source/object_pool.cpp/h, source/con_vector.h, source/enums.h, source/const.h"

T = TypeVar("T")


class MtRand:
    """Generador determinista (paridad mt_rand). Seed fijo => secuencia repetible."""

    def __init__(self, seed: int = 0) -> None:
        self._rng = random.Random(int(seed))

    def randint(self, low: int, high: int) -> int:
        return self._rng.randint(int(low), int(high))


class ObjectPool(Generic[T]):
    """Pool simple (paridad object_pool): reutiliza objetos via factory."""

    def __init__(self, factory) -> None:
        self._factory = factory
        self._free: list[T] = []

    def acquire(self) -> T:
        if self._free:
            return self._free.pop()
        return self._factory()

    def release(self, obj: T) -> None:
        self._free.append(obj)

    def free_count(self) -> int:
        return len(self._free)


class ConVector(list):
    """Vector con notificacion minima (paridad con_vector.h)."""

    UPSTREAM = "source/con_vector.h"
