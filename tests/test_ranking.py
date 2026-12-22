import sys
from pathlib import Path
import pytest
from datetime import datetime, timedelta

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from ranking import calculate_score, rank_headlines, classify_category

def test_classify_category():
    assert "macro" in classify_category("Fed signals rate cut")
    assert "company_specific" in classify_category("Apple earnings beat")
    assert "equity_broad" in classify_category("S&P 500 tech sector earnings beat expectations")
    assert "energy" in classify_category("Oil prices surge")
    assert "tech" in classify_category("AI chip demand remains high")
    assert "geopolitics" in classify_category("US imposes new sanctions on Russia")
    assert classify_category("Weather is nice") == ["general"]


def test_classify_category_downgrade_not_broad_context():
    categories = classify_category("Apple downgrade follows weak iPhone demand")
    assert "company_specific" in categories
    assert "equity_broad" not in categories

def test_calculate_score_impact():
    weights = {"market_impact": 0.4, "novelty": 0.2, "breadth": 0.2, "credibility": 0.1, "diversity": 0.1}
    category_counts = {}
    
    high_impact = {"title": "Fed announces emergency rate cut", "source": "Reuters", "published_at": datetime.now().isoformat()}
    low_impact = {"title": "Local coffee shop opens", "source": "Blog", "published_at": datetime.now().isoformat()}
    
    score_high = calculate_score(high_impact, weights, category_counts)
    score_low = calculate_score(low_impact, weights, category_counts)
    
    assert score_high > score_low

def test_rank_headlines_deduplication():
    headlines = [
        {"title": "Fed signals rate cut in March", "source": "WSJ"},
        {"title": "FED SIGNALS RATE CUT IN MARCH!!!", "source": "Reuters"}, # Dupe
        {"title": "Apple earnings are out", "source": "CNBC"}
    ]
    
    result = rank_headlines(headlines)
    
    # After dedupe, we should have 2 unique headlines
    assert result["after_dedupe"] == 2
    # must_read should contain the best ones
    assert len(result["must_read"]) <= 2

def test_rank_headlines_sorting():
    headlines = [
        {"title": "Local news", "source": "SmallBlog", "description": "Nothing much"},
        {"title": "FED EMERGENCY RATE CUT", "source": "Bloomberg", "description": "Huge market impact"},
        {"title": "Nvidia Earnings Surprise", "source": "Reuters", "description": "AI demand surges"}
    ]
    
    result = rank_headlines(headlines)
    
    # FED should be first due to macro impact + credibility
    assert "FED" in result["must_read"][0]["title"]
    assert any("Nvidia" in item["title"] for item in result["must_read"])

def test_source_cap():
    # Test that we don't have too many items from the same source
    headlines = [
        {"title": f"Story {i}", "source": "Reuters"} for i in range(10)
    ]
    
    # Default source cap is 2
    result = rank_headlines(headlines)
    
    reuters_in_must_read = [h for h in result["must_read"] if h["source"] == "Reuters"]
    reuters_in_scan = [h for h in result["scan"] if h["source"] == "Reuters"]
    
    assert len(reuters_in_must_read) + len(reuters_in_scan) <= 2


def test_company_specific_earnings_penalty_vs_broad_context():
    weights = {"market_impact": 0.4, "novelty": 0.2, "breadth": 0.2, "credibility": 0.1, "diversity": 0.1}
    category_counts = {}
    company_story = {
        "title": "Apple earnings beat estimates",
        "description": "Company reports strong EPS guidance",
        "source": "Reuters",
        "published_at": datetime.now().isoformat(),
    }
    broad_story = {
        "title": "S&P 500 tech sector earnings beat expectations",
        "description": "Broad market index gains on strong sector results",
        "source": "Reuters",
        "published_at": datetime.now().isoformat(),
    }

    company_score = calculate_score(company_story, weights, category_counts)
    broad_score = calculate_score(broad_story, weights, category_counts)
    assert broad_score > company_score


def test_diversity_does_not_force_company_specific():
    headlines = [
        {"title": "Fed signals rate cut path", "source": "Reuters"},
        {"title": "US sanctions tighten on Russia exports", "source": "Bloomberg"},
        {"title": "S&P 500 tech sector earnings trend improves", "source": "WSJ"},
        {"title": "Oil rises as OPEC output drops", "source": "FT"},
        {"title": "Apple earnings beat estimates", "source": "CNBC"},
    ]
    result = rank_headlines(headlines)
    top_titles = [item["title"] for item in result["must_read"][:3]]
    assert "Apple earnings beat estimates" not in top_titles


