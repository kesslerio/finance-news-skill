from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(__file__).parent.parent / "config"
DEFAULT_POLICY_PATH = CONFIG_DIR / "headline_ranking.json"

_KNOWN_OUTLETS = (
    r"(?:Reuters|Bloomberg|WSJ|Wall Street Journal|FT|Financial Times|CNBC|"
    r"MarketWatch|Yahoo Finance|Barron's|Seeking Alpha|Handelsblatt|Tagesschau|"
    r"ZEIT Wirtschaft|Wallstreet Online)"
)
_OUTLET_SUFFIX_RE = re.compile(
    rf"(?:\s*\|\s*(?:\[\d+\]|{_KNOWN_OUTLETS})|\s+[-–—]\s+{_KNOWN_OUTLETS}|\s+\[\d+\])\s*$",
    re.IGNORECASE,
)
_MAIN_CLAUSE_SPLIT_RE = re.compile(r"\s+(?:as|while|after|amid|da|während|als|weil|wegen)\s+", re.IGNORECASE)


@dataclass(frozen=True)
class CompiledPolicy:
    """Pre-compiled deterministic headline policy loaded from JSON."""

    raw: dict[str, Any]
    has_rules: bool
    daily_roundup_patterns: tuple[re.Pattern[str], ...]
    filler_patterns: tuple[re.Pattern[str], ...]
    standalone_crypto_patterns: tuple[re.Pattern[str], ...]
    crypto_macro_exempt_patterns: tuple[re.Pattern[str], ...]
    commodity_false_positive_patterns: tuple[re.Pattern[str], ...]
    commodity_patterns: tuple[re.Pattern[str], ...]
    commodity_lead_patterns: tuple[re.Pattern[str], ...]
    commodity_shock_patterns: tuple[re.Pattern[str], ...]
    energy_company_patterns: tuple[re.Pattern[str], ...]
    category_patterns: dict[str, tuple[re.Pattern[str], ...]]
    high_impact_groups: tuple[tuple[re.Pattern[str], ...], ...]
    medium_impact_groups: tuple[tuple[re.Pattern[str], ...], ...]
    conflict_groups: dict[str, frozenset[str]]
    generic_anchor_tokens: frozenset[str]
    stopwords: frozenset[str]


_DEFAULT_POLICY_CACHE: CompiledPolicy | None = None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _compile_list(items: list[Any] | tuple[Any, ...]) -> tuple[re.Pattern[str], ...]:
    compiled: list[re.Pattern[str]] = []
    for raw in items:
        token = str(raw).strip()
        if not token:
            continue
        try:
            compiled.append(re.compile(token, re.IGNORECASE))
        except re.error as err:
            print(f"⚠️ Ignoring invalid headline policy regex {token!r}: {err}", file=sys.stderr)
    return tuple(compiled)


