import pytest

from hooks import model_info

# (model id, context window, published cache-read price per MTok, display name)
CASES = [
    ("claude-fable-5", 1_000_000, 1.00, "Fable 5"),
    ("claude-mythos-5", 1_000_000, 1.00, "Mythos 5"),
    ("claude-opus-5", 1_000_000, 0.50, "Opus 5"),
    ("claude-opus-4-8", 1_000_000, 0.50, "Opus 4.8"),
    ("claude-opus-4-7", 1_000_000, 0.50, "Opus 4.7"),
    ("claude-opus-4-6", 1_000_000, 0.50, "Opus 4.6"),
    ("claude-sonnet-5", 1_000_000, 0.20, "Sonnet 5"),
    ("claude-sonnet-4-6", 1_000_000, 0.30, "Sonnet 4.6"),
    ("claude-sonnet-5-5", 1_000_000, 0.10, "Sonnet 5.5"),
    ("claude-sonnet-5-6", 1_000_000, 0.10, "Sonnet 5.6"),
    ("claude-opus-5-6", 1_000_000, 0.20, "Opus 5.6"),
    ("claude-fable-5-2", 1_000_000, 0.20, "Fable 5.2"),
    ("claude-mythos-5-2", 1_000_000, 0.20, "Mythos 5.2"),
    ("claude-haiku-5-5", 1_000_000, 0.05, "Haiku 5.5"),
    ("claude-opus-5-5", 1_000_000, 0.20, "Opus 5.5"),
    ("claude-fable-5-1", 1_000_000, 0.25, "Fable 5.1"),
    ("claude-mythos-5-1", 1_000_000, 0.25, "Mythos 5.1"),
    ("claude-haiku-4-5-20251001", 200_000, 0.10, "Haiku 4.5"),
]


def test_known_models():
    for model_id, window, price, name in CASES:
        assert model_info.context_window(model_id) == window
        assert model_info.cache_read_price_per_mtok(model_id) == price
        assert model_info.display_name(model_id) == name


def test_unrecognized_model_falls_back():
    assert model_info.context_window("claude-nonexistent-9") == 200_000
    assert model_info.cache_read_price_per_mtok("claude-nonexistent-9") == 0.50
    assert model_info.is_known("claude-nonexistent-9") is False


def test_empty_model_id_falls_back():
    assert model_info.context_window("") == 200_000
    assert model_info.is_known("") is False


def test_known_and_dated_known_ids_are_known():
    for model_id, *_ in CASES:
        assert model_info.is_known(model_id) is True, model_id
    assert model_info.is_known("claude-sonnet-5-5-20261001") is True


def test_display_name_of_an_unknown_id_raises_rather_than_inventing_a_name():
    with pytest.raises(KeyError):
        model_info.display_name("claude-nonexistent-9")


def test_dated_snapshot_ids_resolve_like_their_family_id():
    """Claude Code can report a dated snapshot id (`<family>-YYYYMMDD`); it must resolve to the
    same row as the undated id, not fall to the 200k default."""
    for base, window, price, name in CASES:
        if base.startswith("claude-haiku"):
            continue
        dated = f"{base}-20261001"
        assert model_info.context_window(dated) == window
        assert model_info.cache_read_price_per_mtok(dated) == price
        assert model_info.display_name(dated) == name


def test_unknown_dated_and_decorated_ids_stay_unrecognised():
    for model_id in (
        "claude-sonnet-5-9-20261001",
        "claude-nonexistent-9-20261001",
        "claude-sonnet-5-5-2026100",      # 7 digits
        "claude-sonnet-5-5-202610011",    # 9 digits
        "claude-sonnet-5-5-latest",
        "claude-sonnet-5-5[1m]",
        "claude-sonnet-5-5-20261001-20261002",  # normalised once only
        "claude-haiku-4-5-garbage",
    ):
        assert model_info.context_window(model_id) == 200_000, model_id
        assert model_info.is_known(model_id) is False, model_id


def test_id_that_merely_starts_with_a_known_id_is_not_recognised():
    """Guards against a future lazy prefix implementation (already true before the fix):
    `claude-sonnet-5-9` must not inherit `claude-sonnet-5`'s row."""
    assert model_info.context_window("claude-sonnet-5-9") == 200_000
    assert model_info.is_known("claude-sonnet-5-9") is False


@pytest.mark.parametrize(
    ("model_id", "write_5m", "write_1h"),
    [
        ("claude-sonnet-5-5", 2.50, 4.00),
        ("claude-opus-5-5", 5.00, 8.00),
        ("claude-fable-5-1", 12.50, 20.00),
        ("claude-haiku-4-5-20251001", 1.25, 2.00),
    ],
)
def test_cache_write_prices(model_id, write_5m, write_1h):
    assert model_info.cache_write_price_per_mtok(model_id, "5m") == write_5m
    assert model_info.cache_write_price_per_mtok(model_id, "1h") == write_1h


def test_unknown_model_cache_write_price_defaults():
    assert model_info.cache_write_price_per_mtok("claude-nonexistent-9", "5m") == 6.25
    assert model_info.cache_write_price_per_mtok("claude-nonexistent-9", "1h") == 10.00


def test_every_known_model_has_write_prices():
    assert set(model_info._CACHE_WRITE_PRICE) == set(model_info._NAME)