def test_daily_roundup_excluded_from_selection_and_backfill():
    headlines = [
        {"title": "Latest Oil Market News and Analysis for Dec. 22", "source": "Bloomberg"},
        {"title": "Neueste Ölmarkt-Nachrichten und Analysen vom 22. Dezember", "source": "Bloomberg"},
        {"title": "Börse am 4. Dezember: Sechs Punkte, die für Anleger heute wichtig sind", "source": "Handelsblatt"},
        {"title": "US payrolls add 250,000 jobs, unemployment falls to 3.9%", "source": "Reuters"},
        {"title": "S&P 500 falls 1.2% on broad tech selloff ahead of earnings", "source": "Wall Street Journal"},
    ]
    result = rank_headlines(headlines)
    titles = [item["title"] for item in result["must_read"] + result["scan"]]
    assert titles == [
        "US payrolls add 250,000 jobs, unemployment falls to 3.9%",
        "S&P 500 falls 1.2% on broad tech selloff ahead of earnings",
    ]
    assert result["policy_applied"] is True


def test_routine_commodity_recaps_withheld_and_shocks_capped_at_one():
    headlines = [
        {"title": "Gold extends losses as dollar firms ahead of US inflation data", "source": "Reuters"},
        {"title": "Oil prices slip on demand concerns", "source": "Bloomberg"},
        {"title": "Gold drops below $3,500 on Fed hike bets", "source": "Reuters"},
        {"title": "IEA accelerates release of 20M barrels of diesel reserves", "source": "Reuters"},
        {"title": "Iran intensifies attacks on tankers in Strait of Hormuz", "source": "Financial Times"},
        {"title": "Aktienmarkt heute: Öl springt, Dow gibt nach wegen neuem Tanker-Angriff", "source": "Wall Street Journal"},
        {"title": "US CPI inflation rises 3.7% YoY, beating estimates", "source": "Wall Street Journal"},
        {"title": "ECB raises rates 25 bps to curb inflation", "source": "Bloomberg"},
    ]
    result = rank_headlines(headlines)
    selected_titles = [item["title"] for item in result["must_read"]]
    assert "Gold extends losses as dollar firms ahead of US inflation data" not in selected_titles
    assert "Oil prices slip on demand concerns" not in selected_titles
    assert "Gold drops below $3,500 on Fed hike bets" not in selected_titles
    commodity_slots = [
        item for item in result["must_read"] if item.get("_commodity_disposition") in {"shock", "incidental"}
    ]
    assert len(commodity_slots) <= 1


def test_filler_excluded_while_institutional_macro_and_energy_deal_handled():
    headlines = [
        {"title": "Bin ich schon reich? Dieser Rechner liefert die Antwort", "source": "Handelsblatt"},
        {"title": "Wie Gutverdiener ihr Altersvorsorgedepot noch besser machen", "source": "Handelsblatt"},
        {"title": "22 Aktien von Unternehmen mit enormem Umsatzwachstum", "source": "MarketWatch"},
        {"title": "Peter Schiff: Jetzt könnten Aktien, Banken und Immobilien abstürzen", "source": "Wallstreet Online"},
        {"title": "Bitcoin verliert weiter – und könnte unter 50.000 Dollar rutschen", "source": "Handelsblatt"},
        {"title": "JPMorgan expects three Fed rate hikes as inflation persists", "source": "Reuters"},
        {"title": "Goldman Sachs pushes Fed hike forecast to January", "source": "Reuters"},
        {"title": "Diamondback closes $5B Permian drilling deal", "source": "Financial Times"},
    ]
    result = rank_headlines(headlines)
    all_titles = [item["title"] for item in result["must_read"] + result["scan"]]
    assert "Bin ich schon reich? Dieser Rechner liefert die Antwort" not in all_titles
    assert "Wie Gutverdiener ihr Altersvorsorgedepot noch besser machen" not in all_titles
    assert "22 Aktien von Unternehmen mit enormem Umsatzwachstum" not in all_titles
    assert "Peter Schiff: Jetzt könnten Aktien, Banken und Immobilien abstürzen" not in all_titles
    assert "Bitcoin verliert weiter – und könnte unter 50.000 Dollar rutschen" not in all_titles
    assert "JPMorgan expects three Fed rate hikes as inflation persists" in all_titles
    assert "Goldman Sachs pushes Fed hike forecast to January" in all_titles
    diamondback = next(item for item in result["must_read"] + result["scan"] if "Diamondback" in item["title"])
    assert diamondback["_commodity_disposition"] == "energy_company"
    assert diamondback["_pure_company_specific"] is True


