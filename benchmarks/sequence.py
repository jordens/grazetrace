"""Compare contact associations and score the model on known binary intervals."""

from itertools import pairwise

import numpy as np
from astropy import units as u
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


class Recording:
    """One station's original rows, on the clock used for its prediction."""

    def __init__(self, rows):
        self.rows = rows
        self.times = Time([r["Obs"] for r in rows])
        self.kinds = np.array([r["Phen"] for r in rows])
        self.contacts = np.flatnonzero(np.isin(self.kinds, ["D", "R"]))
        start = self.times[self.contacts[0]] - 1 * u.s
        end = self.times[self.contacts[-1]] + 1 * u.s
        self.start = max(start, self.times[0]) if self.kinds[0] == "S" else start
        self.end = min(end, self.times[-1]) if self.kinds[-1] == "E" else end
        self.half = (self.end - self.start).sec / 2
        self.centre = self.start + (self.end - self.start) / 2
        self.offset = (self.times - self.centre).sec
        self.quality = np.zeros(len(rows), dtype=bool)
        for i in self.contacts:
            r = rows[i]
            self.quality[i] = (
                r["Meth1"] == r["Time"] == "G"
                and r["Cert"] == "1"
                and not r["DupErr"]
                and not r["Valid"]
                and 0 < float(r["Accur"] or 0) <= 0.050
            )
        self.eligible = self.quality & np.array([not r["Double"] for r in rows])
        self.intervals = np.flatnonzero(
            self.eligible[:-1] & self.eligible[1:] & (self.kinds[:-1] != self.kinds[1:])
        )
        self.flashes = self.intervals[self.kinds[self.intervals] == "R"]

    def state_disagreement(self, dark):
        """Rows: nominal and tolerance-trimmed. Columns: scored, missed dark, extra dark."""
        durations = np.zeros((2, 3))
        missing_dark = extra_flash = 0
        for i in self.intervals:
            left, right = self.offset[i : i + 2]
            interior = (
                left + float(self.rows[i]["Accur"]),
                right - float(self.rows[i + 1]["Accur"]),
            )
            for trimmed, (start, end) in enumerate(((left, right), interior)):
                if end <= start:
                    continue
                covered = np.maximum(
                    0, np.minimum(end, dark[:, 1]) - np.maximum(start, dark[:, 0])
                ).sum()
                durations[trimmed, 0] += end - start
                if self.kinds[i] == "R":
                    durations[trimmed, 2] += covered
                else:
                    durations[trimmed, 1] += end - start - covered
                    if trimmed:
                        missing_dark += int(covered == 0)
                        extra_flash += np.count_nonzero(
                            (dark[:-1, 1] > start) & (dark[1:, 0] < end)
                        )
        return durations, (missing_dark, extra_flash)

    def alignments(self, predicted, phases, *, audit=False):
        """Pair row and prediction indices inside uninterrupted recording segments."""
        links = {"ordered": {}}
        if audit:
            links["legacy"] = self.reciprocal_pairs(predicted, phases)
            links.update((f"edit{s}", {}) for s in (0.5, 1, 2))
        ties = 0
        breaks = [-np.inf, *self.offset[~self.eligible], np.inf]
        for left, right in pairwise(breaks):
            ii = np.flatnonzero(
                self.eligible & (left < self.offset) & (self.offset < right)
            )
            jj = np.flatnonzero((left < predicted) & (predicted < right))
            if not len(ii) or not len(jj):
                continue
            sequence = self.offset[ii], self.kinds[ii], predicted[jj], phases[jj]
            pairs = match_contacts(*sequence, 1)
            links["ordered"].update((ii[i], jj[j]) for i, j in pairs.items())
            if audit:
                for scale in (0.5, 1, 2):
                    best, pairs = edit_pairs(*sequence, scale)
                    links[f"edit{scale}"].update(
                        (ii[i], jj[j]) for i, j in pairs.items()
                    )
                    if scale == 1:
                        ties += sum(
                            abs(edit_pairs(*sequence, scale, pair)[0] - best) < 1e-9
                            for pair in pairs.items()
                        )
        return links, ties

    def reciprocal_pairs(self, predicted, phases):
        """Historical audit: every D/R competes before applying the quality cut."""
        if not len(predicted):
            return {}
        ii = self.contacts
        distance = np.where(
            self.kinds[ii, None] == phases,
            abs(self.offset[ii, None] - predicted),
            np.inf,
        )
        j = distance.argmin(axis=1)
        i = np.arange(len(ii))
        keep = (
            self.eligible[ii]
            & (distance[i, j] <= 1)
            & (distance.argmin(axis=0)[j] == i)
        )
        return dict(zip(ii[keep], j[keep], strict=True))

    def pair_counts(self, pairs):
        complete = sum(
            i in pairs and pairs.get(i + 1) == pairs[i] + 1 for i in self.flashes
        )
        return len(pairs), complete
