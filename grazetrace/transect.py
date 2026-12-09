"""Contact-count bands and placement limits of a projected graze profile."""

from itertools import pairwise

import numpy as np


def crossing_bands(profile):
    """Runs of constant crossing count. Boundaries may have a tangent contact."""
    levels, index = np.unique(profile, return_inverse=True)
    if levels.size < 2:
        return []
    changes = np.zeros(levels.size, dtype=int)
    low = np.minimum(index[:-1], index[1:])
    high = np.maximum(index[:-1], index[1:])
    np.add.at(changes, low, 1)
    np.add.at(changes, high, -1)
    crossings = changes.cumsum()[:-1]
    edges = np.r_[0, np.flatnonzero(np.diff(crossings)) + 1, len(crossings)]
    return [(levels[a], levels[b], int(crossings[a])) for a, b in pairwise(edges)]


def interesting_span(profile, minimum=None):
    """Widest connected band with four or more nominal crossings."""
    counts = crossing_bands(profile)
    if not counts:
        raise ValueError("flat profile; specify array centre and spacing")
    available = max(count for _, _, count in counts)
    if minimum is not None and not 1 <= minimum <= available:
        raise ValueError(
            f"requested contact threshold unavailable; maximum here is {available}"
        )
    threshold = min(4, available) if minimum is None else minimum
    bands = []
    for low, high, count in counts:
        if count >= threshold:
            if bands and bands[-1][1] == low:
                bands[-1][1] = high
            else:
                bands.append([low, high])
    low, high = max(bands, key=lambda band: (band[1] - band[0], -abs(sum(band))))
    return low, high, threshold
