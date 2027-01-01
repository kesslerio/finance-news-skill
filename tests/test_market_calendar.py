"""Market holidays in the briefing."""
import copy
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import pytest
import research
import summarize
from market_calendar import format_closed_line, format_last_closes, mark_closed_markets

CONFIG = summarize.load_config()
LABELS = CONFIG["translations"]["de"]


def quote(name, price, change):
    return {"name": name, "data": {"price": price, "change_percent": change, "prev_close": price - 1}}


def markets():
    return {
        "headlines": [],
        "markets": {
            "us": {
                "name": "US Markets",
                "indices": {
                    "^GSPC": quote("S&P 500", 7314.37, -0.23),
                    "^DJI": quote("Dow Jones", 49843.87, -0.24),
                },
            },
            "europe": {
                "name": "Europe",
                "indices": {
                    "^GDAXI": quote("DAX", 26541.19, 0.18),
                    "^STOXX50E": quote("STOXX 50", 5900.0, 0.1),
                },
            },
            "japan": {"name": "Japan", "indices": {"^N225": quote("Nikkei 225", 60564.52, -0.31)}},
        },
    }


def closed_line(day):
    data = markets()
    mark_closed_markets(data, CONFIG["markets"], day)
    return format_closed_line(data, LABELS)


@pytest.mark.parametrize(
    "day, expected",
    [
        (date(2027, 1, 5), ""),
        (date(2027, 1, 1), "USA, Europa und Japan (Feiertag, wieder ab Montag, 4. Januar)"),
        # Xetra and Tokyo close on New Year's Eve; New York and Euronext trade.
        (date(2026, 12, 31), "DAX und Japan (Feiertag, wieder ab Montag, 4. Januar)"),
        (date(2026, 11, 26), "USA (Feiertag, wieder ab Freitag, 27. November)"),
        (
            date(2027, 3, 26),
            "USA (Feiertag, wieder ab Montag, 29. März); Europa (Feiertag, wieder ab Dienstag, 30. März)",
        ),
        (date(2027, 1, 9), "USA und Europa (Wochenende, wieder ab Montag, 11. Januar); "
                           "Japan (Wochenende, wieder ab Dienstag, 12. Januar)"),
    ],
)
def test_closed_line(day, expected):
    assert closed_line(day) == (f"🔒 **Heute geschlossen:** {expected}" if expected else "")


def test_every_configured_index_has_a_working_calendar():
    for region in CONFIG["markets"].values():
        assert set(region["indices"]) == set(region["index_calendars"])
        data = {"markets": {"r": {"indices": {s: {"name": s, "data": {}} for s in region["indices"]}}}}
        mark_closed_markets(data, {"r": region}, date(2027, 1, 1))
        assert all(index["closed"] for index in data["markets"]["r"]["indices"].values())


def test_closed_index_loses_its_old_move_and_open_index_keeps_it():
    data = markets()
    mark_closed_markets(data, CONFIG["markets"], date(2026, 12, 31))

    for prompt in (summarize.format_market_data(data), research.format_market_data(data)):
        assert "- DAX: CLOSED TODAY (holiday)\n" in prompt
        assert "+0.18" not in prompt and "-0.31" not in prompt and "26541" not in prompt
        assert "- S&P 500: 7314.37 (-0.23%)" in prompt
    # Only the US and STOXX 50 moves count.
    assert summarize.classify_sentiment(data)["count"] == 3


@pytest.mark.parametrize("no_price", [0.0, float("nan"), None])
def test_last_closes_carry_their_own_dates_and_skip_missing_prices(no_price):
    data = markets()
    data["markets"]["europe"]["indices"]["^STOXX50E"]["data"]["price"] = no_price
    mark_closed_markets(data, CONFIG["markets"], date(2027, 1, 1))
    assert format_last_closes(data, LABELS, "de") == (
        "Letzte Schlusskurse: S&P 500 7.314,37 (31.12.) | Dow Jones 49.843,87 (31.12.) | "
        "DAX 26.541,19 (30.12.) | Nikkei 225 60.564,52 (30.12.)"
    )
    assert "S&P 500 7,314.37 (31 Dec)" in format_last_closes(data, {}, "en")


def test_region_without_quotes_is_still_named_closed():
    data = markets()
    data["markets"]["japan"]["indices"] = {}
    mark_closed_markets(data, CONFIG["markets"], date(2026, 12, 31))
    assert "DAX und Japan" in format_closed_line(data, LABELS)

    data["markets"]["japan"]["indices"] = {}
    mark_closed_markets(data, CONFIG["markets"], date(2027, 1, 5))
    assert data["markets"]["japan"]["indices"] == {}


