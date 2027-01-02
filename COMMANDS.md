# Finance News — Full Command Reference

## Briefing Generation

```bash
# Morning briefing (English is default)
finance-news briefing --morning

# Evening briefing with WhatsApp delivery
finance-news briefing --evening --send --group "Market Briefing"

# German language option
finance-news briefing --morning --lang de

# Analysis style (more detailed)
finance-news briefing --style analysis

# Explicit manual DS4 run (scheduled workflows never pass this override)
finance-news briefing --style analysis --model ds4
```

## Market Data

```bash
# Market overview (indices + top headlines)
finance-news market

# JSON output for processing
finance-news market --json
finance-news market --lang de --json
```

Market scans use a rolling 24-hour publication window, including weekends. The German source list also covers German outlets. Each story has the feed's original `date` and Unix `published_at`. `fetched_at` includes a UTC offset. Use it only for the retrieval time. Quote dates are separate.

An enabled source can have no qualifying headlines. The scan tries its configured `fallback` feed under the same deadline and freshness rules. For WSJ this means US Business when Markets has no recent stories. Yahoo Finance headlines come through Google News. `sources_without_recent_headlines` lists sources checked without usable results, including retrieval failures. Omit them from attribution.

## Portfolio Management

```bash
finance-news portfolio-list                                              # List portfolio
finance-news portfolio-add NVDA --name "NVIDIA Corporation" --category Tech
finance-news portfolio-remove TSLA                                       # Remove stock
finance-news portfolio-import ~/my_stocks.csv                            # Import from CSV
finance-news portfolio-create                                            # Interactive setup
```

### Portfolio CSV Format

Location: `$PORTFOLIOS_DIR/watchlists/portfolio.csv` when `PORTFOLIOS_DIR` is set,
otherwise `config/portfolio.csv` in the skill checkout. The shipped
`config/portfolio.csv.example` is header-only; a missing or header-only file
is an empty watchlist and the briefing omits its portfolio section.

```csv
symbol,name,category,notes
AAPL,Apple Inc.,Tech,Core holding
NVDA,NVIDIA Corporation,Tech,AI play
MSFT,Microsoft Corporation,Tech,
```

## Ticker News

```bash
finance-news news AAPL
finance-news news TSLA
```

## Configuration

**Sources:** `~/clawd/skills/finance-news/config/config.json` (legacy fallback: `config/sources.json`) — RSS feeds, market indices by region, and language settings.

## Cron Jobs

### Setup via OpenClaw

```bash
# Add morning briefing cron job
openclaw cron add --schedule "30 6 * * 1-5" \
  --timezone "America/Los_Angeles" \
  --command "bash ~/clawd/skills/finance-news/cron/morning.sh"

# Add evening briefing cron job
openclaw cron add --schedule "0 13 * * 1-5" \
  --timezone "America/Los_Angeles" \
  --command "bash ~/clawd/skills/finance-news/cron/evening.sh"
```

Verify cron jobs are registered and test a dry-run:

```bash
openclaw cron list
bash ~/clawd/skills/finance-news/cron/morning.sh  # Manual test run
```

### Manual Cron (crontab)

```cron
# Morning briefing (6:30 AM PT, weekdays)
30 6 * * 1-5 bash ~/clawd/skills/finance-news/cron/morning.sh

# Evening briefing (1:00 PM PT, weekdays)
0 13 * * 1-5 bash ~/clawd/skills/finance-news/cron/evening.sh
```
