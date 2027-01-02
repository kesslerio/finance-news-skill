"""Current headlines require a dated publication even when a feed responds."""

from __future__ import annotations

import errno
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
        return rss({feeds["markets"]: primary, feeds["fallback"]: FRESH}.get(url, OLD))

    monkeypatch.setattr(news, "fetch_with_retry", fetch)
    monkeypatch.setattr(
        news,
        "load_sources",
        lambda: {
            "markets": {},
            "headline_sources": ["wsj", "quiet"],
            "rss_feeds": {"wsj": feeds, "quiet": {"top": "https://quiet.example.org"}},
        },
    )
    result = news.get_market_news(headline_max_age_hours=None)
    assert (feeds["fallback"] in calls) == (primary == OLD)
    assert all(item["published_at"] == NOW - 60 for item in result["headlines"])
    assert result["headlines"][0]["source_id"] == "wsj"
    assert result["sources_without_recent_headlines"] == ["quiet"]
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
    monkeypatch.setattr(news, "load_sources", lambda: {
        "markets": {}, "headline_sources": ["wsj"], "rss_feeds": {"wsj": feeds},
    })
    result = news.get_market_news(deadline=105.0)
    assert result["headlines"] == []
    assert feeds["markets"] in calls
    assert feeds["fallback"] not in calls


@pytest.mark.parametrize("primary", [OLD, FRESH])
def test_all_keeps_other_channels_and_only_uses_backup_for_quiet_primary(monkeypatch, capsys, primary):
    feeds = news.load_sources()["rss_feeds"]["wsj"]
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        return rss(primary if url == feeds["markets"] else FRESH)

    monkeypatch.setattr(news, "load_sources", lambda: {"rss_feeds": {"wsj": feeds}})
    monkeypatch.setattr(news, "fetch_with_retry", fetch)
    monkeypatch.setattr(news, "save_cache", lambda *args: None)
    news.fetch_all_news(SimpleNamespace(force=True, limit=5, json=True))
    rows = json.loads(capsys.readouterr().out)["sources"]["wsj"]["articles"]
    assert (feeds["fallback"] in calls) == (primary == OLD)
    assert sorted(row["feed"] for row in rows) == ["daily", "fallback" if primary == OLD else "markets"]


def test_ticker_research_preserves_older_and_undated_items(monkeypatch):
    monkeypatch.setattr(news, "fetch_with_retry", lambda *a, **kw: rss(OLD, ""))
    assert [row["date"] for row in news.fetch_ticker_news("TEST")] == [OLD, ""]


def test_market_rejects_stale_backup_too(monkeypatch):
    feeds = news.load_sources()["rss_feeds"]["wsj"]
    monkeypatch.setattr(news, "load_sources", lambda: {
        "markets": {}, "headline_sources": ["wsj"], "rss_feeds": {"wsj": feeds},
    })
    monkeypatch.setattr(news, "fetch_with_retry", lambda *a, **kw: rss(OLD))
    result = news.get_market_news()
    assert result["headlines"] == []
    assert result["sources_without_recent_headlines"] == ["wsj"]


def test_yahoo_relay_retains_publisher_weight():
    label = news.load_sources()["rss_feeds"]["yahoo"]["name"]
    policy = json.loads((news.CONFIG_DIR / "headline_ranking.json").read_text())
    weights = policy["source_credibility"]
    assert weights[label] == weights["Yahoo Finance"]


@pytest.mark.parametrize("code", [errno.EROFS, errno.EACCES])
def test_all_returns_fresh_results_in_read_only_installation(monkeypatch, capsys, code):
    def denied(*args):
        raise OSError(code, "private path")

    monkeypatch.setattr(news, "load_sources", lambda: {"rss_feeds": {"test": {"top": "https://example.org"}}})
    monkeypatch.setattr(news, "fetch_with_retry", lambda *a, **kw: rss(OLD, FRESH))
    monkeypatch.setattr(news, "save_cache", denied)
    news.fetch_all_news(SimpleNamespace(force=True, limit=1, json=True))
    captured = capsys.readouterr()
    assert "cache" in captured.err and "private path" not in captured.err
    article, = json.loads(captured.out)["sources"]["test"]["articles"]
    assert article["date"] == FRESH
