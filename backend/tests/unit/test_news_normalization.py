import pytest

from copilot.ingestion.news import canonical_url, title_key, url_hash


@pytest.mark.parametrize(
    "variant",
    [
        "https://www.news.example.com/apple-q1/?utm_source=x&utm_medium=y",
        "http://news.example.com/apple-q1",
        "https://NEWS.example.com/apple-q1#comments",
    ],
)
def test_tracking_params_scheme_case_and_fragments_are_ignored(variant: str) -> None:
    assert url_hash(variant) == url_hash("https://news.example.com/apple-q1")


def test_meaningful_query_params_are_kept() -> None:
    assert canonical_url("https://x.com/a?id=7&utm_source=z") == "https://x.com/a?id=7"


def test_title_key_ignores_case_and_punctuation() -> None:
    assert title_key("Apple Beats Estimates!") == title_key("apple beats   estimates")
