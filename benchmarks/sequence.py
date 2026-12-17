"""Compare contact associations and score the model on known binary intervals."""

from itertools import pairwise

import numpy as np
from astropy.time import Time

from grazetrace.reduction import match_contacts


def edit_pairs(times, kinds, predicted, phases, scale, forbidden=None):
    """Ordered edit alignment; moving by scale costs as much as two skips."""
    m, n = len(times), len(predicted)
    cost = np.zeros((m + 1, n + 1))
    cost[:, 0] = np.arange(m + 1)
    cost[0] = np.arange(n + 1)
    steps = np.zeros_like(cost, dtype=int)
    for i, t in enumerate(times, 1):
        for j, p in enumerate(predicted, 1):
            options = [cost[i - 1, j] + 1, cost[i, j - 1] + 1, np.inf]
            if kinds[i - 1] == phases[j - 1] and (i - 1, j - 1) != forbidden:
                options[2] = cost[i - 1, j - 1] + 2 * abs(t - p) / scale
            steps[i, j] = np.argmin(options)
            cost[i, j] = min(options)
    pairs = {}
    i, j = m, n
    while i and j:
        step = steps[i, j]
        if step == 2:
            pairs[i - 1] = j - 1
        i -= int(step != 1)
        j -= int(step != 0)
    return cost[m, n], pairs


def audit(rows, contacts, obs, good, dark, predicted, phases, legacy):
    """Restrict the state score to adjacent, unlabelled, qualified D/R edges."""
    included = {r["recno"]: i for i, r in enumerate(contacts) if good[i]}
    # Columns: scored duration, missed dark time, extra dark time.
    # Rows: nominal endpoints and interval interiors beyond both timing tolerances.
    durations = np.zeros((2, 3))
    missing_dark = extra_flash = 0
    flashes = []
    dark = np.asarray(dark).reshape(-1, 2)
    for a, b in pairwise(rows):
        if a["recno"] not in included or b["recno"] not in included:
            continue
        i, j = included[a["recno"]], included[b["recno"]]
        if a["Phen"] == b["Phen"] or a["Double"] or b["Double"]:
            continue
        if a["Phen"] == "R":
            flashes.append((i, j))
        left, right = obs[[i, j]]
        for interior, (start, end) in enumerate(
            (
                (left, right),
                (left + float(a["Accur"]), right - float(b["Accur"])),
            )
        ):
            if end <= start:
                continue
            covered = np.maximum(
                0, np.minimum(end, dark[:, 1]) - np.maximum(start, dark[:, 0])
            ).sum()
            result = durations[interior]
            result[0] += end - start
            if a["Phen"] == "D":
                result[1] += end - start - covered
                if interior:
                    missing_dark += int(covered == 0)
                    extra_flash += np.count_nonzero(
                        (dark[:-1, 1] > start) & (dark[1:, 0] < end)
                    )
            else:
                result[2] += covered

    alignments = {"ordered": {}}
    if legacy is not None:
        alignments["legacy"] = {
            i: int(j) for i, j in enumerate(legacy) if good[i] and j >= 0
        }
        alignments.update((name, {}) for name in ("edit0.5", "edit1", "edit2"))
    # S/E censor coverage. Other reported phenomena or excluded edges interrupt
    # our knowledge of the sequence; candidates may not cross those epochs.
    origin = Time(contacts[0]["Obs"])
    breaks = (
        [-np.inf]
        + [
            (Time(r["Obs"]) - origin).sec + obs[0]
            for r in rows
            if r["recno"] not in included
        ]
        + [np.inf]
    )
    ambiguous = 0
    for left, right in pairwise(breaks):
        ii = [i for i in included.values() if left < obs[i] < right]
        jj = np.flatnonzero((left < predicted) & (predicted < right))
        if not ii or not len(jj):
            continue
        t, k = obs[ii], [contacts[i]["Phen"] for i in ii]
        p, h = predicted[jj], phases[jj]
        ordered = match_contacts(t, k, p, h, 1)
        alignments["ordered"].update((ii[i], jj[j]) for i, j in ordered.items())
        if legacy is None:
            continue
        for scale in (0.5, 1, 2):
            best, pairs = edit_pairs(t, k, p, h, scale)
            alignments[f"edit{scale}"].update((ii[i], jj[j]) for i, j in pairs.items())
            if scale == 1:
                ambiguous += sum(
                    abs(edit_pairs(t, k, p, h, scale, pair)[0] - best) < 1e-9
                    for pair in pairs.items()
                )
    counts = {
        name: (
            len(pairs),
            sum(a in pairs and pairs.get(b) == pairs[a] + 1 for a, b in flashes),
        )
        for name, pairs in alignments.items()
    }
    return (
        durations,
        counts,
        ambiguous,
        alignments,
        (missing_dark, extra_flash),
        len(flashes),
    )
