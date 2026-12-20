"""Sparse, class-aware, ordered one-to-one event matching.

Within each class, maximize the number of eligible matches, then minimize
total absolute timing residual. Different instruments can coincide or cross
in time. Matching is evidence, not proof of a correct musical phase.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import isfinite
from typing import Sequence


@dataclass(frozen=True)
class TimedEvent:
    time_sec: float
    event_class: str


@dataclass(frozen=True)
class EventMatch:
    expected_index: int
    actual_index: int
    event_class: str
    residual_sec: float  # actual minus expected; positive means audio is later


@dataclass(frozen=True)
class MatchResult:
    matches: tuple[EventMatch, ...]
    unmatched_expected: tuple[int, ...]
    unmatched_actual: tuple[int, ...]

    @property
    def recall(self) -> float | None:
        n = len(self.matches) + len(self.unmatched_expected)
        return len(self.matches) / n if n else None

    @property
    def precision(self) -> float | None:
        n = len(self.matches) + len(self.unmatched_actual)
        return len(self.matches) / n if n else None


@dataclass(frozen=True)
class _State:
    count: int
    error: float
    previous: int
    match: EventMatch | None


def _group(events: Sequence[TimedEvent]) -> dict[str, list[tuple[float, int]]]:
    out: dict[str, list[tuple[float, int]]] = {}
    for i, event in enumerate(events):
        if not isfinite(event.time_sec) or not isinstance(event.event_class, str) or not event.event_class:
            raise ValueError("Events need finite time and a nonempty class")
        out.setdefault(event.event_class, []).append((event.time_sec, i))
    for group in out.values():
        group.sort()
    return out


def match_ordered(
    expected: Sequence[TimedEvent],
    actual: Sequence[TimedEvent],
    tolerance_sec: float = 0.035,
    *,
    max_candidate_pairs: int = 100_000,
) -> MatchResult:
    """Exact lexicographic objective per class; sparse O(K log M) search.

    K is the number of candidate pairs in tolerance, M the actual event
    count. Pair budget bounds pathological memory usage; fail explicitly
    rather than silently returning incomplete metrics. Negative projected
    times are legal. Original input indices are returned.
    """
    if not isfinite(tolerance_sec) or tolerance_sec < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    if not isinstance(max_candidate_pairs, int) or max_candidate_pairs <= 0:
        raise ValueError("Candidate pair budget must be a positive integer")
    exp_groups, act_groups = _group(expected), _group(actual)
    selected: list[EventMatch] = []
    total_pairs = 0
    for cls, ex in sorted(exp_groups.items()):
        ac = act_groups.get(cls, [])
        if not ac:
            continue
        times = [t for t, _ in ac]
        states = [_State(0, 0.0, -1, None)]
        tree = [0] * (len(ac) + 1)

        def better(a: int, b: int) -> bool:
            x, y = states[a], states[b]
            return (x.count, -x.error, -a) > (y.count, -y.error, -b)

        def prefix(n: int) -> int:
            best = 0
            while n:
                if better(tree[n], best):
                    best = tree[n]
                n -= n & -n
            return best

        def update(n: int, state: int) -> None:
            while n < len(tree):
                if better(state, tree[n]):
                    tree[n] = state
                n += n & -n

        for t, ei in ex:
            low = bisect_left(times, t - tolerance_sec)
            high = bisect_right(times, t + tolerance_sec)
            total_pairs += high - low
            if total_pairs > max_candidate_pairs:
                raise ValueError("Event match candidate budget exceeded")
            pending = []
            for j in range(low, high):
                at, ai = ac[j]
                residual = at - t
                prev = prefix(j)  # strictly earlier actual index in sorted class
                p = states[prev]
                states.append(_State(p.count + 1, p.error + abs(residual), prev,
                                     EventMatch(ei, ai, cls, residual)))
                pending.append((j + 1, len(states) - 1))
            # Delay updates: this expected event cannot be used twice.
            for j, state in pending:
                update(j, state)

        cursor = prefix(len(ac))
        while cursor:
            state = states[cursor]
            assert state.match is not None
            selected.append(state.match)
            cursor = state.previous

    selected.sort(key=lambda m: (expected[m.expected_index].time_sec, m.expected_index))
    used_e = {m.expected_index for m in selected}
    used_a = {m.actual_index for m in selected}
    return MatchResult(tuple(selected),
                       tuple(i for i in range(len(expected)) if i not in used_e),
                       tuple(i for i in range(len(actual)) if i not in used_a))
