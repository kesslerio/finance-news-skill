#!/usr/bin/env python3
"""
Deterministic Headline Ranking - Config-driven impact-based ranking policy.

Scoring Rubric (weights from config/headline_ranking.json):
- Market Impact (40%): CB decisions, macro releases, sanctions, war, broad earnings
- Novelty (20%): Recency of publication
- Breadth (20%): Macro/geopolitics > broad equities > commodities > single-stock
- Credibility (10%): Source reliability
- Diversity Bonus (10%): Underrepresented categories

Output:
- must_read: Top 5 stories (max 1 commodity shock, routine commodity recaps withheld,
  daily roundups & retail filler permanently excluded, clean backfill on quiet days)
- scan: Up to 5 additional clean stories
"""

from __future__ import annotations

import re
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any

from headline_policy import (
    CompiledPolicy,
    commodity_disposition,
    compile_policy,
    content_tokens,
    deep_merge_dict,
    exclusion_reason,
    get_default_policy,
    has_any_term,
    has_term,
    normalize_title,
    strip_outlet_suffix,
)

DEFAULT_CONFIG: dict[str, Any] = {
    "dedupe_threshold": 0.7,
    "dedupe_token_jaccard": 0.45,
    "dedupe_anchor_overlap": 3,
    "dedupe_min_union": 4,
    "must_read_count": 5,
    "scan_count": 5,
    "must_read_min_score": 0.4,
    "scan_min_score": 0.25,
    "source_cap": 2,
    "commodity_cap": 1,
    "company_specific_penalty": 0.15,
    "diversity_required": ["macro", "equity_broad", "geopolitics"],
    "backfill_category_order": [
        "equity_broad",
        "macro",
        "tech",
        "fx",
        "geopolitics",
        "general",
        "company_specific",
        "energy_company",
    ],
    "weights": {
        "market_impact": 0.40,
        "novelty": 0.20,
        "breadth": 0.20,
        "credibility": 0.10,
        "diversity": 0.10,
    },
}

_TICKER_PATTERN = re.compile(r"\$[A-Z]{1,5}\b|\([A-Z]{1,5}(?:\.[A-Z]{1,3})?\)|\b[A-Z]{1,5}\.[A-Z]{1,3}\b")
_POLICY_KEYS = frozenset(
    {"exclusions", "commodity", "categories", "impact", "source_credibility", "stopwords", "dedupe_conflict_groups"}
)


def _resolve_policy(config: dict[str, Any] | None) -> CompiledPolicy:
    base = get_default_policy()
    if config and any(key in config for key in _POLICY_KEYS):
        return compile_policy(deep_merge_dict(base.raw, config))
    return base


def _resolve_settings(policy: CompiledPolicy, config: dict[str, Any] | None) -> dict[str, Any]:
    raw = policy.raw
    merged: dict[str, Any] = {
        **DEFAULT_CONFIG,
        **raw.get("caps", {}),
        **raw.get("thresholds", {}),
        "weights": {**DEFAULT_CONFIG["weights"], **raw.get("weights", {})},
        "diversity_required": raw.get("diversity_required", DEFAULT_CONFIG["diversity_required"]),
        "backfill_category_order": raw.get("backfill_category_order", DEFAULT_CONFIG["backfill_category_order"]),
    }
    if config:
        for key, value in config.items():
            if key == "weights" and isinstance(value, dict):
                merged["weights"] = {**merged["weights"], **value}
            elif key in ("caps", "thresholds") and isinstance(value, dict):
                merged.update(value)
            else:
                merged[key] = value
    return merged


def title_similarity(a: str, b: str) -> float:
    """Calculate normalized Unicode title similarity using SequenceMatcher."""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, normalize_title(a), normalize_title(b)).ratio()


def _has_conflicting_entities(toks_a: set[str], toks_b: set[str], conflict_groups: dict[str, frozenset[str]]) -> bool:
    for group in conflict_groups.values():
        hits_a = toks_a & group
        hits_b = toks_b & group
        if hits_a and hits_b and hits_a.isdisjoint(hits_b):
            return True
    return False


