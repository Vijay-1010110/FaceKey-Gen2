"""Exact rational mapping for a derived CFR/PCM timeline.

This clock does not alter source media or assign source-video timestamps.
All values are relative to the explicitly selected master origin.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Iterator


def _integer(name: str, value: int, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


@dataclass(frozen=True)
class FrameSample:
    """One CFR frame's exact center and its nearest PCM sample index."""

    frame_index: int
    center_seconds: Fraction
    sample_index: int
    sample_in_range: bool


@dataclass(frozen=True)
class MasterClock:
    """A CFR timeline whose zero is the start of a mono PCM sample array.

    Frame count and sample index use round-to-nearest, ties-to-even, using
    integer/rational arithmetic. No samples are trimmed or padded by this class.
    """

    sample_count: int
    fps_numerator: int
    fps_denominator: int = 1
    sample_rate: int = 16_000

    def __post_init__(self) -> None:
        _integer("sample_count", self.sample_count, 0)
        _integer("fps_numerator", self.fps_numerator, 1)
        _integer("fps_denominator", self.fps_denominator, 1)
        _integer("sample_rate", self.sample_rate, 1)

    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_numerator, self.fps_denominator)

    @property
    def duration_seconds(self) -> Fraction:
        return Fraction(self.sample_count, self.sample_rate)

    @property
    def frame_count(self) -> int:
        return round(self.duration_seconds * self.fps)

    @property
    def duration_error_seconds(self) -> Fraction:
        return abs(self.duration_seconds - Fraction(self.frame_count, 1) / self.fps)

    @property
    def strict_duration_invariant(self) -> bool:
        """Whether the proposed strict (< half-frame) length gate is met.

        Exact half-frame durations fail this strict gate regardless of how ties
        are rounded; the caller must choose how to trim, pad or reject them.
        """
        return self.duration_error_seconds < Fraction(1, 2) / self.fps

    def frame(self, index: int) -> FrameSample:
        _integer("index", index, 0)
        if index >= self.frame_count:
            raise IndexError("Frame index outside the master timeline")
        center = Fraction(2 * index + 1, 2) / self.fps
        sample = round(center * self.sample_rate)
        return FrameSample(index, center, sample, 0 <= sample < self.sample_count)

    def frames(self) -> Iterator[FrameSample]:
        """Iterate without allocating a list proportional to recording length."""
        return (self.frame(index) for index in range(self.frame_count))

    def window_bounds(self, index: int, samples: int = 400) -> tuple[int, int]:
        """Half-open PCM window; out-of-range ends must be padded or invalidated.

        For an even window, the selected sample is the right-hand middle sample;
        its geometric center lies half a sample earlier. No padding is implied.
        """
        _integer("samples", samples, 1)
        center = self.frame(index).sample_index
        start = center - samples // 2
        return start, start + samples

    def metadata(self) -> dict[str, object]:
        """JSON-serializable clock metadata; the source/master origin is external."""
        return {
            "clock_schema_version": 1,
            "sample_rate": self.sample_rate,
            "sample_count": self.sample_count,
            "fps_numerator": self.fps.numerator,
            "fps_denominator": self.fps.denominator,
            "frame_count": self.frame_count,
            "frame_time": "center",
            "rounding": "nearest_ties_to_even",
            "origin": "master_pcm_start",
            "strict_duration_invariant": self.strict_duration_invariant,
        }
