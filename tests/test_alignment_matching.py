import itertools
import random
import unittest

from taikolab.ingest.alignment.matching import TimedEvent as E, match_ordered


class OrderedMatchingTests(unittest.TestCase):
    def test_single_transient_cannot_satisfy_two_expected_hits(self):
        result = match_ordered([E(1.0, "kick"), E(1.025, "kick")],
                               [E(1.02, "kick")])
        self.assertEqual(len(result.matches), 1)
        self.assertEqual(result.matches[0].expected_index, 1)
        self.assertAlmostEqual(result.matches[0].residual_sec, -0.005)
        self.assertEqual(result.unmatched_expected, (0,))
        self.assertEqual(result.recall, 0.5)
        self.assertEqual(result.precision, 1.0)

    def test_class_swaps_and_simultaneous_instruments(self):
        result = match_ordered([E(1, "kick"), E(1, "snare"), E(2, "snare")],
                               [E(1.01, "snare"), E(0.99, "kick"), E(2, "kick")])
        self.assertEqual([(m.expected_index, m.actual_index) for m in result.matches],
                         [(0, 1), (1, 0)])
        self.assertEqual(result.unmatched_expected, (2,))
        self.assertEqual(result.unmatched_actual, (2,))
        self.assertAlmostEqual(result.matches[0].residual_sec, -0.01)

    def test_maximize_cardinality_before_minimizing_error(self):
        result = match_ordered([E(0.125, "kick"), E(0.25, "kick")],
                               [E(0, "kick"), E(0.125, "kick")], 0.125)
        self.assertEqual(len(result.matches), 2)

    def test_order_and_missing_extra_events(self):
        result = match_ordered([E(3, "kick"), E(1, "kick"), E(2, "kick")],
                               [E(3.01, "kick"), E(0.99, "kick"), E(4, "kick")])
        self.assertEqual([(m.expected_index, m.actual_index) for m in result.matches],
                         [(1, 1), (0, 0)])
        self.assertEqual(result.unmatched_expected, (2,))
        self.assertEqual(result.unmatched_actual, (2,))

    def test_repeated_pattern_is_not_a_phase_confidence_measure(self):
        # Equal-quality competing phases must not be interpreted as certainty.
        exp = [E(1, "kick"), E(2, "kick")]
        actual = [E(1, "kick"), E(2, "kick"), E(3, "kick")]
        early = match_ordered(exp, actual, 0)
        late = match_ordered([E(e.time_sec + 1, e.event_class) for e in exp], actual, 0)
        self.assertEqual(early.recall, late.recall)
        self.assertEqual(early.precision, late.precision)
        self.assertNotEqual(early.matches, late.matches)

    def test_no_evidence_and_input_validation(self):
        self.assertIsNone(match_ordered([], []).recall)
        self.assertIsNone(match_ordered([], []).precision)
        self.assertEqual(match_ordered([E(1, "kick")], []).recall, 0)
        for invalid in [float("nan"), -1, float("inf")]:
            with self.assertRaises(ValueError):
                match_ordered([], [], invalid)
        with self.assertRaises(ValueError):
            match_ordered([E(float("nan"), "kick")], [])
        with self.assertRaisesRegex(ValueError, "budget"):
            match_ordered([E(1, "kick")] * 2, [E(1, "kick")] * 2,
                          max_candidate_pairs=3)

    def test_sparse_match_agrees_with_exhaustive_small_cases(self):
        rng = random.Random(42)
        for _ in range(100):
            e = sorted(rng.choices(range(10), k=rng.randint(0, 5)))
            a = sorted(rng.choices(range(10), k=rng.randint(0, 5)))
            # Binary-exact values prevent floating point tie ambiguity.
            expected = [E(t / 8, "kick") for t in e]
            actual = [E(t / 8, "kick") for t in a]
            result = match_ordered(expected, actual, 0.25)
            best = (0, 0)
            for n in range(1, min(len(e), len(a)) + 1):
                for ei in itertools.combinations(range(len(e)), n):
                    for ai in itertools.combinations(range(len(a)), n):
                        errors = [abs(e[i] - a[j]) for i, j in zip(ei, ai)]
                        if all(d <= 2 for d in errors):
                            best = max(best, (n, -sum(errors)))
            got = (len(result.matches), -sum(abs(m.residual_sec) * 8 for m in result.matches))
            self.assertEqual(got, best, (e, a))