def _is_same_event(
    a: str,
    b: str,
    policy: CompiledPolicy,
    *,
    similarity_threshold: float,
    jaccard_threshold: float,
    anchor_overlap: int,
    min_union: int,
) -> bool:
    toks_a = content_tokens(a, policy.stopwords)
    toks_b = content_tokens(b, policy.stopwords)
    if _has_conflicting_entities(toks_a, toks_b, policy.conflict_groups):
        return False
    if title_similarity(a, b) > similarity_threshold:
        return True
    if not toks_a or not toks_b:
        return False
    shared = toks_a & toks_b
    union = toks_a | toks_b
    anchors_shared = shared - policy.generic_anchor_tokens
    if len(anchors_shared) >= anchor_overlap or (len(anchors_shared) >= 2 and len(shared) >= 3):
        return True
    return len(union) >= min_union and (len(shared) / len(union)) >= jaccard_threshold


def deduplicate_headlines(
    headlines: list[dict[str, Any]],
    threshold: float = 0.7,
    *,
    policy: CompiledPolicy | None = None,
    jaccard_threshold: float = 0.45,
    anchor_overlap: int = 3,
    min_union: int = 4,
) -> list[dict[str, Any]]:
    """Remove duplicate headlines covering the same story or event (keeps first item)."""
    if not headlines:
        return []
    active_policy = policy or get_default_policy()
    unique: list[dict[str, Any]] = []
    for article in headlines:
        title = str(article.get("title") or "")
        if any(
            _is_same_event(
                title,
                str(existing.get("title") or ""),
                active_policy,
                similarity_threshold=threshold,
                jaccard_threshold=jaccard_threshold,
                anchor_overlap=anchor_overlap,
                min_union=min_union,
            )
            for existing in unique
        ):
            continue
        unique.append(article)
    return unique


def classify_category(
    title: str,
    description: str = "",
    *,
    policy: CompiledPolicy | None = None,
) -> list[str]:
    """Classify headline into categories using bilingual config-driven patterns."""
    active_policy = policy or get_default_policy()
    clean_title = strip_outlet_suffix(title)
    text = f"{clean_title} {description}"
    categories = [
        name for name, patterns in active_policy.category_patterns.items() if any(p.search(text) for p in patterns)
    ]

    impact_cfg = active_policy.raw.get("impact", {})
    broad_context = impact_cfg.get("broad_earnings_context", [])
    company_keywords = impact_cfg.get("company_specific_keywords", [])
    has_broad_equity_context = has_any_term(text, broad_context)
    has_company_specific_signal = has_any_term(text, company_keywords)
    has_ticker_pattern = bool(_TICKER_PATTERN.search(text))
    disposition = commodity_disposition(clean_title, description, active_policy)
    is_macro_or_geo = "macro" in categories or "geopolitics" in categories
    if disposition == "energy_company" and not is_macro_or_geo and "company_specific" not in categories:
        categories.append("company_specific")
    elif (
        (has_company_specific_signal or has_ticker_pattern)
        and not has_broad_equity_context
        and not is_macro_or_geo
        and "company_specific" not in categories
    ):
        categories.append("company_specific")

    return categories if categories else ["general"]


def _group_hit_count(text: str, groups: tuple[tuple[Any, ...], ...]) -> int:
    return sum(1 for group in groups if any(pattern.search(text) for pattern in group))


def score_market_impact(
    title: str,
    description: str = "",
    *,
    policy: CompiledPolicy | None = None,
) -> float:
    """Score market impact (0-1) using concept-grouped bilingual macro signals."""
    active_policy = policy or get_default_policy()
    clean_title = strip_outlet_suffix(title)
    text = f"{clean_title} {description}"
    impact_cfg = active_policy.raw.get("impact", {})
    score = 0.3
    score += 0.15 * _group_hit_count(text, active_policy.high_impact_groups)
    score += 0.10 * _group_hit_count(text, active_policy.medium_impact_groups)

    earnings_terms = impact_cfg.get("earnings_terms", [])
    broad_context = impact_cfg.get("broad_earnings_context", [])
    if has_any_term(text, earnings_terms) and has_any_term(text, broad_context):
        score += 0.12
    return min(score, 1.0)


