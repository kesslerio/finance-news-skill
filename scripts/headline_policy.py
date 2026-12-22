from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(__file__).parent.parent / "config"
DEFAULT_POLICY_PATH = CONFIG_DIR / "headline_ranking.json"

_OUTLET_SUFFIX_RE = re.compile(
    r"(?:\s*\|\s*[^|]+(?:\s*\|\s*\[\d+\])?|\s+[-–]\s+(?:Reuters|Bloomberg|WSJ|Wall Street Journal|FT|Financial Times|CNBC|MarketWatch|Handelsblatt|Tagesschau|ZEIT Wirtschaft|Wallstreet Online)\b(?:\s*\|\s*\[\d+\])?|\s*\[\d+\])\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CompiledPolicy:
    """Pre-compiled deterministic headline policy loaded from JSON."""

    raw: dict[str, Any]
    daily_roundup_patterns: tuple[re.Pattern[str], ...]
    filler_patterns: tuple[re.Pattern[str], ...]
    commodity_false_positive_patterns: tuple[re.Pattern[str], ...]
    commodity_patterns: tuple[re.Pattern[str], ...]
    commodity_lead_patterns: tuple[re.Pattern[str], ...]
    commodity_shock_patterns: tuple[re.Pattern[str], ...]
    energy_company_patterns: tuple[re.Pattern[str], ...]
    category_patterns: dict[str, tuple[re.Pattern[str], ...]]
    high_impact_groups: tuple[tuple[re.Pattern[str], ...], ...]
    medium_impact_groups: tuple[tuple[re.Pattern[str], ...], ...]
    stopwords: frozenset[str]


_DEFAULT_POLICY_CACHE: CompiledPolicy | None = None


def _compile_list(items: list[str] | tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    compiled: list[re.Pattern[str]] = []
    for raw in items:
        token = str(raw).strip()
        if not token:
            continue
        try:
            compiled.append(re.compile(token, re.IGNORECASE))
        except re.error:
            continue
    return tuple(compiled)


def load_policy_dict(path: Path | None = None) -> dict[str, Any]:
    """Load policy JSON from disk, returning an empty mapping if missing or invalid."""
    target = path or DEFAULT_POLICY_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def compile_policy(raw: dict[str, Any]) -> CompiledPolicy:
    """Compile regex rules once for repeated scoring and filtering calls."""
    exclusions = raw.get("exclusions", {})
    commodity = raw.get("commodity", {})
    categories = raw.get("categories", {})
    impact = raw.get("impact", {})
    return CompiledPolicy(
        raw=raw,
        daily_roundup_patterns=_compile_list(exclusions.get("daily_roundups", [])),
        filler_patterns=_compile_list(exclusions.get("personal_finance_and_hype", [])),
        commodity_false_positive_patterns=_compile_list(commodity.get("exclude_false_positives", [])),
        commodity_patterns=_compile_list(commodity.get("terms_patterns", [])),
        commodity_lead_patterns=_compile_list(commodity.get("lead_patterns", [])),
        commodity_shock_patterns=_compile_list(commodity.get("shock_patterns", [])),
        energy_company_patterns=_compile_list(commodity.get("energy_company_patterns", [])),
        category_patterns={name: _compile_list(pats) for name, pats in categories.items()},
        high_impact_groups=tuple(_compile_list(grp) for grp in impact.get("high_groups", [])),
        medium_impact_groups=tuple(_compile_list(grp) for grp in impact.get("medium_groups", [])),
        stopwords=frozenset(str(w).lower() for w in raw.get("stopwords", [])),
    )


def get_default_policy() -> CompiledPolicy:
    """Return cached compiled policy loaded from config/headline_ranking.json."""
    global _DEFAULT_POLICY_CACHE
    if _DEFAULT_POLICY_CACHE is None:
        _DEFAULT_POLICY_CACHE = compile_policy(load_policy_dict())
    return _DEFAULT_POLICY_CACHE


def strip_outlet_suffix(title: str) -> str:
    """Remove trailing outlet labels and citation brackets before matching."""
    cleaned = title.strip()
    while True:
        updated = _OUTLET_SUFFIX_RE.sub("", cleaned).strip()
        if updated == cleaned:
            return cleaned
        cleaned = updated


def normalize_title(title: str) -> str:
    """Normalize headline text while preserving Unicode letters (e.g. German umlauts)."""
    if not title:
        return ""
    stripped = strip_outlet_suffix(title).lower()
    cleaned = re.sub(r"[^\w\s]|_", " ", stripped)
    return " ".join(cleaned.split())


def content_tokens(title: str, stopwords: frozenset[str]) -> set[str]:
    """Extract distinctive normalized tokens for event-level deduplication."""
    return {tok for tok in normalize_title(title).split() if len(tok) >= 3 and tok not in stopwords}


def has_term(text: str, term: str) -> bool:
    """Check token match with Unicode-aware word boundaries."""
    if not term:
        return False
    pattern = rf"(?<!\w){re.escape(term.lower())}(?!\w)"
    return bool(re.search(pattern, text, re.IGNORECASE))


def has_any_term(text: str, terms: list[str] | tuple[str, ...]) -> bool:
    """Check whether text contains any exact token term."""
    return any(has_term(text, term) for term in terms)


def _matches_any(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def _strip_commodity_false_positives(text: str, policy: CompiledPolicy) -> str:
    cleaned = text
    for pattern in policy.commodity_false_positive_patterns:
        cleaned = pattern.sub(" ", cleaned)
    return cleaned


def exclusion_reason(title: str, policy: CompiledPolicy) -> str | None:
    """Return permanent exclusion reason (R1/R5), or None when eligible."""
    cleaned = strip_outlet_suffix(title)
    if _matches_any(cleaned, policy.daily_roundup_patterns):
        return "daily_roundup"
    if _matches_any(cleaned, policy.filler_patterns):
        return "personal_finance_or_hype"
    return None


_MAIN_CLAUSE_SPLIT_RE = re.compile(r"\s+(?:as|while|after|amid|da|während|als|weil|wegen)\s+", re.IGNORECASE)


def commodity_disposition(title: str, description: str, policy: CompiledPolicy) -> str:
    """Classify commodity handling: none, shock, energy_company, routine, or incidental."""
    clean_title = strip_outlet_suffix(title)
    raw_text = f"{clean_title} {description}".strip()
    filtered_title = _strip_commodity_false_positives(clean_title, policy)
    filtered_text = _strip_commodity_false_positives(raw_text, policy)

    has_commodity = _matches_any(filtered_text, policy.commodity_patterns)
    has_shock = _matches_any(raw_text, policy.commodity_shock_patterns)
    is_energy_company = _matches_any(raw_text, policy.energy_company_patterns)

    if is_energy_company and not has_shock:
        return "energy_company"
    if not has_commodity:
        return "none"
    if has_shock:
        return "shock"
    if _matches_any(filtered_title, policy.commodity_lead_patterns):
        return "routine"

    lead_chars = int(policy.raw.get("thresholds", {}).get("commodity_lead_chars", 45))
    main_clause = _MAIN_CLAUSE_SPLIT_RE.split(filtered_title, maxsplit=1)[0][:lead_chars]
    broad_lead = _matches_any(main_clause, policy.category_patterns.get("equity_broad", ())) or _matches_any(
        main_clause, policy.category_patterns.get("macro", ())
    )
    if broad_lead and not _matches_any(main_clause, policy.commodity_patterns):
        return "incidental"
    return "routine"
