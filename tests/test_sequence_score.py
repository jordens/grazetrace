import unittest
from itertools import combinations

import numpy as np

from benchmarks.sequence import Recording, edit_pairs


class SequenceScore(unittest.TestCase):
    def test_alignment_cost_against_ordered_subsets(self):
        # Two nearby R events can compete for one prediction. Enumerate every
        # order-preserving association, including the empty matching.
        t, k = [0, 0.4, 0.4, 1.5], "DRRD"
        p, h = [0.2, 0.4, 1.8], "DRD"
        for scale in (0.25, 0.5, 1, 2):
            costs = []
            for n in range(len(p) + 1):
                for a in combinations(range(len(t)), n):
                    for b in combinations(range(len(p)), n):
                        if all(k[i] == h[j] for i, j in zip(a, b, strict=True)):
                            move = sum(
                                abs(t[i] - p[j]) for i, j in zip(a, b, strict=True)
                            )
                            costs.append(len(t) + len(p) - 2 * n + 2 * move / scale)
            best, pairs = edit_pairs(t, k, p, h, scale)
            self.assertAlmostEqual(best, min(costs))
            tied = next(pair for pair in pairs.items() if k[pair[0]] == "R")
            self.assertAlmostEqual(edit_pairs(t, k, p, h, scale, tied)[0], best)

    def test_recording_break_and_timing_tolerance(self):
        rows = [
            {
                "recno": i,
                "Phen": kind,
                "Double": "",
                "Obs": f"2023-08-11T00:00:0{i}",
                "Accur": "0.05",
                "Meth1": "G",
                "Time": "G",
                "Cert": "1",
                "Valid": "",
                "DupErr": "",
            }
            for i, kind in enumerate("DRBRD")
        ]
        recording = Recording(rows)
        dark = np.array([[0, 0.75], [2, 3.5]]) + recording.offset[0]
        span, topology = recording.state_disagreement(dark)
        links, _ = recording.alignments(dark.ravel(), np.array(list("DRDR")))
        np.testing.assert_allclose(span, [[2, 0.25, 0.5], [1.8, 0.2, 0.45]])
        self.assertEqual(recording.pair_counts(links["ordered"])[1], 0)
        self.assertEqual(topology, (0, 0))