def score_novelty(article: dict[str, Any]) -> float:
    """Score novelty based on recency (0-1)."""
    published_at = article.get("published_at")
    if not published_at:
        return 0.5
    try:
        pub_time = (
            datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if isinstance(published_at, str)
            else published_at
        )
        hours_old = (datetime.now(pub_time.tzinfo) - pub_time).total_seconds() / 3600
        if hours_old < 2:
            return 1.0
        if hours_old < 6:
            return 0.8
        if hours_old < 12:
            return 0.6
        if hours_old < 24:
            return 0.4
        return 0.2
    except Exception:
        return 0.5


def score_breadth(categories: list[str]) -> float:
    """Score breadth: macro/geopolitics > equity_broad > commodities/energy > single-stock."""
    if "company_specific" in categories and "equity_broad" not in categories:
        return 0.2
    if "macro" in categories or "geopolitics" in categories:
        return 0.9
    if "equity_broad" in categories:
        return 0.7
    if "energy" in categories or "commodities" in categories:
        return 0.5
    if len(categories) > 1:
        return 0.6
    return 0.4


def score_credibility(source: str, *, policy: CompiledPolicy | None = None) -> float:
    """Score source credibility (0-1)."""
    active_policy = policy or get_default_policy()
    credibility_map = active_policy.raw.get("source_credibility", {})
    return float(credibility_map.get(source, 0.5))


def calculate_score(
    article: dict[str, Any],
    weights: dict[str, float],
    category_counts: dict[str, int],
    *,
    policy: CompiledPolicy | None = None,
    company_specific_penalty: float = 0.15,
) -> float:
    """Calculate overall deterministic score for a headline and attach metadata."""
    active_policy = policy or get_default_policy()
    title = str(article.get("title") or "")
    description = str(article.get("description") or "")
    source = str(article.get("source") or "")

    categories = classify_category(title, description, policy=active_policy)
    disposition = commodity_disposition(title, description, active_policy)
    is_macro_or_geo = "macro" in categories or "geopolitics" in categories
    pure_company_specific = (
        not is_macro_or_geo
        and "equity_broad" not in categories
        and (disposition == "energy_company" or "company_specific" in categories)
    )

    article["_categories"] = categories
    article["_commodity_disposition"] = disposition
    article["_pure_company_specific"] = pure_company_specific

    impact = score_market_impact(title, description, policy=active_policy)
    novelty = score_novelty(article)
    breadth = score_breadth(categories)
    credibility = score_credibility(source, policy=active_policy)

    diversity = 0.0
    for cat in categories:
        if category_counts.get(cat, 0) < 1:
            diversity = 0.5
            break
        if category_counts.get(cat, 0) < 2:
            diversity = 0.3

    score = (
        impact * weights.get("market_impact", 0.4)
        + novelty * weights.get("novelty", 0.2)
        + breadth * weights.get("breadth", 0.2)
        + credibility * weights.get("credibility", 0.1)
        + diversity * weights.get("diversity", 0.1)
    )
    if pure_company_specific:
        score -= company_specific_penalty

    article["_score"] = round(score, 3)
    article["_impact"] = round(impact, 3)
    article["_novelty"] = round(novelty, 3)
    return score


def apply_source_cap(ranked: list[dict[str, Any]], cap: int = 2) -> list[dict[str, Any]]:
    """Apply source cap - max N items per outlet."""
    source_counts: dict[str, int] = {}
    result: list[dict[str, Any]] = []
    for article in ranked:
        source = str(article.get("source") or "Unknown")
        if source_counts.get(source, 0) < cap:
            result.append(article)
            source_counts[source] = source_counts.get(source, 0) + 1
    return result


