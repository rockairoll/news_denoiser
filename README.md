# News Denoiser

**Read this in other languages: [Русский](README.ru.md)**

---

**AI-Powered News Filtering. Cut Through the Noise. Get Only What Matters.**

Stop reading 100 articles. Get only the 5-10 that actually matter to YOU.

Every day there are **hundreds** of new articles on your topics. 90% are duplicates, irrelevant, or clickbait.

**News Denoiser uses AI to:**
1. Collect all news on YOUR topics (AI, crypto, fitness, fashion - anything)
2. Remove duplicates and filter by YOUR criteria
3. Select only 5-10 articles that are 100% relevant to YOU
4. Summarize them and send to your Telegram

**Result**: Instead of scrolling for hours, you read 10 summaries in 5 minutes and stay fully informed.

**This is a real, working application** that you can use right now. Install it, configure for your interests, and get daily news digests.

**ALSO** - it's structured as a learning project. Every module is documented, every component explained step-by-step. You can use it as-is OR learn from it to build your own AI applications.

## What You'll Learn

This project demonstrates:
- **LLM Integration**: How ChatGPT is actually used in production (not just API calls in a notebook)
- **Multi-stage Pipelines**: Breaking complex tasks into stages with status tracking
- **Database Design**: SQLAlchemy ORM with real workflow (pending → parsed → filtered → summarized → sent)
- **Web Scraping**: Extracting content from websites with fallbacks and error handling
- **Telegram Bots**: Building automated messaging systems
- **Configuration**: Managing settings, API keys, and environment variables properly
- **Production Code**: Error handling, retries, logging, parallel processing

## How It Works

The system runs through 5 automated stages:

**Stage 1: RSS Fetching** → Collects news from Google News
**Stage 2: Content Parsing** → Extracts full article text from websites
**Stage 3: LLM Filtering** → AI selects only the most relevant articles
**Stage 4: LLM Summarization** → AI generates brief summaries
**Stage 5: Telegram Delivery** → Sends the digest to your phone

Each article flows through these stages, updating its status in the database:
```
pending → parsed → filtered → summarized → sent
```

## Project Structure

```
news_denoiser/
├── app/
│   ├── config.py              # Loads settings from .env
│   ├── database.py            # Database models (SQLAlchemy)
│   ├── rss_fetcher.py         # Stage 1: Collects RSS feeds
│   ├── content_parser.py      # Stage 2: Extracts article content
│   ├── llm_processor.py       # Stage 3-4: AI filtering & summarization
│   ├── telegram_sender.py     # Stage 5: Sends to Telegram
│   ├── pipeline.py            # Orchestrates all stages
│   └── monitor.py             # Tracks metrics and costs
│
├── prompts/
│   ├── filter.txt             # Prompt for AI filtering
│   └── summary.txt            # Prompt for AI summarization
│
├── tests/                     # Test files for each component
├── main.py                    # Application entry point
├── .env                       # Your configuration (create this)
├── .env.example               # Configuration template
└── requirements.txt           # Python dependencies
```

## Quick Start

### 1. Installation

```bash
# Clone the repository
git clone <repository-url>
cd news_denoiser

# Create virtual environment
python3 -m venv venv

# Activate it
source venv/bin/activate  # Mac/Linux
# or
venv\Scripts\activate     # Windows

# Install dependencies
pip install -r requirements.txt
```

### 2. Get API Keys