def test_calendar_failure_keeps_the_quotes_and_warns(capsys):
    data = markets()
    before = copy.deepcopy(data)
    config = copy.deepcopy(CONFIG["markets"])
    config["japan"]["index_calendars"] = {"^N225": "NO_SUCH_CALENDAR"}
    mark_closed_markets(data, config, date(2026, 12, 31))
    assert data["markets"]["japan"] == before["markets"]["japan"]
    assert "No trading calendar for ^N225" in capsys.readouterr().err


def run_briefing(monkeypatch, capsys, day, sentiment_heading="### Stimmung"):
    article = {"source": "Reuters", "title": "T", "title_de": "Titel", "link": "https://example.com/1"}
    writer = "\n\n".join([
        "### Märkte\nWRITER MARKETS",
        f"{sentiment_heading}\nWRITER MOOD",
        "### Top 5 Schlagzeilen\n1. Titel [1] [Reuters]",
        "### Portfolio-Auswirkung\nKeine.",
        "### Beobachtungspunkte\n- Nichts.",
    ])
    prompts = []
    monkeypatch.setattr(summarize, "market_today", lambda: day)
    monkeypatch.setattr(summarize, "get_market_news", lambda *_a, **_k: {**markets(), "headlines": [article]})
    monkeypatch.setattr(summarize, "select_top_headlines", lambda *_a, **_k: ([article], [article], "llm", None))
    monkeypatch.setattr(summarize, "get_portfolio_news", lambda *_a, **_k: None)
    monkeypatch.setattr(summarize, "get_portfolio_movers", lambda *_a, **_k: {"movers": []})
    monkeypatch.setattr(summarize, "shorten_url", lambda url: url)
    monkeypatch.setattr(summarize, "run_ornith_prompt", lambda prompt, **_k: prompts.append(prompt) or writer)
    summarize.generate_briefing(SimpleNamespace(
        lang="de", style="briefing", time="evening", model="ornith", json=True,
        research=False, deadline=None, fast=False, llm=True, debug=False,
    ))
    return json.loads(capsys.readouterr().out)["macro_message"], prompts[0]


@pytest.mark.parametrize("sentiment_heading", ["### Stimmung", "### Stimmung: Neutral"])
def test_briefing_when_no_market_trades(monkeypatch, capsys, sentiment_heading):
    message, _ = run_briefing(monkeypatch, capsys, date(2027, 1, 1), sentiment_heading)
    assert (
        "*Märkte*\n🔒 *Heute geschlossen:* USA, Europa und Japan (Feiertag, wieder ab Montag, 4. Januar)\n"
        "Letzte Schlusskurse: S&P 500 7.314,37 (31.12.)"
    ) in message
    assert "*Stimmung*\nKeine Tagesstimmung, heute wurde an keiner dieser Börsen gehandelt.\n\n*Top 5" in message
    assert "WRITER" not in message
    assert "%" not in message
    assert "1. Titel [1]" in message


def test_briefing_when_some_markets_trade(monkeypatch, capsys):
    message, prompt = run_briefing(monkeypatch, capsys, date(2026, 11, 26))
    assert (
        "*Märkte*\n🔒 *Heute geschlossen:* USA (Feiertag, wieder ab Freitag, 27. November)\nWRITER MARKETS\n\n*Stimmung*"
    ) in message
    assert "WRITER MOOD" in message
    assert "S&P 500: CLOSED TODAY (holiday)" in prompt
    assert "Leave it out of your text and the sentiment" in prompt


@pytest.mark.parametrize(
    "utc, header",
    [
        (datetime(2027, 1, 5, 21, 0), "Dienstag, 05. Januar 2027 | 22:00 Uhr"),
        (datetime(2027, 7, 6, 20, 0), "Dienstag, 06. Juli 2027 | 22:00 Uhr"),
        # Past midnight in Berlin the date moves on as well.
        (datetime(2027, 1, 5, 23, 30), "Mittwoch, 06. Januar 2027 | 00:30 Uhr"),
    ],
)
def test_header_shows_berlin_date_and_time(monkeypatch, capsys, utc, header):
    class UtcHost(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc.replace(tzinfo=timezone.utc).astimezone(tz) if tz else utc

    monkeypatch.setattr(summarize, "datetime", UtcHost)
    message, _ = run_briefing(monkeypatch, capsys, date(2027, 1, 5))
    assert header in message
    assert f"Berlin {header[-9:-4]}" in message


def test_briefing_on_a_trading_day_is_unchanged(monkeypatch, capsys):
    message, prompt = run_briefing(monkeypatch, capsys, date(2027, 1, 5))
    assert "*Märkte*\nWRITER MARKETS\n\n*Stimmung*\nWRITER MOOD" in message
    assert "🔒" not in message
    assert "(holiday)" not in prompt