def _try_select(
    selected: list[dict[str, Any]],
    article: dict[str, Any],
    *,
    source_counts: dict[str, int],
    source_cap: int,
    commodity_used: int,
    commodity_cap: int,
) -> int:
    if article in selected:
        return commodity_used
    source = str(article.get("source") or "Unknown")
    if source_counts.get(source, 0) >= source_cap:
        return commodity_used
    is_shock = article.get("_commodity_disposition") == "shock"
    if is_shock and commodity_used >= commodity_cap:
        return commodity_used
    selected.append(article)
    source_counts[source] = source_counts.get(source, 0) + 1
    return commodity_used + 1 if is_shock else commodity_used


def ensure_diversity(
    selected: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    required: list[str],
    *,
    commodity_cap: int = 1,
    source_counts: dict[str, int] | None = None,
    source_cap: int = 2,
) -> list[dict[str, Any]]:
    """Ensure at least one headline from required categories within source and commodity caps."""
    result = list(selected)
    counts = source_counts if source_counts is not None else {
        str(a.get("source") or "Unknown"): 0 for a in result
    }
    if source_counts is None:
        for article in result:
            src = str(article.get("source") or "Unknown")
            counts[src] = counts.get(src, 0) + 1
    covered = {cat for article in result for cat in article.get("_categories", [])}
    commodity_used = sum(1 for a in result if a.get("_commodity_disposition") == "shock")
    for req_cat in required:
        if req_cat in covered:
            continue
        for candidate in candidates:
            if candidate not in result and req_cat in candidate.get("_categories", []):
                before_len = len(result)
                commodity_used = _try_select(
                    result,
                    candidate,
                    source_counts=counts,
                    source_cap=source_cap,
                    commodity_used=commodity_used,
                    commodity_cap=commodity_cap,
                )
                if len(result) > before_len:
                    covered.update(candidate.get("_categories", []))
                    break
    return result


def _backfill_priority(article: dict[str, Any], order: list[str]) -> int:
    if article.get("_commodity_disposition") == "energy_company":
        return order.index("energy_company") if "energy_company" in order else len(order)
    cats = article.get("_categories", [])
    ranks = [order.index(cat) for cat in cats if cat in order]
    return min(ranks) if ranks else len(order)


def _select_must_read(
    ranked: list[dict[str, Any]],
    cfg: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    must_read_count = int(cfg["must_read_count"])
    commodity_cap = int(cfg["commodity_cap"])
    source_cap = int(cfg["source_cap"])
    min_score = float(cfg["must_read_min_score"])

    strict_pool = [a for a in ranked if a.get("_commodity_disposition") != "energy_company"]
    qualified = [a for a in strict_pool if float(a.get("_score", 0)) >= min_score]
    broad = [a for a in qualified if not a.get("_pure_company_specific")]
    primary_pool = broad if len(broad) >= max(1, must_read_count - 1) else qualified

    selected: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}
    commodity_used = 0
    initial_limit = max(1, must_read_count - 2)
    for candidate in primary_pool:
        if len(selected) >= initial_limit:
            break
        commodity_used = _try_select(
            selected,
            candidate,
            source_counts=source_counts,
            source_cap=source_cap,
            commodity_used=commodity_used,
            commodity_cap=commodity_cap,
        )

    diversity_pool = broad if broad else qualified
    selected = ensure_diversity(
        selected,
        diversity_pool,
        cfg["diversity_required"],
        commodity_cap=commodity_cap,
        source_counts=source_counts,
        source_cap=source_cap,
    )
    commodity_used = sum(1 for a in selected if a.get("_commodity_disposition") == "shock")

    for candidate in qualified:
        if len(selected) >= must_read_count:
            break
        commodity_used = _try_select(
            selected,
            candidate,
            source_counts=source_counts,
            source_cap=source_cap,
            commodity_used=commodity_used,
            commodity_cap=commodity_cap,
        )

    if len(selected) < must_read_count:
        order = list(cfg["backfill_category_order"])
        backfill_pool = sorted(
            (a for a in ranked if a not in selected),
            key=lambda a: (_backfill_priority(a, order), -float(a.get("_score", 0))),
        )
        for candidate in backfill_pool:
            if len(selected) >= must_read_count:
                break
            commodity_used = _try_select(
                selected,
                candidate,
                source_counts=source_counts,
                source_cap=source_cap,
                commodity_used=commodity_used,
                commodity_cap=commodity_cap,
            )

    return selected[:must_read_count], source_counts


