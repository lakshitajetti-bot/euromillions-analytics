"""Deterministic, seedable PRNG (mulberry32) with bit-identical JavaScript twin.

The website's in-browser generator (site/js/engine.js) uses the same algorithm,
so a given seed produces exactly the same combinations in Python and in the
browser. Tests check this parity.
"""
from __future__ import annotations

import hashlib

M32 = 0xFFFFFFFF


def _imul(a: int, b: int) -> int:
    return (a * b) & M32


def seed_from(*parts) -> int:
    """Stable 32-bit seed from arbitrary labelled parts (FNV-1a, same in JS)."""
    h = 0x811C9DC5
    for ch in "|".join(str(p) for p in parts).encode("utf-8"):
        h ^= ch
        h = _imul(h, 0x01000193)
    return h


class Rng:
    def __init__(self, seed: int):
        self.state = seed & M32

    def random(self) -> float:
        self.state = (self.state + 0x6D2B79F5) & M32
        t = self.state
        t = _imul(t ^ (t >> 15), t | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & M32
        t &= M32
        return ((t ^ (t >> 14)) & M32) / 4294967296.0

    def randint(self, lo: int, hi: int) -> int:
        """Uniform integer in [lo, hi]."""
        return lo + int(self.random() * (hi - lo + 1))

    def sample(self, population: list[int], k: int) -> list[int]:
        """k distinct items, uniformly (partial Fisher-Yates)."""
        pool = list(population)
        out = []
        for i in range(k):
            j = i + int(self.random() * (len(pool) - i))
            pool[i], pool[j] = pool[j], pool[i]
            out.append(pool[i])
        return out

    def weighted_sample(self, items: list[int], weights: list[float], k: int) -> list[int]:
        """k distinct items, sequentially drawn proportional to weight."""
        items, weights = list(items), [max(0.0, float(w)) for w in weights]
        out = []
        for _ in range(k):
            total = 0.0
            for w in weights:
                total += w
            if total <= 0:
                idx = int(self.random() * len(items))
            else:
                r = self.random() * total
                acc = 0.0
                idx = len(items) - 1
                for i, w in enumerate(weights):
                    acc += w
                    if r < acc:
                        idx = i
                        break
            out.append(items.pop(idx))
            weights.pop(idx)
        return out


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