**OpenAI API Key** (for AI processing):
1. Go to https://platform.openai.com/api-keys
2. Create a new key
3. Copy it (you'll need it in configuration)

**Telegram Bot** (for receiving digests):
1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow instructions
3. Copy the bot token (looks like `123456:ABC-DEF...`)
4. Send `/start` to your new bot
5. Get your chat ID: visit `https://api.telegram.org/bot<YOUR_BOT_TOKEN>/getUpdates`
6. Copy the `"id"` value from the response

### 3. Configure

```bash
# Copy example configuration
cp .env.example .env

# Edit the file
nano .env  # or use any text editor
```

**Minimum required settings**:
```bash
# What topics to track
TOPICS=Artificial Intelligence

# OpenAI API
LLM_API_KEY=your_openai_api_key_here

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here
```

### 4. Run

```bash
# Test run (executes once and exits)
python main.py
```

If everything is configured correctly, you'll see:
- RSS articles being downloaded
- Content being extracted
- AI filtering and summarizing
- Digest sent to your Telegram!

## Configuration Guide

All settings are in the `.env` file. Here's what you can customize:

### Topics to Track

```bash
TOPICS=Artificial Intelligence,Machine Learning,Data Science
```

**What it does**: Defines what news to search for (comma-separated).

**Examples**:
- Finance: `TOPICS=Stock Market,Cryptocurrency,Real Estate`
- Health: `TOPICS=Nutrition,Fitness,Mental Health`
- Tech: `TOPICS=iPhone,MacBook,iOS`
- Personal: `TOPICS=Python Programming,Startup News,Remote Work`

### Search Language

```bash
LANGUAGE=en
```

**What it does**: Which language news to search for.

**Options**: `en` (English), `ru` (Russian), `es` (Spanish), `de` (German)

### Output Language

```bash
OUTPUT_LANGUAGE=en
```

**What it does**: Which language to use for summaries.

**Use case**: You can search English news (`LANGUAGE=en`) but get summaries in Russian (`OUTPUT_LANGUAGE=ru`).

### How Many Articles

```bash
TOP_NEWS_COUNT=10
```

**What it does**: How many articles the AI will select after filtering.

**Tip**: Start with 5-10. More articles = higher AI costs.

### Time Period

```bash
TIME_PERIOD=1d
```

**What it does**: How far back to search for news.

**Options**: `1d` (last 24 hours), `7d` (last week), `30d` (last month)

### Schedule

```bash
MODE=once
```

**Options**:
- `once`: Run one time and exit (good for testing)
- `schedule`: Run daily at specified time

```bash
SEND_TIME=09:00
```

**What it does**: When to send the digest (24-hour format).

**Example**: Set `SEND_TIME=08:00` to receive news at 8 AM every morning.

## Customizing for YOUR Interests

The magic happens in `SELECTION_CRITERIA` - this tells the AI what kind of news YOU care about.

### Example 1: Stock Trading

Edit `.env`:

```bash
SELECTION_CRITERIA=Target audience: day trader

Priorities:
- Market-moving news (earnings, Fed announcements, geopolitics)
- Pre-market and after-hours movers
- Sector rotation signals
- Unusual volume or price action

Quality criteria:
- Factual reporting from Bloomberg, Reuters, CNBC
- Timely (within 4 hours)
- Clear market impact
- No opinion pieces
```

Then set:
```bash
TOPICS=Stock Market,SPY,Nasdaq,Treasury Bonds
```

### Example 2: Fitness & Nutrition

```bash
SELECTION_CRITERIA=Target audience: fitness enthusiast

Priorities:
- New exercise research and workout methods
- Nutrition science and diet trends
- Supplement research and reviews
- Recovery and injury prevention
- Athletic performance optimization

Quality criteria:
- Science-backed information
- Practical, actionable advice
- Reputable sources (research papers, certified trainers)
- No fad diets or pseudoscience
```

Then set:
```bash
TOPICS=Fitness,Nutrition,Bodybuilding,Marathon Training
LANGUAGE=en
OUTPUT_LANGUAGE=en
```

### Example 3: Beauty & Fashion

```bash
SELECTION_CRITERIA=Target audience: beauty and fashion enthusiast

Priorities:
- New product launches (makeup, skincare, haircare)
- Fashion trends and runway shows
- Celebrity beauty looks and tutorials
- Brand collaborations and limited editions
- Ingredient breakthroughs in skincare

Quality criteria:
- Reputable beauty publications (Vogue, Allure, Elle)
- Professional reviews and swatches
- Trend analysis from fashion weeks
- New and innovative products only
```

Then set:
```bash
TOPICS=Makeup,Skincare,Fashion Trends,Nail Art
LANGUAGE=en
OUTPUT_LANGUAGE=en
```

### Example 4: Crypto Trading

```bash
SELECTION_CRITERIA=Target audience: cryptocurrency trader

Priorities:
- Token launches and airdrops
- Exchange listings and delistings
- Regulatory news and government actions
- DeFi protocol updates
- Whale movements and on-chain data

Quality criteria:
- Reliable crypto news sources (CoinDesk, CoinTelegraph)
- Verified information (no rumors)
- Market impact potential
- Time-sensitive news
```

Then set:
```bash
TOPICS=Bitcoin,Ethereum,Crypto Regulation,DeFi
```

## Understanding the Pipeline

### Stage 1: RSS Fetching
**File**: `app/rss_fetcher.py`

Connects to Google News RSS and downloads article links based on your topics.

**Result**: Articles saved to database with status `pending`

### Stage 2: Content Parsing
**File**: `app/content_parser.py`

Visits each article URL and extracts the full text (not just the headline).

**How it works**:
1. Resolves shortened Google News URLs to real article URLs
2. Downloads the webpage
3. Extracts main article text using two methods:
   - Primary: newspaper3k library
   - Fallback: BeautifulSoup (if first method fails)
4. Requires minimum 100 characters to consider content valid

**Result**: Articles with extracted text get status `parsed`

**Configuration**:
```bash
MAX_WORKERS=6  # How many articles to process in parallel
```

More workers = faster, but uses more CPU/network.

### Stage 3: LLM Filtering
**File**: `app/llm_processor.py`
**Prompt**: `prompts/filter.txt`

Sends article previews (first 1000 characters) to AI, which selects the most relevant ones based on your `SELECTION_CRITERIA`.

**How it works**:
1. Loads all articles with status `parsed`
2. Creates preview of each article (saves AI costs)
3. Sends all previews + your criteria to ChatGPT
4. AI returns IDs of top N articles
5. Selected articles → status `filtered`
6. Others → status `rejected`

**Configuration**:
```bash
FILTER_CHAR_LIMIT=1000      # How many chars to send per article
TOP_NEWS_COUNT=10            # How many articles to select
LLM_FILTER_MODEL=gpt-4o-mini # Which AI model to use
```

**Cost optimization**: Use `gpt-4o-mini` for filtering (cheapest model).

### Stage 4: LLM Summarization
**File**: `app/llm_processor.py`
**Prompt**: `prompts/summary.txt`

Sends full article text to AI to generate a summary in your preferred language.

**How it works**:
1. Loads all articles with status `filtered`
2. For each article, sends full text to ChatGPT
3. AI returns: translated title + brief summary
4. Saves summary to database
5. Article → status `summarized`

**Configuration**:
```bash
OUTPUT_LANGUAGE=en          # Language for summaries
LLM_SUMMARY_MODEL=gpt-4o-mini # Which AI model to use
```

**Tip**: You can use a better model here (like `gpt-4`) for higher quality summaries, since you're only processing ~10 articles.

### Stage 5: Telegram Delivery
**File**: `app/telegram_sender.py`

Formats all summarized articles into a digest and sends to your Telegram.

**Message format**:
```
📰 Top 10 news: Artificial Intelligence
08.11.2025

1. OpenAI releases GPT-5
Brief summary of the article...
[Read more](link)

2. Google's new AI chip
Brief summary...
[Read more](link)
```

**Configuration**:
```bash
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

**Result**: Articles → status `sent`, saved to history table.

### Admin Alerts (Optional)

Get notifications about pipeline status directly to your Telegram.

```bash
ALERTS_ENABLED=true
ADMIN_TELEGRAM_CHAT_ID=your_chat_id_here
```

**What it does**: Sends you alerts when pipeline completes or fails.

**Two types of alerts**:

1. **Success alerts** (✅):
   - Pipeline completion time
   - Execution duration
   - Statistics: fetched → filtered → sent
   - When schedule mode: time of next run

2. **Error alerts** (🚨):
   - LLM API failures after all retries
   - Telegram delivery errors
   - Pipeline crashes
   - Database connection errors

**Example success message**:
```
✅ Pipeline Completed
Time: 2025-11-08 19:19:20
Duration: 11s
Topics: Artificial Intelligence
Stats: 1 fetched → 0 filtered → 0 sent
```

**Example error message**:
```
🚨 ERROR: LLM Filter
Time: 2025-11-08 19:30:15
Topic: AI
Error: LLM API unavailable after 3 retries
```

## Advanced Customization

### Change What AI Selects

Edit `SELECTION_CRITERIA` in `.env` to tell AI what matters to you.

**Template**:
```bash
SELECTION_CRITERIA=Target audience: [who you are]

Priorities:
- [what's most important]
- [second priority]
- [third priority]

Quality criteria:
- [what makes a good article]
- [what to avoid]
```

### Change How AI Summarizes

Edit `prompts/summary.txt` to control summary style.

**Current format**: Brief 2-4 sentence summary.

**Example modifications**:
```
# For bullet points instead
Summarize this article as a bulleted list:
- Main point 1
- Main point 2
- Main point 3

# For one-line summaries
Summarize this article in exactly one sentence.

# For detailed summaries
Provide a detailed summary covering:
1. What happened
2. Why it matters
3. What to do about it
```

### Adjust Performance

**Faster processing** (but more resource usage):
```bash
MAX_WORKERS=10  # Process more articles in parallel
```

**Lower AI costs**:
```bash
TOP_NEWS_COUNT=5           # Fewer articles to summarize
FILTER_CHAR_LIMIT=500      # Send less text to AI
LLM_FILTER_MODEL=gpt-4o-mini   # Cheapest model
LLM_SUMMARY_MODEL=gpt-4o-mini  # Cheapest model
```

**Better quality**:
```bash
LLM_SUMMARY_MODEL=gpt-4    # Better model for summaries
```

### Database Cleanup

```bash
CLEANUP_ENABLED=true
CLEANUP_DAYS=30
```

**What it does**: Automatically deletes articles older than 30 days to keep database small.

## Monitoring

### Check What's Happening

```bash
# View database contents
sqlite3 news_denoiser.db

# Count articles by status
SELECT status, COUNT(*) FROM news_articles GROUP BY status;
```

Example output:
```
pending|5
parsed|45
filtered|10
rejected|35
summarized|10
sent|100
```

### Estimate Costs

The system logs token usage. Approximate costs with `gpt-4o-mini`:
- **Filtering**: ~$0.001 per 100 articles
- **Summarizing**: ~$0.002 per 10 articles
- **Total per day**: ~$0.01-0.05

With `gpt-4` for summarization:
- **Total per day**: ~$0.10-0.30

### Enable Debug Logging

Edit `main.py` line 30:
```python
level=logging.DEBUG  # Change from INFO
```

You'll see detailed logs of every operation.

## Testing

```bash
# Run specific tests
python tests/test_rss_fetcher.py
python tests/test_content_parser.py
python tests/test_llm_processor.py

# Run all tests
python -m pytest tests/
```

## Docker Deployment

Run the application in Docker for easier deployment and portability.

### Quick Start with Docker

```bash
# 1. Make sure you have .env file configured
cp .env.example .env
# Edit .env with your API keys

# 2. Build and run with docker-compose
docker-compose up -d

# 3. View logs
docker-compose logs -f

# 4. Stop the container
docker-compose down
```

### Manual Docker Commands

```bash
# Build image
docker build -t news-denoiser .

# Run container (once mode)
docker run --rm --env-file .env news-denoiser

# Run container (schedule mode) with volume for database
docker run -d \
  --name news-denoiser \
  --env-file .env \
  -v $(pwd)/data:/app/data \
  --restart unless-stopped \
  news-denoiser
```

### Docker Notes

- Database is stored in `./data/` volume for persistence
- Container restarts automatically unless stopped manually
- Uses only 256-512MB RAM
- Single container handles all stages (RSS, parsing, LLM, Telegram)

## Troubleshooting

### "No articles parsed successfully"

**Cause**: Websites blocking requests or timeouts.

**Fix**:
1. Increase retries: `MAX_RETRIES=5` in `.env`
2. Reduce workers: `MAX_WORKERS=3`

### "LLM returned wrong number of articles"

**Cause**: Database has old articles from previous runs.

**Fix**: Clear database:
```bash
rm news_denoiser.db
python main.py
```

Or enable auto-cleanup:
```bash
CLEANUP_ENABLED=true
CLEANUP_DAYS=7
```

### "Nothing sent to Telegram"

**Cause**: Wrong bot token or chat ID.

**Fix**:
1. Test your bot: send `/start` to it in Telegram
2. Double-check token has no extra spaces
3. Get chat ID properly from `/getUpdates` endpoint

### "Rate limit exceeded"

**Cause**: Too many AI requests too fast.

**Fix**: Reduce `TOP_NEWS_COUNT` or add delays between requests.

## Key Concepts Demonstrated

Pipeline architecture • Database ORM with SQLAlchemy • Status workflow tracking • LLM API integration • Prompt engineering • Parallel processing with ThreadPoolExecutor • Error handling and retries • Configuration management • Web scraping • Telegram Bot API • Testing

## Ideas for Your Project

You can adapt this for your needs:

**Feature Extensions:**
- Multi-language support (same news in different languages)
- Sentiment analysis (bullish/bearish indicators for finance)
- Alert system (urgent news sent immediately)
- Web dashboard (browse article history)
- Multiple channels (different topics to different Telegram channels)
- Email delivery instead of Telegram
- RSS output (generate your own filtered feed)
- Custom sources (add specific websites beyond Google News)

**Production Improvements:**
- Task queue (Celery/RQ for background processing)
- Rate limiting (protect APIs from overuse)
- Caching (Redis for faster repeated requests)
- Monitoring and alerts (track errors and performance)
- Database migrations (Alembic for schema changes)
- Better parsing (Playwright/Selenium for JavaScript-heavy sites)
- Horizontal scaling (multiple workers)
- API endpoints (REST API for external access)

**Note:** This is an educational project optimized for personal use (1-10 users). For production systems with thousands of users, you'd need significant architectural changes: load balancing, distributed task queues, caching layers, proper monitoring, and infrastructure as code.

## License

**Non-Commercial Use Only**

This project is free for:
- Personal use
- Learning and education
- Portfolio and demonstration

**Commercial use is NOT permitted** without explicit permission.

If you want to use this commercially, please contact the author.