def rank_headlines(headlines: list[dict[str, Any]], config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Rank headlines deterministically with exclusions, commodity gating, and clean backfill."""
    if not headlines:
        return {"must_read": [], "scan": [], "policy_applied": False}

    policy = _resolve_policy(config)
    cfg = _resolve_settings(policy, config)
    weights = cfg["weights"]
    penalty = float(cfg["company_specific_penalty"])

    # Step 1: Permanently exclude daily roundups and retail filler (R1, R5).
    eligible = [a for a in headlines if exclusion_reason(str(a.get("title") or ""), policy) is None]

    # Step 2: Score and withhold routine commodity recaps BEFORE deduplication (R2),
    # so a routine recap can never knock out a same-event shock or clean macro headline.
    non_routine: list[dict[str, Any]] = []
    for article in eligible:
        calculate_score(article, weights, {}, policy=policy, company_specific_penalty=penalty)
        if article.get("_commodity_disposition") != "routine":
            non_routine.append(article)
    prescored = sorted(non_routine, key=lambda x: float(x.get("_score", 0)), reverse=True)

    # Step 3: Event-level deduplication keeping the highest-scored non-routine headline (R8).
    unique = deduplicate_headlines(
        prescored,
        float(cfg["dedupe_threshold"]),
        policy=policy,
        jaccard_threshold=float(cfg["dedupe_token_jaccard"]),
        anchor_overlap=int(cfg["dedupe_anchor_overlap"]),
        min_union=int(cfg["dedupe_min_union"]),
    )

    # Step 4: Re-score with category diversity counts and sort.
    category_counts: dict[str, int] = {}
    for article in unique:
        calculate_score(article, weights, category_counts, policy=policy, company_specific_penalty=penalty)
        for cat in article.get("_categories", []):
            category_counts[cat] = category_counts.get(cat, 0) + 1
    ranked = sorted(unique, key=lambda x: float(x.get("_score", 0)), reverse=True)

    # Step 5: Joint source_cap + commodity_cap selection with clean quiet-day backfill (R3, R6, R9).
    must_read, source_counts = _select_must_read(ranked, cfg)
    scan: list[dict[str, Any]] = []
    scan_limit = int(cfg["scan_count"])
    scan_min_score = float(cfg["scan_min_score"])
    source_cap = int(cfg["source_cap"])
    for candidate in ranked:
        if len(scan) >= scan_limit:
            break
        if candidate in must_read or float(candidate.get("_score", 0)) < scan_min_score:
            continue
        source = str(candidate.get("source") or "Unknown")
        if source_counts.get(source, 0) >= source_cap:
            continue
        scan.append(candidate)
        source_counts[source] = source_counts.get(source, 0) + 1

    return {
        "must_read": must_read,
        "scan": scan,
        "total_processed": len(headlines),
        "after_dedupe": len(unique),
        "policy_applied": policy.has_rules,
    }


__all__ = [
    "DEFAULT_CONFIG",
    "apply_source_cap",
    "calculate_score",
    "classify_category",
    "deduplicate_headlines",
    "ensure_diversity",
    "has_any_term",
    "has_term",
    "normalize_title",
    "rank_headlines",
    "score_breadth",
    "score_credibility",
    "score_market_impact",
    "score_novelty",
    "title_similarity",
]
