"""Current headlines require a dated publication even when a feed responds."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_news as news

NOW = datetime.fromisoformat("2027-01-02T13:00:00+00:00").timestamp()
OLD = "Mon, 27 Jan 2025 19:26:00 GMT"
FRESH = "Sat, 02 Jan 2027 12:59:00 GMT"


def rss(*dates: str) -> bytes:
    items = "".join(
        f"<item><title>Story {i}</title><link>https://example.org/{i}</link><pubDate>{date}</pubDate></item>"
        for i, date in enumerate(dates)
    )
    return f"<rss version='2.0'><channel>{items}</channel></rss>".encode()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(news.time, "time", lambda: NOW)


def test_rejects_stale_future_missing_and_ambiguous_dates_before_limit(monkeypatch):
    payload = rss(
        OLD,
        "",
        "garbage",
        "Sat, 02 Jan 2027 13:00:01 GMT",
        "Sat, 02 Jan 2027 12:00:00",
        "Fri, 01 Jan 2027 12:59:59 GMT",
        "Fri, 01 Jan 2027 13:00:00 -0000",
        FRESH,
        FRESH,
    )
    monkeypatch.setattr(news, "fetch_with_retry", lambda *a, **kw: payload)
    rows = news.fetch_rss("https://example.org", 2)
    assert [row["published_at"] for row in rows] == [NOW - 86400, NOW - 60]
    assert news.fetch_rss("https://example.org", 0) == []


def test_atom_update_cannot_revive_an_old_or_undated_publication(monkeypatch):
    entries = "".join(
        f'<entry><title>Report {i}</title><link href="https://example.org/{i}"/>'
        f"{date}<updated>2027-01-02T12:59:00Z</updated></entry>"
        for i, date in enumerate(
            ["", "<published>2025-01-27T19:26:00Z</published>", "<published>2027-01-02T13:30:00+01:00</published>"]
        )
    )
    payload = f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()
    monkeypatch.setattr(news, "fetch_with_retry", lambda *a, **kw: payload)
    rows = news.fetch_rss("https://example.org", max_age_hours=1)
    assert [row["published_at"] for row in rows] == [NOW - 1800]


@pytest.mark.parametrize("primary", [OLD, FRESH])
def test_market_uses_configured_wsj_business_only_when_needed(monkeypatch, primary):
    feeds = news.load_sources()["rss_feeds"]["wsj"]
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        return rss(primary if url == feeds["markets"] else FRESH)

    monkeypatch.setattr(news, "fetch_with_retry", fetch)
    monkeypatch.setattr(
        news,
        "load_sources",
        lambda: {
            "markets": {},
            "headline_sources": ["wsj", "quiet"],
            "rss_feeds": {"wsj": feeds, "quiet": {"top": feeds["markets"]}},
        },
    )
    result = news.get_market_news(headline_max_age_hours=None)
    assert calls == [feeds["markets"]] + ([feeds["fallback"]] if primary == OLD else []) + [feeds["markets"]]
    assert all(item["published_at"] == NOW - 60 for item in result["headlines"])
    assert result["headlines"][0]["source_id"] == "wsj"
    assert result["sources_without_recent_headlines"] == (["quiet"] if primary == OLD else [])
    assert datetime.fromisoformat(result["fetched_at"]).tzinfo is not None


def test_cached_all_news_rechecks_publication_time(monkeypatch, capsys):
    cached = {"sources": {"test": {"articles": [{"date": OLD}, {"date": FRESH}, {}]}}}
    monkeypatch.setattr(news, "get_cached_news", lambda key: cached)
    news.fetch_all_news(SimpleNamespace(force=False, limit=5, json=True))
    assert json.loads(capsys.readouterr().out)["sources"]["test"]["articles"] == [{"date": FRESH}]


def test_linked_scripts_use_the_installed_feed_config(tmp_path):
    import runpy

    (tmp_path / "scripts").symlink_to(Path(news.__file__).parent, target_is_directory=True)
    (tmp_path / "config").mkdir()
    (tmp_path / "config/config.json").write_text('{"rss_feeds": {}}')
    linked = runpy.run_path(str(tmp_path / "scripts/fetch_news.py"))
    assert linked["load_sources"]()["rss_feeds"]["wsj"]["markets"].startswith("https://feeds.content.dowjones.io/")


def test_deadline_exhausted_during_primary_suppresses_fallback(monkeypatch):
    calls = []
    clock = [100.0]
    monkeypatch.setattr(news.time, "monotonic", lambda: clock[0])

    def fetch(url, **kwargs):
        calls.append(url)
        clock[0] += 5
        return rss(OLD)

    monkeypatch.setattr(news, "fetch_with_retry", fetch)
    feeds = news.load_sources()["rss_feeds"]["wsj"]
    assert not news._source_headlines(feeds, 5, 15, 105.0, 24)
    assert calls == [feeds["markets"]]