def test_german_macro_and_payrolls_outrank_non_shock_oil_and_energy_deals():
    weights = {"market_impact": 0.4, "novelty": 0.2, "breadth": 0.2, "credibility": 0.1, "diversity": 0.1}
    de_gdp = {"title": "Deutsche Konjunktur: BIP schrumpft im dritten Quartal", "source": "Tagesschau"}
    payrolls = {"title": "US payrolls add 250,000 jobs, unemployment falls to 3.9%", "source": "Reuters"}
    oil_wrap = {"title": "Latest Oil Market News and Analysis for Dec. 22", "source": "Bloomberg"}
    energy_deal = {"title": "Diamondback closes $5B Permian drilling deal", "source": "Financial Times"}
    norway_fund = {"title": "Norwegens Ölfonds erzielt Vergleich mit KPMG", "source": "Wall Street Journal"}

    s_gdp = calculate_score(de_gdp, weights, {})
    s_payrolls = calculate_score(payrolls, weights, {})
    s_oil = calculate_score(oil_wrap, weights, {})
    s_deal = calculate_score(energy_deal, weights, {})
    calculate_score(norway_fund, weights, {})

    assert "macro" in de_gdp["_categories"]
    assert "macro" in payrolls["_categories"]
    assert s_gdp > s_oil
    assert s_payrolls > s_oil
    assert s_gdp > s_deal
    assert norway_fund["_commodity_disposition"] == "none"


def test_event_level_deduplication_keeps_highest_scored_item():
    headlines = [
        {"title": "BlackRocks Rieder zur Fed-Leitzinserhöhung und Inflation", "source": "MarketWatch"},
        {"title": "BlackRocks Rieder sieht durch Fed-Leitzinserhöhung und Inflation keinen Stress", "source": "Bloomberg"},
        {"title": "US CPI inflation rises 3.7% YoY, beating estimates", "source": "Reuters"},
        {"title": "Fed rate hike call seen tight as US CPI inflation rises 3.7%", "source": "MarketWatch"},
    ]
    result = rank_headlines(headlines)
    selected = result["must_read"]
    assert len(selected) == 2
    rieder = [h for h in selected if "Rieder" in h["title"]]
    cpi = [h for h in selected if "CPI" in h["title"]]
    assert len(rieder) == 1
    assert rieder[0]["source"] == "Bloomberg"
    assert len(cpi) == 1
    # MarketWatch mentions Fed rate hike + CPI + inflation (strictly higher impact score than CPI-only Reuters).
    assert cpi[0]["source"] == "MarketWatch"


def test_quiet_day_backfills_clean_demoted_items_never_excluded_filler():
    headlines = [
        {"title": "Fed signals rate cut path", "source": "Reuters"},
        {"title": "ECB raises rates 25 bps to curb inflation", "source": "Financial Times"},
        {"title": "S&P 500 rallies on broad tech rebound", "source": "Wall Street Journal"},
        {"title": "Apple launches new chip lineup", "source": "CNBC"},
        {"title": "Diamondback closes $5B Permian drilling deal", "source": "MarketWatch"},
        {"title": "Bin ich schon reich? Dieser Rechner liefert die Antwort", "source": "Handelsblatt"},
        {"title": "Latest Oil Market News and Analysis for Dec. 22", "source": "Bloomberg"},
        {"title": "Gold extends losses ahead of US inflation data", "source": "Bloomberg"},
    ]
    result = rank_headlines(headlines)
    titles = [item["title"] for item in result["must_read"]]
    assert len(titles) == 5
    assert "Diamondback closes $5B Permian drilling deal" in titles
    assert "Bin ich schon reich? Dieser Rechner liefert die Antwort" not in titles
    assert "Latest Oil Market News and Analysis for Dec. 22" not in titles
    assert "Gold extends losses ahead of US inflation data" not in titles


def test_all_excluded_headlines_return_empty_with_policy_applied():
    headlines = [
        {"title": "Latest Oil Market News and Analysis for Dec. 22", "source": "Bloomberg"},
        {"title": "Bin ich schon reich? Dieser Rechner liefert die Antwort", "source": "Handelsblatt"},
    ]
    result = rank_headlines(headlines)
    assert result["must_read"] == []
    assert result["scan"] == []
    assert result["policy_applied"] is True


