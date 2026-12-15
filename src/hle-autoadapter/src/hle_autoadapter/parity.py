"""The parity subset: a stratified random sample of HLE questions with a fixed seed.

Strata are the 32 cells category (8) x answer type (exactMatch, multipleChoice) x
image (yes, no). Each cell gets questions in proportion to its size and at least
one, so every category and every prompt and scoring path is in the set. Inside a
cell, the questions are drawn with a fixed seed from the questions sorted by id,
so the same data always gives the same subset.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

PARITY_SIZE = 249
PARITY_SEED = 20261211


def allocate(sizes: dict, total: int) -> dict:
    """Proportional allocation with at least one per non-empty stratum (largest remainder)."""
    grand = sum(sizes.values())
    quota = {k: total * v / grand for k, v in sizes.items()}
    alloc = {k: min(sizes[k], max(1, math.floor(q))) for k, q in quota.items()}
    while sum(alloc.values()) < total:
        k = max((k for k in alloc if alloc[k] < sizes[k]), key=lambda k: (quota[k] - alloc[k], sizes[k], k))
        alloc[k] += 1
    while sum(alloc.values()) > total:
        k = min((k for k in alloc if alloc[k] > 1), key=lambda k: (quota[k] - alloc[k], -sizes[k], k))
        alloc[k] -= 1
    return alloc


def parity_ids(df: pd.DataFrame, size: int = PARITY_SIZE, seed: int = PARITY_SEED) -> list[str]:
    if size >= len(df):
        return sorted(df["id"])
    df = df.sort_values("id").reset_index(drop=True)
    df = df.assign(has_image=df["image"].fillna("") != "")
    cells = df.groupby(["category", "answer_type", "has_image"]).size().to_dict()
    per_cell = allocate(cells, size)
    rng = np.random.default_rng(seed)
    chosen: list[str] = []
    for cell in sorted(per_cell):
        category, answer_type, has_image = cell
        ids = df[
            (df["category"] == category) & (df["answer_type"] == answer_type) & (df["has_image"] == has_image)
        ]["id"].tolist()
        chosen.extend(rng.choice(ids, size=per_cell[cell], replace=False).tolist())
    return sorted(chosen)