def load_policy_dict(path: Path | None = None) -> dict[str, Any]:
    """Load policy JSON from disk, warning loudly on missing or invalid JSON."""
    target = path or DEFAULT_POLICY_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        print(f"⚠️ Failed to load headline policy from {target}: {err}", file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print(f"⚠️ Invalid headline policy format in {target}: expected JSON object", file=sys.stderr)
        return {}
    return data


def compile_policy(raw: dict[str, Any]) -> CompiledPolicy:
    """Compile regex rules once for repeated scoring and filtering calls."""
    exclusions = _as_dict(raw.get("exclusions"))
    commodity = _as_dict(raw.get("commodity"))
    categories = _as_dict(raw.get("categories"))
    impact = _as_dict(raw.get("impact"))
    conflicts = _as_dict(raw.get("dedupe_conflict_groups"))
    has_rules = any(bool(section) for section in (exclusions, commodity, categories, impact))
    return CompiledPolicy(
        raw=raw,
        has_rules=has_rules,
        daily_roundup_patterns=_compile_list(_as_list(exclusions.get("daily_roundups"))),
        filler_patterns=_compile_list(_as_list(exclusions.get("personal_finance_and_hype"))),
        standalone_crypto_patterns=_compile_list(_as_list(exclusions.get("standalone_crypto_patterns"))),
        crypto_macro_exempt_patterns=_compile_list(_as_list(exclusions.get("crypto_macro_exempt_patterns"))),
        commodity_false_positive_patterns=_compile_list(_as_list(commodity.get("exclude_false_positives"))),
        commodity_patterns=_compile_list(_as_list(commodity.get("terms_patterns"))),
        commodity_lead_patterns=_compile_list(_as_list(commodity.get("lead_patterns"))),
        commodity_shock_patterns=_compile_list(_as_list(commodity.get("shock_patterns"))),
        energy_company_patterns=_compile_list(_as_list(commodity.get("energy_company_patterns"))),
        category_patterns={name: _compile_list(_as_list(pats)) for name, pats in categories.items()},
        high_impact_groups=tuple(_compile_list(_as_list(grp)) for grp in _as_list(impact.get("high_groups"))),
        medium_impact_groups=tuple(_compile_list(_as_list(grp)) for grp in _as_list(impact.get("medium_groups"))),
        conflict_groups={
            name: frozenset(str(tok).lower() for tok in _as_list(tokens)) for name, tokens in conflicts.items()
        },
        generic_anchor_tokens=frozenset(str(w).lower() for w in _as_list(raw.get("generic_anchor_tokens"))),
        stopwords=frozenset(str(w).lower() for w in _as_list(raw.get("stopwords"))),
    )


def get_default_policy() -> CompiledPolicy:
    """Return cached compiled policy loaded from config/headline_ranking.json."""
    global _DEFAULT_POLICY_CACHE
    if _DEFAULT_POLICY_CACHE is None:
        _DEFAULT_POLICY_CACHE = compile_policy(load_policy_dict())
    return _DEFAULT_POLICY_CACHE


def deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override mappings onto a copy of base."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def strip_outlet_suffix(title: str) -> str:
    """Remove only known trailing outlet labels and citation brackets."""
    cleaned = title.strip()
    while True:
        updated = _OUTLET_SUFFIX_RE.sub("", cleaned).strip()
        if updated == cleaned:
            return cleaned
        cleaned = updated


def normalize_title(title: str) -> str:
    """Normalize headline text while preserving Unicode letters and decimal numbers."""
    if not title:
        return ""
    stripped = strip_outlet_suffix(title).lower()
    protected = re.sub(r"(\d)\.(\d)", r"\1DOT\2", stripped)
    cleaned = re.sub(r"[^\w\s]|_", " ", protected)
    restored = re.sub(r"(\d)DOT(\d)", r"\1.\2", cleaned)
    return " ".join(restored.split())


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


def _main_clause(text: str) -> str:
    # Handle kicker prefixes like "Aktienmarkt heute: Öl springt..." by splitting on the last colon before conjunctions.
    clause = _MAIN_CLAUSE_SPLIT_RE.split(text, maxsplit=1)[0].strip()
    if ":" in clause:
        head, tail = clause.split(":", 1)
        if tail.strip():
            # Keep tail only when tail starts a commodity/news lead rather than a short subtitle.
            return tail.strip() if len(head.strip().split()) <= 3 else clause
    return clause


def exclusion_reason(title: str, policy: CompiledPolicy) -> str | None:
    """Return permanent exclusion reason (R1/R5), or None when eligible."""
    cleaned = strip_outlet_suffix(title)
    if _matches_any(cleaned, policy.daily_roundup_patterns):
        return "daily_roundup"
    if _matches_any(cleaned, policy.filler_patterns):
        return "personal_finance_or_hype"
    if _matches_any(cleaned, policy.standalone_crypto_patterns) and not _matches_any(
        cleaned, policy.crypto_macro_exempt_patterns
    ):
        return "personal_finance_or_hype"
    return None


def commodity_disposition(title: str, description: str, policy: CompiledPolicy) -> str:
    """Classify commodity handling from the title: none, shock, routine, energy_company, or incidental."""
    clean_title = strip_outlet_suffix(title)
    filtered_title = _strip_commodity_false_positives(clean_title, policy)
    full_raw = f"{clean_title} {description}".strip()

    has_commodity = _matches_any(filtered_title, policy.commodity_patterns)
    has_shock = _matches_any(clean_title, policy.commodity_shock_patterns) or (
        has_commodity and _matches_any(full_raw, policy.commodity_shock_patterns)
    )
    is_energy_company = _matches_any(clean_title, policy.energy_company_patterns)

    if has_commodity and has_shock:
        return "shock"
    if not has_commodity:
        return "energy_company" if is_energy_company else "none"

    clause = _main_clause(filtered_title)
    if _matches_any(clause, policy.commodity_lead_patterns):
        return "routine"
    if is_energy_company:
        return "energy_company"

    broad_lead = _matches_any(clause, policy.category_patterns.get("equity_broad", ())) or _matches_any(
        clause, policy.category_patterns.get("macro", ())
    )
    if broad_lead and not _matches_any(clause, policy.commodity_patterns):
        return "incidental"
    return "routine"