def test_routine_recap_cannot_knock_out_same_event_shock_or_clean_story():
    headlines = [
        {"title": "Oil falls 3% as traders weigh Fed rate hike and inflation", "source": "Bloomberg"},
        {"title": "Fed rate hike weighs as oil traders eye OPEC output cut", "source": "Reuters"},
        {"title": "Gold drops as Fed rate hike bets push dollar higher", "source": "Bloomberg"},
        {"title": "Dollar hits two-year high on Fed rate hike bets", "source": "Reuters"},
    ]
    result = rank_headlines(headlines)
    titles = [item["title"] for item in result["must_read"]]
    assert "Fed rate hike weighs as oil traders eye OPEC output cut" in titles
    assert "Dollar hits two-year high on Fed rate hike bets" in titles


def test_description_commodity_mentions_do_not_drop_macro_or_starve_shock_cap():
    headlines = [
        {"title": "Markets brace for turbulent week ahead of payrolls", "description": "Oil and gold traders watch jobs.", "source": "Reuters"},
        {"title": "Trump announces new reciprocal tariffs on EU goods", "description": "Higher energy costs and oil prices weighed.", "source": "Bloomberg"},
        {"title": "US CPI inflation rises 3.7% YoY", "description": "Gasoline prices edged up.", "source": "Wall Street Journal"},
        {"title": "ECB raises rates 25 bps to curb inflation", "description": "Crude oil remains elevated.", "source": "Financial Times"},
        {"title": "Iran intensifies attacks on oil tankers", "description": "Supply risks rise.", "source": "Reuters"},
    ]
    result = rank_headlines(headlines)
    titles = [item["title"] for item in result["must_read"]]
    assert len(titles) == 5
    assert "Iran intensifies attacks on oil tankers" in titles


def test_basis_points_and_border_dispute_not_treated_as_energy_company():
    weights = {"market_impact": 0.4, "novelty": 0.2, "breadth": 0.2, "credibility": 0.1, "diversity": 0.1}
    ezb = {"title": "EZB senkt Leitzins um 25 bp", "source": "Handelsblatt"}
    fed = {"title": "Fed cuts rates by 50 bp", "source": "Reuters"}
    guyana = {"title": "Venezuela escalates Guyana border dispute", "source": "Bloomberg"}
    for item in (ezb, fed, guyana):
        calculate_score(item, weights, {})
    assert ezb["_commodity_disposition"] == "none"
    assert fed["_commodity_disposition"] == "none"
    assert guyana["_commodity_disposition"] == "none"
    assert ezb["_pure_company_specific"] is False
    assert fed["_pure_company_specific"] is False


def test_outlet_suffix_stripping_preserves_pipe_clauses():
    from headline_policy import commodity_disposition, exclusion_reason, get_default_policy

    policy = get_default_policy()
    assert exclusion_reason("Crash warning | Peter Schiff", policy) == "personal_finance_or_hype"
    assert exclusion_reason("Market Wrap | Latest Oil Market News and Analysis for Dec. 22", policy) == "daily_roundup"
    assert commodity_disposition("Oil rises | OPEC announces output cut", "", policy) == "shock"
    assert "equity_broad" not in classify_category("US sanctions on Iran - Wall Street Journal")


def test_german_commodity_compounds_and_attack_patterns():
    from headline_policy import commodity_disposition, get_default_policy

    policy = get_default_policy()
    assert commodity_disposition("Goldpreis fällt unter 3.500 Dollar", "", policy) == "routine"
    assert commodity_disposition("Silberpreis steigt auf Rekordhoch", "", policy) == "routine"
    assert commodity_disposition("Kupferpreis gibt nach", "", policy) == "routine"
    assert commodity_disposition("Ölpreisanstieg bremst Dax", "", policy) == "routine"
    assert commodity_disposition("EU beschließt Ölembargo gegen Russland", "", policy) == "shock"
    assert commodity_disposition("Exxon: Oil prices slip on demand concerns", "", policy) == "routine"
    assert commodity_disposition("S&P 500 and Dow drop 2% as oil surges past $100 amid recession fears", "", policy) == "incidental"
    assert commodity_disposition("Tanker stocks hit record high", "", policy) != "shock"
    assert commodity_disposition("Iran intensifies attacks on oil tankers", "", policy) == "shock"
    assert "company_specific" not in classify_category("OPEC agrees to production deal")


