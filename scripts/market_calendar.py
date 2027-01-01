"""Exchange holidays for the market briefing.

Quote providers return the last session's price and move on a day without
trading. Without a calendar the briefing reports that old move as today's.
"""

import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def market_today() -> date:
    """The day a briefing covers: the date in Berlin.

    When the briefings run (16:20 and 22:00 in Berlin), each exchange's session
    of that date has already opened, or has closed in the case of Tokyo.
    """
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def closed_session(calendar_name: str, day: date) -> dict | None:
    """None when the exchange trades on ``day``, else why not and the sessions around it."""
    # Imported here so that an environment without the package only loses the
    # holiday line (mark_closed_markets warns), not the whole briefing.
    import exchange_calendars

    calendar = exchange_calendars.get_calendar(calendar_name)
    if calendar.is_session(day.isoformat()):
        return None
    return {
        "reason": "weekend" if day.weekday() >= 5 else "holiday",
        "last_session": calendar.date_to_session(day.isoformat(), "previous").date().isoformat(),
        "next_session": calendar.date_to_session(day.isoformat(), "next").date().isoformat(),
    }


def mark_closed_markets(market_data: dict, markets_config: dict, day: date) -> None:
    """Add ``closed`` to every index that does not trade on ``day`` and drop its old move.

    An index whose calendar is missing or fails stays unmarked, with a warning:
    a calendar problem must not cost the briefing. A region without any quote is
    judged by its first configured index, because providers may return nothing
    on a holiday.
    """
    for region, data in market_data.get("markets", {}).items():
        region_config = markets_config.get(region, {})
        calendars = region_config.get("index_calendars", {})
        indices = data.setdefault("indices", {})
        candidates = dict(indices)
        if not candidates and region_config.get("indices"):
            symbol = region_config["indices"][0]
            candidates[symbol] = {"name": region_config.get("index_names", {}).get(symbol, symbol), "data": {}}
        for symbol, index in candidates.items():
            try:
                closed = closed_session(calendars[symbol], day)
            except Exception as exc:
                print(f"⚠️ No trading calendar for {symbol}: {exc!r}", file=sys.stderr)
                continue
            if closed is None:
                continue
            index["closed"] = closed
            indices[symbol] = index
            quote = index.get("data") or {}
            quote.pop("change_percent", None)
            quote.pop("prev_close", None)
            # Yahoo returns 0.0 (STOXX 50) or NaN for some indices on a holiday.
            price = quote.get("price")
            if not (isinstance(price, (int, float)) and price > 0):
                quote.pop("price", None)


def all_markets_closed(market_data: dict) -> bool:
    indices = [i for data in market_data.get("markets", {}).values() for i in data.get("indices", {}).values()]
    return bool(indices) and all(index.get("closed") for index in indices)


def format_closed_index(index: dict) -> str:
    """One prompt line for an index that does not trade today.

    Without the last close: given a price, the writer describes it as market action.
    """
    return f"- {index['name']}: CLOSED TODAY ({index['closed']['reason']})"


def _join(names: list[str], conjunction: str) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {conjunction} {names[-1]}"


def format_closed_line(market_data: dict, labels: dict) -> str:
    """The reader's line naming the closed markets and when they reopen; empty when all trade."""
    groups: dict[tuple[str, str], list[str]] = {}
    region_names = labels.get("market_region_names", {})
    for region, data in market_data.get("markets", {}).items():
        indices = list(data.get("indices", {}).values())
        states = {
            (i["closed"]["reason"], i["closed"]["next_session"]) if i.get("closed") else None for i in indices
        }
        if len(states) == 1 and None not in states:
            groups.setdefault(states.pop(), []).append(region_names.get(region, data.get("name", region)))
            continue
        for index in indices:
            if closed := index.get("closed"):
                groups.setdefault((closed["reason"], closed["next_session"]), []).append(index["name"])
    if not groups:
        return ""

    parts = []
    for (reason, next_session), names in groups.items():
        reopens = date.fromisoformat(next_session)
        weekday, month = WEEKDAYS[reopens.weekday()], MONTHS[reopens.month - 1]
        reopens_text = labels.get("market_reopens", "reopens {weekday}, {day} {month}").format(
            weekday=labels.get("days", {}).get(weekday, weekday),
            day=reopens.day,
            month=labels.get("months", {}).get(month, month),
        )
        reason_text = labels.get(f"market_closed_{reason}", reason)
        parts.append(f"{_join(names, labels.get('list_and', 'and'))} ({reason_text}, {reopens_text})")
    return f"🔒 **{labels.get('market_closed_today', 'Closed today')}:** {'; '.join(parts)}"


def format_last_closes(market_data: dict, labels: dict, language: str) -> str:
    """Last closing prices with their dates, for a day on which no market trades."""
    closes = []
    for data in market_data.get("markets", {}).values():
        for index in data.get("indices", {}).values():
            price = (index.get("data") or {}).get("price")
            if price is None:
                continue
            session = date.fromisoformat(index["closed"]["last_session"])
            amount = f"{price:,.2f}"
            if language == "de":
                amount = amount.translate(str.maketrans(",.", ".,"))
                day = f"{session:%d.%m.}"
            else:
                day = f"{session.day} {MONTHS[session.month - 1][:3]}"
            closes.append(f"{index['name']} {amount} ({day})")
    if not closes:
        return ""
    return f"{labels.get('last_closes', 'Last closes')}: {' | '.join(closes)}"
