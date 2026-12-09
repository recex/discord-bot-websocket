import random

import pytest

from discord_gateway import ExponentialBackoff


def test_grows_exponentially_and_caps():
    b = ExponentialBackoff(base=1, maximum=10, factor=2, jitter=False)
    assert [b.next_delay() for _ in range(6)] == [1, 2, 4, 8, 10, 10]


def test_reset():
    b = ExponentialBackoff(jitter=False)
    b.next_delay(); b.next_delay()
    b.reset()
    assert b.next_delay() == 1


def test_jitter_within_bounds():
    b = ExponentialBackoff(base=4, maximum=4, rng=random.Random(1))
    for _ in range(50):
        assert 2 <= b.next_delay() <= 4


def test_no_overflow_after_many_attempts():
    b = ExponentialBackoff(jitter=False)
    for _ in range(5000):
        d = b.next_delay()
    assert d == 60


def test_invalid_params():
    with pytest.raises(ValueError):
        ExponentialBackoff(base=0)