def test_single_company_stock_titles_do_not_get_equity_broad():
    for title in (
        "Apple stock drops 3% on weak guidance",
        "Nvidia shares jump after earnings",
        "Tesla-Aktien fallen nach Quartalszahlen",
    ):
        cats = classify_category(title)
        assert "equity_broad" not in cats, f"{title} misclassified as {cats}"
        assert "company_specific" in cats


def test_conflicting_entity_dedupe_guard_keeps_distinct_macro_events():
    headlines = [
        {"title": "Fed signals rate hike pause in December", "source": "Reuters"},
        {"title": "ECB signals rate hike pause in March", "source": "Financial Times"},
        {"title": "US payrolls beat estimates in October", "source": "Bloomberg"},
        {"title": "US CPI inflation beat estimates in October", "source": "Wall Street Journal"},
        {"title": "China inflation rises 0.5% this year", "source": "Reuters"},
        {"title": "Japan inflation rises 3.1% this year", "source": "Bloomberg"},
    ]
    result = rank_headlines(headlines)
    assert result["after_dedupe"] == 6


def test_source_cap_does_not_starve_must_read_when_outlet_has_two_shocks():
    headlines = [
        {"title": "OPEC cuts output amid war and sanctions", "source": "Reuters"},
        {"title": "Iran intensifies attacks on oil tankers in Strait of Hormuz", "source": "Reuters"},
        {"title": "S&P 500 falls 1.2% on broad tech selloff", "source": "Reuters"},
        {"title": "Fed signals rate hike path", "source": "Bloomberg"},
        {"title": "ECB raises rates 25 bps to curb inflation", "source": "Bloomberg"},
        {"title": "US CPI inflation rises 3.7% YoY", "source": "Wall Street Journal"},
    ]
    result = rank_headlines(headlines)
    titles = [item["title"] for item in result["must_read"]]
    assert len(titles) == 5
    assert "S&P 500 falls 1.2% on broad tech selloff" in titles
    assert sum(1 for item in result["must_read"] if item.get("_commodity_disposition") == "shock") == 1


def test_backfill_category_order_runs_for_subthreshold_clean_items():
    headlines = [
        {"title": "Fed signals rate cut path", "source": "Reuters"},
        {"title": "ECB raises rates 25 bps to curb inflation", "source": "Financial Times"},
        {"title": "S&P 500 rallies on broad tech rebound", "source": "Wall Street Journal"},
        {"title": "US CPI inflation rises 3.7% YoY", "source": "Bloomberg"},
        {"title": "Diamondback closes $5B Permian drilling deal", "source": "MarketWatch"},
        {"title": "Local regional bank updates branch hours", "source": "SmallBlog"},
    ]
    result = rank_headlines(headlines, {"must_read_min_score": 0.55})
    titles = [item["title"] for item in result["must_read"]]
    assert len(titles) == 5
    assert "Local regional bank updates branch hours" in titles
    assert "Diamondback closes $5B Permian drilling deal" not in titles


def test_crypto_macro_exempt_and_partial_config_deep_merge():
    from headline_policy import exclusion_reason, get_default_policy

    policy = get_default_policy()
    assert exclusion_reason("Bitcoin drops below $50,000", policy) == "personal_finance_or_hype"
    assert exclusion_reason("Fed warns on crypto regulation risks", policy) is None

    headlines = [
        {"title": "Bin ich schon reich? Dieser Rechner liefert die Antwort", "source": "Handelsblatt"},
        {"title": "Gold extends losses ahead of US inflation data", "source": "Reuters"},
        {"title": "Fed signals rate cut path", "source": "Bloomberg"},
    ]
    result = rank_headlines(headlines, {"exclusions": {"daily_roundups": []}})
    titles = [item["title"] for item in result["must_read"] + result["scan"]]
    assert titles == ["Fed signals rate cut path"]


def test_missing_or_corrupt_policy_file_warns_and_marks_unapplied(tmp_path, capsys):
    from headline_policy import compile_policy, load_policy_dict

    missing = load_policy_dict(tmp_path / "missing.json")
    assert missing == {}
    assert compile_policy(missing).has_rules is False
    bad = tmp_path / "bad.json"
    bad.write_text("{not-json", encoding="utf-8")
    assert load_policy_dict(bad) == {}
    err = capsys.readouterr().err
    assert "Failed to load headline policy" in err
