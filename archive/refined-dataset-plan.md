# The refined S&P 500 dataset: complete plan

Written 2026-11-11 from the whole conversation of 2026-11-10 and 2026-11-11, read from its first message to its last, and from the measurements made in it. It gathers every decision, wish, finding and open point about this dataset in one place. `archive/PLAN.md` stays the design of DOKIMOS as a whole; this file is the plan for one piece of it.

Each item carries a status:

- **Decided**: you said so, or agreed. The plan decision is named where one exists (D87 to D93).
- **Proposed**: my proposal, not yet confirmed by you.
- **Open**: needs your word. All open points are listed again in part 11.

Numbers are measured on the raw files unless a line says "last build", which means the build of 2026-11-07 to 2026-11-09 that was reset.

**One word used throughout: "marked".** It always means that the row gets an entry in its `doubts` column (part 5). There is no other column for marks.

---

## 1. What is being built

| | | Status |
|---|---|---|
| What | S&P 500 members and SPY: one-minute bars, daily bars, corporate actions, index membership, and which ticker meant which security | Decided (D87) |
| Which securities | every security that was a member at any time in the window, kept for its whole life in the window, also before it joined and after it left. About 595 securities under 622 tickers, plus 11 spun-off companies that were members for their first trading day only (8.2) | Decided (D80, PLAN §5) |
| Window | 2021-01-04 to 2026-03-31, 1,316 market days | Decided (D87) |
| Hours | minute bars from 04:00 to 20:00 New York time; daily bars describe the regular session | Decided |
| Name | the **refined dataset**. It is checked as far as the downloads allow. A cleaner **gold dataset** comes later, with more data, in `archive/data/gold/` | Decided (D93) |
| Folder | `archive/data/refined/sp500/`. Still only the S&P 500 and SPY | Decided (2026-11-11) |
| The old set | `archive/data/refined/us_sp500/` stays untouched as a reference until the new set replaces it. Deleting it then needs your yes | Decided |
| Built by | the data pipeline in `development/pipeline/`: extract (later), transform, load | Decided (D89) |

**Why it comes first.** The old refined set was built by scripts that are gone, carries marks nobody can read, and was never reviewed. Everything else in DOKIMOS is judged on this data.

**What it is for now.** A set that is showcasable and known to work, so the rest of the plan can be built and verified on it. More history and more sources are downloaded later; the pipeline will then get stricter checks.

**Why this window.** These are the years for which we can build such a set from two full minute sources, while still leaving enough data to test on.

---

## 2. Rules we work by

All decided by you during the conversation.

1. **One file at a time.** I explain what a file does and why, write that one file, and wait for your review.
2. **Slowly.** One source at a time, naming only the datasets in play. The number of datasets and their quirks is overwhelming otherwise.
3. **Show real data.** "What does it look like" means real columns and real rows.
4. **Explain a structure before making it.**
5. **Plain words.** No unexplained terms such as "pull" (a download) or "print" (a trade as it appears on the public feed).
6. **No fixed belief about single cases.** Whether a value is real or a fault is judged from what the sources show, and the answer can differ by dataset and period. The pipeline will process many kinds of data, so a rule written for one case does not belong in it (D88).
7. **The truth is what a trader on the day could see and do.** Where the data shows it, it is kept as it was, even if it looks odd.
8. **Sources are not equal.** Each has a stated trust. The pipeline compares them and builds the most trustworthy set it can; it cannot know more than the sources show.
9. **Nothing is dropped, filled or fixed without a record.** Every choice is kept beside its value.
10. **Checks inform, they never stop the build.** No pass or fail limits fixed in advance. Checks are added one at a time, and only those needed.
11. **Data folders hold data only.** No logs, run outputs or check folders. Parquet, not CSV.
12. **Raw files are never changed.** Hand-entered records stay in `raw/manual/` and are never merged into a download.
13. **Deleting anything in `archive/data/` needs your yes**, with the list shown first.
14. **The pipeline is well structured and can grow** to other kinds of data, such as news. Only this dataset is coded now.
15. **The build should not limit what can be done later.**
16. **Never commit or push.** One environment, `archive/infrastructure/.venv`; a library is added only when code uses it.
17. **Polars, sorted explicitly. Time is whole nanoseconds in UTC.**
18. **The explanation document** (`archive/docs/dokimos_explained.md`) gets its data chapter when this layer is built. It stands on its own, is concise and well designed, and is not a log.
19. **The last build's review** (`archive/plan-review.md` in the backup) is read before each stage. The backup may be read for findings. It is never called right without checking its data as well as its declarations.

---

## 3. Time: when a thing happened and when it was known

This is the centre of the dataset.

### 3.1 The model

Every piece of information has a value, what it is about, when it happened (`start` and `end`, equal for a single moment) and when it became known (`known_at`). A decision at time `now` may see only what has `known_at` at or before `now` (PLAN §6.1).

### 3.2 What the known time is for

- **It is a filter, not a signal.** It decides what a strategy or model is allowed to see at a moment. That works for any model and needs no learning.
- **It is not new.** Data "as it was known then" is standard practice. What DOKIMOS shows is one rule and one filter for every kind of data.
- **It cannot be dropped.** The last build's worst data bug was fixed by keeping the close's known time apart from the time it happened. Wherever the two can differ, the known time is stored (your decision, 2026-11-10).
- **A model reads the other time.** In the tests of 3.9, the time a thing happened carried the gain; the known time added nothing as an input.

### 3.3 The fields of a bar are not the same kind of fact

Decided, from your design of 2026-11-10:

- **The open and the close are events.** Each happens once. It has a time and a known time, and no start and end.
- **The high, low and volume describe a range.** They have a start, an end and a known time.
- **The high, low and volume borrow the close's known time.** This is true, not only cheaper: they are final only when the last price is in. The day's volume includes the closing auction's shares.
- **The open and close are the same kind of element** and get the same treatment. They stay in the bar's row, because every bar has exactly one of each.
- **Without these times a model would see everything as happening at the close** (your point of 2026-11-10): the close, high and low would look like the same kind of fact, which they are not.
- **This is careful engineering, not an invention.** Every bar-based tester knows the open and close are moments and the high and low a range. Writing it into the data model lets one rule cover it.

### 3.4 The designs that were considered

| # | Design | Outcome |
|---|---|---|
| 1 | One row per bar with one shared `start`, `end` and `known_at` for all fields | Wrong. It treats open, high, low and close as the same kind of fact. I proposed it twice. |
| 2 | No `known_at` column; work it out when reading | Withdrawn. The bug fix of 3.7 needs a stored known time. |
| 3 | Each field as its own row | Seven times the rows: 289 million minute bars become about 2 billion. Kept as a future form for models (3.9). |
| 4 | Separate files for opens, closes and ranges | Repeats the security and time three times and needs joining back. Parquet already stores each column apart, so reading only the opens touches only that column. |
| 5 | One row; minute bars with a written rule "time = known time" and no column | Wrong as written: the rule left nowhere to record a difference. That is the belief that caused the last build's bug. |
| 6 | One row; `open_time`, `open_known_at`, `close_time`, `close_known_at` on every row of minute and daily bars | Your design, accepted. Cost measured on one month: 8% more space with delta encoding, 50% without. |
| 7 | **Final.** Minute bars: one time and one rule. Daily bars: the two known times as columns | See 3.5. Design 6 was cut down after the check below. |

**The check that led from 6 to 7.** You asked whether a difference between "happened" and "known" ever exists inside the minute data. It cannot: both minute sources give one time per bar, the minute's start (`t` in Alpaca, `timestamp` in the second source). The four columns of design 6 would have been copies of that one time on 289 million rows. The difference exists only between the day's official open and close and the minute in which each shows up.

### 3.5 What is stored, table by table

| Table | Value | Happened | Known | Status |
|---|---|---|---|---|
| `bars_1min` | open, high, low, close, volume, trades | inside the minute `start` to `start` + 1 minute | at the minute's end. One rule for the table, no column | Decided (D90) |
| `bars_1day` | open | at the session's open, `start` | `open_known_at`, a column | Decided (D91) |
| `bars_1day` | close | at the session's close, `end` (13:00 on half days) | `close_known_at`, a column | Decided (D91) |
| `bars_1day` | high, low, volume | over `start` to `end` | `close_known_at`, borrowed | Decided |
| `corporate_actions` | a split, dividend, spin-off or exit | its ex-date or effective date | its declaration date; **left empty where no source gives one** | Decided (2026-11-11) |
| `sp500_membership` | a stay in the index | first day to last day | **left empty**: no source has announcement dates | Decided (2026-11-11) |
| `ticker_history` | a security's ticker for a stretch | first day to last day | two columns, `first_day_known_at` and `last_day_known_at`, one for each end; **left empty**, for the same reason | Decided (2026-11-11; two columns on 2026-11-13) |

- **An empty known time is never filled with a made-up one** (your choice).
- **A record with an empty known time is usable from the day it takes effect, never before** (decided 2026-11-11). By that day it has happened and is public, so nothing is guessed.
  - Example: Uber joined the S&P 500 on 2023-12-18; S&P announced it on 2023-12-01, a date none of our files has. A strategy may count Uber as a member from 2023-12-18. What it cannot do is react between 12-01 and 12-18.
  - The pipeline itself uses the index list in any case, to choose which securities go into the set.
- **A longer bar built from minutes** (5 minutes, an hour): its open is known at the end of its first minute, the rest at its end (D90).
- **A minute ends at its 59th second**, its last instant, just before the next minute starts (your reading, 2026-11-11). "Known at the minute's end" means that instant. So a decision made at a bar's end comes before the next bar's open and can fill there (3.8).
- **Feed delay is a setting of the broker, not part of the dataset** (your decision, 2026-11-11). It is the time between a trade happening and a trader seeing it on the data feed: a fraction of a second on a live feed, 15 minutes on a delayed one. The dataset says when a value appeared in the data and assumes nothing about delay. A backtest's broker adds a delay if it wants one (PLAN D94).
- **A date without a clock time** (a declaration date) counts as known at the end of that date in the market's own time zone, so it is never early. For this set that is New York, because the S&P 500 is a US market. Decided (2026-11-11).
- **Each table has a written declaration**: for every value, whether it is a moment or a range, where its time comes from, and where its known time comes from, a column or a rule. It sits in the set's legend. The layer that serves data (stage 2) hands out every value with its own times from it.
- **The two daily known times are calculated** from the minute bars, as you pointed out. They are stored so the calculation is done once and can be checked: a cache, in your word. For minute bars the filter needs no column at all: a bar is visible once its minute has ended.

The two kinds of row, with real values (Disney, 2021-03-10, New York time):

| table | security | start | end | open | high | low | close | volume | open_known_at | close_known_at |
|---|---|---|---|---|---|---|---|---|---|---|
| `bars_1min` | Disney | 15:59 | | 195.24 | 195.27 | 194.99 | 195.05 | 74,225 | | |
| `bars_1day` | Disney | 09:30 | 16:00 | 197.31 | 198.80 | 194.68 | 195.06 | 14,079,418 | 09:31 | 16:05 |

The minute row is known as a whole at 16:00. In the daily row the close happened at 16:00 and was known at 16:05.

**Why a whole minute bar is known at its end.** In a busy minute the first trade comes at once, so the open is known at the start. In a quiet minute it can come 40 seconds in, and "known at the start" would show a price early.

- 7.7% of members' regular-hours minutes have no bar at all, and 0.6% of the bars have five trades or fewer, mostly expensive, thinly traded shares (NVR, AZO, MTD).
- The cost: the open is seen up to a minute later. A strategy that decides when each bar ends loses nothing.
- For scale, the open differs from the previous minute's close by a median 1.2 to 1.8 hundredths of a percent; a whole minute moves the price by 3.3 to 4.8 (three sample months).

You agreed on 2026-11-11, hoping little is lost.

### 3.6 The day's open and close: what happens, and how the known times are found

**What happens.** The official open and close are each one auction on the share's own exchange. Ordinary trading stops at 16:00. Orders for the closing auction must be in before that (NYSE by 15:50, Nasdaq by 15:55 for an order at any price). The exchange then matches them in one trade at one price and publishes it. On the NYSE that could take minutes.

**A real day.** Disney, 2021-03-10, Alpaca's minute bars, New York time:

| minute | open | high | low | close | shares | trades |
|---|---|---|---|---|---|---|
| 15:59 | 195.24 | 195.27 | 194.99 | 195.05 | 74,225 | 1,172 |
| 16:00 | 194.96 | 195.25 | 194.96 | 195.25 | 1,024 | 26 |
| 16:02 | 195.03 | 195.04 | 195.03 | 195.04 | 403 | 22 |
| 16:03 | 195.25 | 195.25 | 195.25 | 195.25 | 228 | 28 |
| 16:04 | 195.06 | 195.06 | 194.83 | 195.06 | 1,931,072 | 80 |

The daily bar's close is 195.06. It belongs to the 16:00 auction and shows up in the 16:04 minute. So in the daily row the close happened at 16:00 and `close_known_at` is 16:05, the end of that minute.

**What a trader on the day could see and do.**

- They saw the minute bars as they came.
- They could trade during the session at those prices.
- They could send an order into the closing auction before its cut-off, without knowing the price it would get.
- After 16:00 they could trade only in thin after-hours markets.
- They could not know the close before it was published, and could not get it once the session had ended.

**How `close_known_at` is found.** In the 30 minutes from the session's close, take the busiest minute whose low-to-high range holds the official close. `close_known_at` is the end of that minute.

Tested on 2026-11-11 on every stock-day away from Alpaca's four lost dates (661,900):

| | Stock-days | Share |
|---|---|---|
| A minute is found within 10 minutes | | 99.887% |
| A minute is found within 30 minutes | 661,830 | 99.989% |
| The pick is sure: it is also the busiest minute of all after the close, and carries 1% or more of the day's volume | | 99.82% |
| The pick is doubtful: found, but not the busiest minute, or with very little volume | about 1,100 | 0.17% |
| Not found | 70 | 0.011% |

- **The found minute is the auction.** It carries a median 18.9% of the day's volume, and 5% or more on 98.56% of stock-days.
- **Why 30 minutes.** 677 closes show up more than 10 minutes late, and 661 of those picks are sure. Southwest on 2025-03-07: 13.5 million shares at 16:23, 49% of the day's volume.
- **The doubtful picks** are mostly SPY (568), which trades heavily after 16:00, and days with a large block trade after hours. They get the doubt `close_minute_uncertain`.
- **What the 70 "not found" are.**
  - On 68 of them Alpaca's daily close is not the auction's price: it repeats the last regular trade. Every other daily source gives a different close, and that one lies inside the busiest minute after the close.
  - Example, JNJ on 2022-02-24: Alpaca's daily bar says 158.24; TradingView says 158.14; the 16:02 minute traded 423,829 shares at 158.14.
  - They sit on a few days (35 on 2022-02-24, 19 on 2025-09-05, 11 on 2025-09-11). The rule of part 9 picks the other sources' close, and the minute is then found.
  - On the other 2 there is no minute bar after the close at all.
- **Both minute sources are read.** They name the same minute on 99.4% to 99.9% of stock-days, but both come from the same public feed, so that is one witness.
- **On Alpaca's four lost dates** (part 8) the second source is used.

**How `open_known_at` is found.** The first regular-hours minute whose range holds the official open; its end. Found within 30 minutes on 99.997% of stock-days (20 not found); after 09:30 on 1.66%.

**When no minute holds the close exactly (decided 2026-11-11).** Three steps, in this order:

1. **The nearest thing first** (your rule): take the latest minute bar whose prices come within the small margin of part 9 of the official close. The close counts as known at that minute's end, and not before the session's close. The row gets the doubt `close_minute_approximate`.
   - Example: Incyte on 2021-09-21. Its last trade of the session is at 15:06, at 76.06; then nothing trades until 17:25, which looks like a trading halt. The daily close is that 76.06. No auction minute exists, so the close counts as known at 16:00.
2. **Nothing near enough:** the known time is left empty and the row gets the doubt `close_minute_not_found`. A reader does not get that close before 20:00 that day, the end of after-hours trading, and the run says it used this fallback.
3. **Never a guess stored as a time.** The old set wrote "close plus ten minutes" on 15,308 rows as if it were a time.

- **An exact match always comes before a near one.** On 20 of the 68 days above, Alpaca's wrong close is within a cent of the auction's minute; a margin applied first would have kept the wrong close.
- **With both minute sources read, none of the tested stock-days is left empty.** The other day without a minute after the close, Texas Pacific Land on 2025-09-05, is in the second source: 20,433 shares at 889.19 in the 16:00 minute, the daily close exactly.

**Why the end of the minute.** Minute bars are our finest data. The end of the minute is never early.

**How often the official prices are late**, share of stock-days:

| Year | Close shows up after the session's closing minute | Open shows up after 09:30 |
|---|---|---|
| 2021 | 29.3% | 1.3% |
| 2022 | 31.0% | 1.8% |
| 2023 | 23.6% | 3.0% |
| 2024 | 2.2% | 1.7% |
| 2025 | 1.5% | 0.8% |
| 2026, to March | 3.4% | 0.8% |

- **The late closes are taken as real** (your decision), and the raw files back it: on those days there is usually no 16:00 bar at all, the late minute carries nearly all the closing volume, and the official close lies inside it.
- **It is the NYSE.** The close is late on 23.5% of NYSE stock-days against 1.8% for Nasdaq; the open on 2.3% against 0.15%. In the old set, PG closed late on 89% of days in 2022 and XOM on 60%; AAPL and MSFT almost never.
- **A fixed block of shares.** About 120 to 150 NYSE names showed their close at exactly 16:03 every day until 2023-09-20, at 16:01 to 16:02 from 2023-09-21, and on time from 2023-10-05 to 2023-10-10. The cause is not confirmed; NYSE filings of 2022 and October 2023 aim at closing sooner but name no such dates.
- **Massive plays no part.** Its data starts in November 2024 and is not in the minute bars.
- **Late opens.** On such a day the share has no regular minute bar before its open shows up.
- **The closing auction is the largest trade of the day.** The minute that holds it carries a median 18.9% of the day's volume.

**Sessions cannot be told by the clock alone** (your point of 2026-11-10). The minute that holds a late closing auction is "after hours" by the clock but holds the regular session's close. The same care applies to the opening auction, to pre-market and to half days.

- The minute bar is left as the source gives it; it mixes the auction with a few after-hours trades (decided).
- The daily row's `close_known_at` says which minute it is.
- Minute bars do not say which single trade was reported late. Only single trades could; that is for the gold set.

### 3.7 The bug this prevents, and how it was made twice

- **The bug (last build's review, A1).** The day's close was given the time it was published, up to 16:10 on 13.5% of stock-days. An order decided at 16:05 then filled at that day's close, in an auction it could no longer enter. Positions were also valued at stale prices.
- **The fix the review describes.** The close happens at the session's close; its known time is when it was published. Two different times.
- **The stored data never had it.** The backup's script sets `close_known_at = close_at`. In the old refined set all 750,894 daily rows have the close known at the moment it happened, the same for the open, and all 288,919,941 minute rows have `known_at` equal to the bar's end. A late close was stored by moving the close's own time (16:03 on 45,480 rows, 16:04 on 16,730, 16:10 on 15,308).
- **I made the same mistake in this conversation** (design 5), and first told you the backup was right after checking only its declarations.
- **Proof that it matters.** March 2021, old refined set: on 3,699 of 13,313 stock-days the close first shows up at 16:02 or later. A backtest that treats the close as known at 16:01, trades towards it and leaves at 16:10 wins 94% of 2,894 trades, by 6.5 hundredths of a percent each. That is a leak, not a strategy. You said this must not be allowed to happen.

**Lessons for the code.**

1. Never write a rule or a line of code that sets a known time equal to the time a thing happened where the sources could show a difference.
2. Never store a guess as a time.
3. Find the minute from the bars; do not trust an earlier build's stamps.
4. A check on the finished set repeats the 94% test and must find no way to read a close early (part 10).

### 3.8 What the engine must do with these times

Not part of this dataset, but decided in the same conversation, so it is kept here. Built at stage 3.

- **The time rule:** fill time > decision time ≥ the known time of everything the decision uses.
- **The decision time is free (D92, your rule).** The only check is that it is at or after those known times, inside trading hours or not. It is never moved to the next bar. Example: the close becomes known at 16:05; the decision is made at 16:05, or at midnight; it fills at the next session's open, not one bar later.
- **The fill follows the decision:** the first execution point after it, the next open or close.
- **An auction price needs a decision before the auction.** A decision made after the session's close never fills at that close (PLAN D95).
- **The auctions' cut-off times are not simulated for now** (your decision, 2026-11-11). In reality an order for the closing auction must reach the exchange before a deadline: 15:50 on the NYSE, 15:55 on Nasdaq. The backtester uses the normal mechanism: any decision made before the session's close can get the close.
- **A decision at a bar's end fills at the next bar's open** (decided 2026-11-11; it settles point A5 of the last build's review). A minute ends at its 59th second, so a decision made then comes before the next bar's open. Last build the two shared one instant, and the strict rule pushed the fill a minute late.
- **Why daily bars are needed at all.** A strategy that trades during the session needs only minute bars; it sees exactly what a trader saw. "Trade at the close" is also something a trader can really do. That auction is in the minute data too, but inside one minute bar mixed with other trades, so its exact price cannot always be read back. The daily bar states that one price alone. The last build also valued positions from minute bars, off the official close, and that was a bug.

### 3.9 Models and the two times

Your questions: can a model learn "I learned this now, but it happened earlier"? Does a row with several times still work for models that learn on one timestamp? Should the dataset be shaped for models, or the strategy do it?

- **Decided (2026-11-11).** Models read normal bars for now. The times stay in the dataset where they are real information. The shape a model reads is chosen per strategy, through the layer that serves data, as the plan already says (§6.5, §7.3).
- **Future work (E24, you rated it valuable).** A form that makes plain to a model which time belongs to which value.

What was found, so it need not be found again:

| Test | Set-up | Result (error in hundredths of a percent) |
|---|---|---|
| A | 20 shares, March 2021, real minute prices, delays imposed by me. Two known prices; the one learned last happened first in half the cases; guess the price now | trust the last learned 17.41; boosted trees without times 16.23; with the times 14.09; small neural network 14.03; best possible 14.00 |
| B | Same data as a list of single values (open, high, low or close), each with both times; the eight learned most recently | trees: values only 8.04, plus known time 7.70, plus happened time 5.83, plus both 5.88. A small attention model on an unordered set: 7.89, 7.13, 5.24, 5.24 |
| C | The 94% leak of 3.7 | the two times must be stored |
| D | One month of bars turned into a list of single values and back | 2.2 seconds there, 3.4 back, identical. The way back needs to know which values form one bar |

- **Three forms a model can be given**, all built from the bar rows without loss:
  - bars;
  - one row per decision moment, with each value's age;
  - one list of single values sorted by known time.
- **Sizes for one month:** 5.2 million bars, 75.4 MB; as a list of single values, 31.4 million rows, 89.9 MB.
- **The borrowing does not change with the form.** In storage the high, low and volume take the close's known time. In a list of single values every row gets its own known time written out during the conversion.
- **"Which time belongs to which value" is not told by the file's layout.** A model never sees column names. It gets numbers in an order the strategy's code chooses. The names serve us and the code; a form built to make it plain to a model is E24.
- **Other fields store two times too:** hospital records (sample taken, result entered; median gap 1.2 hours), feature stores, the NautilusTrader engine, economic releases, radar tracking. In all of them the known time is a filter applied by the data layer. I found no paper that feeds a model both times and shows the second helps.
- **What strategies read:** rules read bars (22 of the last build's 24 strategies); tree models and plain networks read a table computed from bars; deep learning reads windows of bars; models on lists of single values exist for medical records, none found for market bars.
- **Not tested:** the published models for such lists (SeFT, STraTS), which need PyTorch and your yes; whether real lateness helps any strategy; more than one month and 20 shares.

---

## 4. The raw sources

All in `archive/data/raw/`. Take them one at a time when building.

| Source and folder | What | Covers | Trust and role | Watch out |
|---|---|---|---|---|
| Alpaca `alpaca/bars_1min` | minute bars: `t`, `o`, `h`, `l`, `c`, `v`, `n` (trades), `vw` (average price weighted by size), `symbol` | every member, 2016-01 on, 04:00 to 20:00 | the main minute source: the public feed of all US exchanges, the fullest, with trade counts | tickers as traded that day; rows unsorted; one folder per month split at midnight UTC; four lost dates; a third of closes finer than a cent |
| Second minute source `finnhub_hf/bars_1min` | minute bars: `timestamp`, `open`, `high`, `low`, `close`, `volume`, `ticker` | every member, 1992 on | a check on Alpaca, and the filler where Alpaca has a hole. It never decides alone | about 81% of Alpaca's minutes; same close on about 75% of shared minutes; no trade counts; cents only; absurd values; eleven dates with holes; **no licence, so never published** |
| IBKR `ibkr/bars_1min_rth` | minute bars, SPY only, regular hours | from 2023-05 | a third opinion for SPY | lower volume |
| IBKR `ibkr/spot_bars.parquet` | minute bars for 153 sampled stock-days | | a spot check | |
| Alpaca `alpaca/bars_1day` | daily bars, as traded, unadjusted | 619 of 622 member tickers | the main daily source; its open and close are the auction prices | 2.1 of 28.2 million rows are zero-volume placeholders; fragments on the four lost dates; single wrong highs and lows |
| Massive `massive/bars_1day` | daily bars, unadjusted, 4 decimals | only from 2024-11-05 | agrees with Alpaca on 99.97% of closes | shares Alpaca's feed for highs and lows |
| Tiingo `tiingo/bars_1day` | daily bars, unadjusted and adjusted, with `divCash` and `splitFactor` | 335 tickers | agrees on 99.67% of closes | today's tickers; PARA is another security from 2022-02-18 to 2025-08-06 |
| TradingView `tradingview/bars_1day`, `bars_1day_fix` | daily bars, unadjusted | 562 member tickers still listed in March 2026 | **kept**: the only second unadjusted daily source on 33.5% of stock-days. 544 tickers agree with Alpaca 99% or more | 17 tickers are another series, shown by `tv_symbol`; the fix folder has 8 of them right; today's tickers; one exchange group's feed, so not for volume |
| IBKR `ibkr/bars_1day` | daily bars adjusted for splits and spin-offs, not for dividends; a second series is adjusted for dividends too | 550 tickers | **reliable (your judgement, confirmed by the numbers below), and independent** | the adjustment is undone when read, with no stored copy; it leaves out trades away from the market, so its volume is about half; its open is the first trade; no symbol column (it is in the folder name); it keeps a company's whole history under today's ticker; renamed and delisted names missing |
| Alpaca `alpaca/corporate_actions` | ten files: 9,640 cash dividends, 58 splits, 29 spin-offs, 171 mergers, 46 name changes | | main source | three spin-offs missing |
| Massive `massive/reference` | all dividends with declaration dates, all splits, ticker lists with exchange, company number and permanent identifiers | | the only declaration dates; the exchange of each ticker | nine "splits" are spin-offs |
| Hand-entered `raw/manual/` | 3 spin-offs, 4 security links, each with evidence | | used only where every download is silent; one more source | checked against prices on every run |
| Yahoo `raw/yahoo/bars_1day.csv` | daily bars for 67 stock-days only, as Yahoo gives them | the days where a daily high or low lies more than 1% from the minute bars | one more opinion on a disputed day; never a main source | Yahoo adjusts for later splits (TSLA by 3, NFLX by 10), so it is scaled by its own close when read; 5 disputed days have no data there |
| `raw/sp500_membership.csv` | ticker as traded, first day, last day, source | 1,266 rows | the one membership history, reconciled on 2026-11-10 from two | no announcement dates; 16 spin-offs unverified |

**IBKR, measured on 2026-11-11** (619,025 stock-days, 546 tickers; you asked whether it is adjusted and whether it is reliable):

- **Its close is the official close to the cent on 92.0% of stock-days.** The other 8% are off by more than 1%, in 72 tickers: that is its adjustment for later splits and spin-offs (BKNG by 25, KLAC by 10, APH by 4, MNST by 2), or another security under the ticker. There is nothing in between.
- **Where no adjustment is in play**, its high equals the minute bars' high on 99.91% of stock-days, its low on 99.89%, and its open equals the first trade on 99.47%.
- **Where Alpaca's daily bar and the minute bars differ on a high** (2,550 stock-days), IBKR sides with the minute bars on 2,251 and with the daily bar on 308.
- **Why.** IBKR's documentation says its history leaves out trades that happen away from the market's current prices, such as block trades and trades priced by a formula. So IBKR and the minute bars show ordinary trading; the official daily record counts every reported trade.
- **On the seven disputed days of part 9** its close equals Alpaca's to the cent, so no adjustment is involved there.
- **So:** a strong witness for the close and for prices in ordinary trading; not a witness for the official high, low or volume.
- **The last build found the same:** 99.98% of its daily returns within 10 hundredths of a percent of ours on 545 securities.

**Trust order (proposed 2026-11-10, updated by the findings; no objection on 2026-11-11):** Alpaca; IBKR and Massive and Tiingo; TradingView's good tickers; the second minute source; hand-entered records.

**Not used for this set, kept:** the OTC folders and Massive's files (cannot be fetched again on the free plan), FINRA short volume, ALFRED macro series, Tiingo's ETF folder.

---

## 5. The refined set: files and columns

| File | One row is | Columns | Status |
|---|---|---|---|
| `securities` | one security, for good | `security`, the permanent name such as `US:FB@2012-05-18` (D83), then `doubts`. Only what never changes. The kind is added with Massive's ticker lists. The ticker and day it was first seen under are inside the name and are not repeated as columns (2026-11-13) | Decided |
| `ticker_history` | "security X was known as ticker Y from day A to day B". Keyed by security, not by ticker | `security, ticker, first_day, last_day, first_day_known_at, last_day_known_at`, then `doubts`. Name and exchange are added with Massive's ticker lists. An empty first day: it already had the ticker before our bars begin (part 7, step 6) | Decided |
| `sp500_membership` | one stay of a security in the index | security, first day, last day, known time, mark | Decided (name and content) |
| `bars_1min/month=YYYY-MM` | one minute in which the security traded | `security, start, open, high, low, close, volume, trades`, then `source` and `doubts`. No average price and no session mark (decided 2026-11-11) | Decided (D90) |
| `bars_1day/year=YYYY` | one regular session of one security | `security, day, start, end, open, high, low, close, volume, open_known_at, close_known_at`, then the source columns and `doubts`. `start` and `end` are the session's open and close, so a half day shows 13:00 | Decided (D91); no objection to the columns |
| `corporate_actions` | one split, dividend, spin-off, merger or exit | security, kind, ex-date, known time, ratio or amount, sources, whether the price confirms it | Proposed |
| `legend` | one mark or one column | its name, its meaning in a sentence, and each table's declaration of times (3.5) | Decided: every mark has a written meaning |

Rules of the shape:

- **Only `sp500_membership` is specific to the index.** The other tables are ordinary US market data that for now hold only index members and SPY (your naming rule of 2026-11-10).
- **Every table carries the permanent security name**, never a bare ticker. Two securities used the ticker META; they never get confused.
- **A minute with no trade has no row** (decided: a gap counts as no trade). Nothing is filled.
- **Prices are stored as traded, never adjusted** (PLAN §6.6). Adjusted prices and total return are computed when read.
- **Sources as plain columns** (decided 2026-11-11): which source a value came from and which others agree. No numbers to decode. In the old set 29.7 million minute bars carried marks nobody could read.
- **Every uncertain row says so** (your wish, 2026-11-11). Each table has a `doubts` column: a list of short readable names, empty when there is nothing to say, such as `one_source`, `sources_differ`, `close_minute_not_found`, `not_reached_in_minute_bars`, `from_second_source`, `no_announcement_date`. Each name has a sentence in the legend.
  - To see what the gold set must improve, read the rows whose `doubts` is not empty.
  - The build also writes a count of each doubt per table and year.
  - Each table's description lists the doubts its rows can carry, each with its sentence for the legend; a doubt outside that list is counted as a problem (2026-11-14).
- **The session** (pre-market, regular, after-hours) is not stored. It is worked out from the time and the calendar when the data is read (decided 2026-11-11).
- **"Still a member" is an empty last day**, not the year 2100 or a largest number.
- **One time format.** The old set stored times in two units.
- **Sorted by security, then time.** One file per month for minutes, per year for days.
- **Time columns use delta encoding** (each time stored as the difference from the row above).
- **Each file's fingerprint is recorded** (PLAN §8.4.2), and building the same data again changes nothing. A changed file is written beside the old one and swapped in one step, and the change gets a row in the edit log.
- **A security's name never holds a clock time.** The old set had 51 like `D:ABMD@1992-08-31 00:00:00`.
- **Removed members stay in the set**, so there is no bias towards survivors.
- **Total return is not a stored file.** It is computed from these, and used as a check (part 10).

---

## 6. The pipeline

**Architecture (designed and approved on 2026-11-11, after the first two sources were written).** The raw data is about 25 datasets from 9 sources, stored in five ways (by month, by day, by ticker, in arbitrary pieces, as a single file). So adding a raw dataset must take a few lines, not a program. Five ideas:

1. **A few kinds of table, each described in `shared/` in two forms** (corrected 2026-11-11). The **source form** is the table as one source gives it, straight after standardise: by ticker, with only what a source can state. Its descriptions are named `SOURCE_...` (`SOURCE_MINUTE_BARS`, `SOURCE_DAILY_BARS`). The **finished form** is the table of part 5: by security, with what the later steps add (`start` and `end` of the session, `open_known_at` and `close_known_at` for daily bars, `source`, `doubts`). A finished description is written with the step that fills it, reconcile. A description states its columns and their types, what makes a row unique, which columns are worked out from others, which columns may be empty, and what makes a row wrong (such as a high below the low). Every step speaks these tables. Kinds: minute bars, daily bars, corporate actions, ticker changes, ticker details, membership, traded days.
2. **A raw dataset is a declaration**: one small class stating its table, folder, file names, and which of its columns becomes which of ours. One base class, `RawDataset`, does the rest for every dataset: finds the files a period needs, reads only the named columns, renames, brings the rows into the table's form (types, missing columns left empty, exact copies dropped, sorted). A dataset adds one small method only for an oddity, such as Alpaca's time stored as text.
3. **Each step does one thing, and only two touch the disk.**

| Step | Takes | Gives | Rule |
|---|---|---|---|
| standardise | raw files | tables in our form | one source alone; no value changed; the only step that reads raw |
| identify | tables by ticker | the same tables by security | uses each source's ticker habit (as traded that day, or today's ticker) |
| reconcile | one kind of table from several sources | one table with `source` and `doubts` | the only step that decides a value |
| validate | any table | counts of problems | never changes or stops anything |
| load | finished tables | the files, fingerprints, legend | the only step that writes |

4. **The table says what a wrong row is; validate counts.** The rules about one row live in the table's description, so a list of rules cannot be used on the wrong table, and reconcile can read the same rules without importing validate (changed 2026-11-11: a separate list of bar rules named a column that daily bars do not have). Validate holds the counting, the same for every table, and later the checks that need several tables at once. The recipe runs the count on each source right after standardise and again on the finished set. One switch in the recipe turns checks off.
5. **The recipe holds every choice and the order** (`datasets/sp500.py`): the window, which sources feed each table, the trust order, the margins. It works in pieces (minute bars by month, daily bars by year), so a change in raw rebuilds only the pieces it touches. Order: the small tables and identify; minute bars; the corporate-action lists combined; daily bars (with the finished minute bars and the split list); each corporate action confirmed or not by the daily prices; membership; final checks; legend.

- **Steps never import each other.** They import only `shared/`. The recipe passes tables from one step to the next.
- **It fits other kinds of data.** A news set scored by a model is one more table kind in `shared/`, one more raw dataset class, and a recipe that skips reconcile when there is one source.
- **Two changes this brings to the order of work (part 7):** IBKR's adjustment is undone in reconcile, not standardise, because it needs the split list from other sources; the same goes for scaling Yahoo. Sessions and half days come from the `exchange_calendars` library (PLAN §8.5), checked against the data.
- **File names say what the file holds** (your wish, 2026-11-11): no file is called `general.py`.

```text
development/pipeline/
  shared/
      table.py            what a table description is
      market/             bar_tables.py (column names, the market's time zone, what makes a bar wrong)
                          corporate_action_tables.py
                          security_tables.py (securities, ticker history; with step 6)
  collect/                later
  standardise/
      raw_dataset.py      RawDataset, the base class, and the reading of raw files
      market/             alpaca.py  hugging_face.py  tiingo.py  tradingview.py  massive.py
                          ibkr.py  yahoo.py  finra.py  manual.py
  identify/               the general lookup: a row's label and its day give what the row is about
      market/             securities.py (stretches, securities, names)
                          ticker_meanings.py (what a ticker means in each source)
  reconcile/              sources side by side, agreement within a margin, coverage, doubts
      market/             bars_1min.py  bars_1day.py  corporate_actions.py  membership.py
  validate/
      problems.py         counting problems in any table
      market/             checks that need several tables at once (later)
  load/                   writing a table in pieces, fingerprints, legend
  datasets/
      sp500.py
```

- **Written so far (2026-11-12):** `shared/table.py`, `shared/market/bar_tables.py` (minute bars, daily bars; named `shared/market_tables.py` until step 5), `shared/market/corporate_action_tables.py` (cash dividends, splits, stock dividends, spin-offs, mergers, unit splits and security links), `standardise/raw_dataset.py`, `standardise/market/alpaca.py` (minute and daily bars, cash dividends, forward and reverse splits, stock dividends, spin-offs, the three kinds of merger, unit splits, name changes), `hugging_face.py` (minute bars), `massive.py` (daily bars, cash dividends, splits), `tiingo.py` (daily bars, cash dividends, splits), `tradingview.py` and `ibkr.py` (daily bars), `manual.py` (spin-offs, security links), `validate/problems.py`, and 69 tests in `development/tests/` (25 of them one check run on each declaration). The base class reads Parquet and CSV files, and keeps a row with no date so that it is counted. Steps 1 to 5 of part 7 are done. Step 6, identify, is under way (2026-11-14): `shared/market/security_tables.py` and `identify/market/securities.py` are written and give the two tables `securities` and `ticker_history`; `shared/table.py` gained the doubts a table's rows can carry, and `validate/problems.py` counts any other. Their tests are in `development/tests/test_identify.py` (79 tests in all). Still to write in step 6: the lookup that puts the security on every source table, and the ticker meanings.
- **Found by trying five daily sources on the base class (2026-11-11), to settle when each source is written:** IBKR's SPY file has no `symbol` column, its ticker is only in the folder name (1 of 549 files); Massive's volumes are not whole from 2026-02-23 on; TradingView holds other instruments under a member's ticker (`IG:DOW` is the Dow Jones index); Massive's files change a column's type from day to day, which reading file by file already handles; the CSV files need a reader chosen by file ending (written in step 5).
- **A file is created when it is written.** No empty files.
- **Collectors** come later. Until then raw is taken as downloaded.
- **Written in Python with Polars** (PLAN §8.3). One month of minute bars for the member tickers reads and checks in 1 to 5 seconds per source.
- **Not designed yet:** how a piece is recognised as unchanged so it can be skipped; proposed: each raw file's size and change date recorded beside the refined file built from it. Settled when load is written.

**Tests and checks (your word, 2026-11-11: run when needed; the code runs them when appropriate; easy to turn off).**

- Each step checks its own result as it runs, and reports.
- A build ends by running the known cases of part 10 and the checks of the whole set.
- **One switch turns them off.** They are on by default; a run can be started without them. If they stay fast, they simply stay on.
- A step whose raw files have not changed is not run again, so its checks are not run again either.
- Tests of the code itself sit apart in `development/tests/` (D86). Nothing runs on a commit.

**The code must survive changes in the raw data (your requirement, 2026-11-11).** Raw will grow and change: more months downloaded, a column added, an error corrected, a file removed. So:

- **Every read names its columns.** A new column in a raw file changes nothing. A needed column that is missing stops the step with a message naming the file and the column, never a silent wrong result.
- **Every read names its period.** A recipe states its window, and readers take only that. Alpaca's folder already holds months after March 2026; they are ignored.
- **Files are found by pattern**, never by a count or a fixed list. A new month is picked up when the window asks for it.
- **Column types are stated**, not guessed from the file.
- **Nothing depends on row order.** Rows are sorted explicitly before order matters.
- **A day is assembled from wherever its rows sit**, such as the evening hour that falls in the next month's folder.
- **Each refined file records which raw files it was built from**, with their fingerprints. When raw changes, the build can tell which months to rebuild, and rebuilding unchanged data changes nothing.
- **A missing or shorter raw file is reported**, with what is then missing in the result.
- **Where a change in raw is harmless**, the step is written so it keeps working without being told.

**One number through it.** Apple's close for one day: collect downloads it from Alpaca and from Tiingo; standardise gives both the same column name; identify works out which security "AAPL" meant that day; reconcile compares them and notes that they agree; validate checks it lies between the day's low and high; load writes it.

---

## 7. Order of work

One file at a time, each reviewed before the next.

1. **Layout**, and "gold" changed to "refined" in `CLAUDE.md`. Done on 2026-11-11: the five empty files are removed and the folders exist, each step with its `market/` folder.
1b. **Loose ends in the hand-kept files** (your choice, 2026-11-11: before building).
   - Check online, in S&P's announcements, the 16 spin-offs whose first days in the index are unverified, and correct the membership file with the evidence. Done on 2026-11-11: 12 one-day stays added, 4 do not apply (8.2).
   - Remove the hand-entered links that repeat Alpaca's own records. Done on 2026-11-11: three removed, PARA to PSKY kept (8.1).
   - Look up a second opinion for the 72 daily highs and lows that lie more than 1% from anything in the minute bars (part 9), and record the outcomes with their evidence. Done on 2026-11-11: Yahoo's values are in `raw/yahoo/bars_1day.csv`, a source folder of their own; the comparison is worked out by the pipeline.
2. **Standardise Alpaca's minute bars.** Reads one month and returns it in the common form: time as nanoseconds in UTC, the New York day and minute, the ticker as traded. It changes no value. It must handle the month folders splitting at midnight UTC, unsorted rows, duplicate bars and test symbols.
   - Done on 2026-11-11 as `AlpacaMinuteBars` in `standardise/market/alpaca.py`, on the architecture of part 6. It opens one more month folder for the midnight-UTC split and turns Alpaca's time text into a time. The duplicate bars are the 00:00 UTC bar of a month's first day, stored in both month folders with identical values (111 on 2021-11-30, 129 on 2024-12-31); exact copies are dropped. Test symbols need no name list: only the tickers asked for are read (the old name patterns also catch two real securities, IBO and TEST). On member tickers, 2021-11, 2023-01 and 2026-03: 4.6, 4.4 and 5.2 million rows, no problem counted.
   - **FINRA's daily volume files** (`raw/finra/regsho_daily`) are a witness for "this ticker traded that day" (your point, 2026-11-11; the last build used them so). They join the coverage step (7) and check 1. Their volume counts only trades away from the exchanges, so it confirms a day, not a volume.
3. **Standardise the second minute source.** Absurd values are marked, not removed.
   - Done on 2026-11-11 as `HuggingFaceMinuteBars` in `standardise/market/hugging_face.py`: a declaration only. One file per New York month; time already in UTC; volume stored as a decimal and kept as one; no trade count, so `trades` is empty. It holds some minutes twice with different values (2 rows in 2021-11, 6 in 2023-01, 545 in 2026-03, all of those on 2026-03-31); both rows are kept and counted, for reconcile to decide. Absurd values are not looked for yet.
4. **Standardise the daily sources**, one file each: Alpaca, Tiingo, TradingView (only series that are the US share, with the fix folder), Massive, IBKR (adjustment undone from the split and spin-off list).
   - Done on 2026-11-11 for `AlpacaDailyBars`, `MassiveDailyBars` (a declaration only) and `TiingoDailyBars`, on the table `SOURCE_DAILY_BARS` (ticker, day, open, high, low, close, volume, trades). All five daily sources are now standardised.
   - Done on 2026-11-11 for TradingView as `TradingViewDailyBars` in `standardise/market/tradingview.py`. It reads both folders, `bars_1day` and `bars_1day_fix`, and keeps only the rows whose feed (the text before the colon in `tv_symbol`) is one of the two feeds of US shares: `Cboe One` (shares listed on an exchange) and `OTC` (US shares traded off the exchanges).
     - **What the files show for the 629 member tickers:** 573 have rows in `bars_1day`. 553 of them are on `Cboe One`. The other 20 are on another feed: 16 are another instrument with the same ticker (`IG:DOW` is the Dow Jones index, `XETR:DTE` is Deutsche Telekom, `TSX:BK`, `NSE:HAL`); 3 are a broker's own quote of the right share (AVB, HOLX, PSKY); 1 is the right share on `OTC` (SBNY, whose 550 days also at Alpaca all agree). The fix folder holds 10 of those tickers again, all on `Cboe One`, and their closes agree with Alpaca's.
     - **Result:** 725,081 rows for 564 tickers, no ticker and day twice, 2 days of zero volume. Against Alpaca on 712,926 shared stock-days: open equal to the cent on 99.22%, high 99.58%, low 99.57%, close 99.65%; volume within 1% on 62.90%.
     - **Left without TradingView rows:** 65 member tickers. 56 were never in the download (renamed and delisted names). 9 are held only as another instrument or a broker's quote: AVB, HOLX, CTRA, EA, KVUE, LEG, QRVO, SEE, WBD.
     - **For identify:** TradingView keeps a company's whole history under today's ticker. Seven tickers agree with Alpaca's close on under 99% of days for that reason or a similar one: DOC 39%, COHR 70%, COR 73%, META 87%, GEN 94%, CBOE 96% (half-cent closes), INFO 98%.
     - **Kept as given:** 9,248 volumes that are not whole, and prices with float noise (33.70000045).
   - Done on 2026-11-11 for IBKR in `standardise/market/ibkr.py`, as two declarations, one per series: `IbkrDailyBarsSplitAdjusted` (the files `trades.parquet`) and `IbkrDailyBarsSplitAndDividendAdjusted` (`adjusted_last.parquet`). The second is the witness for dividends of 8.6: the ratio of the two series steps on every ex-date.
     - **The ticker is read from the folder name** (`symbol=BRK.B`), for every file. SPY's two files have no `symbol` column; in the other 548 the column equals the folder name. For this the base class gained `columns_read_from_file_path`: a declaration names the label (`symbol`) and the value after `symbol=` in the file's path becomes the column.
     - **Nothing is un-adjusted here.** NVDA on 2024-06-07: Alpaca's close is 1208.88, IBKR's is 120.888, and its volume is multiplied by the same ratio. Reconcile undoes it (part 6).
     - **Result, each series:** 708,559 rows for 549 tickers, the same stock-days in both, no ticker and day twice, 257 days of zero volume (PARA 159, FB 44, INFO 31, SBNY 22, BIIB 1). Against Alpaca on 698,565 shared stock-days: close equal to the cent on 91.40%, off by over 1% on 8.50% (the adjustment), volume a median 52% of Alpaca's.
     - 80 member tickers have no IBKR rows (renamed and delisted names). The folder `symbol=SATS` holds only the dividend-adjusted file.
   - **Volume is a decimal number, in minute bars and daily bars, and every source's volume is read as one** (your point, 2026-11-11: parts of a share trade now, so volume cannot be assumed whole). Massive already reports parts of a share from 2026-02-23 on (15,457 rows in the window). Only the count of trades is a whole number. A source that stores it as a decimal (Massive does in 499 of 501 files, because some rows have no count) has it rounded to the nearest whole number; every such value in the files is already whole.
   - **A column's type and rules state what the value can be, not what the files happen to hold** (your rule, 2026-11-11). Reviewed column by column on that day. One set of rules runs on minute and daily bars, and a rule is only for what cannot happen in a real market: a high below the low, an open or close outside low to high, a price not above zero, a volume below zero, a trade count below zero. Minute bars add: start not on a whole minute.
   - **A bar with no trade is legitimate, not a problem** (your correction, 2026-11-11): zero volume and zero trades are valid values. They are not counted as problems. Sources do hold such days: 4,769 at Alpaca, 257 at IBKR, 157 at Tiingo, 3 at Massive, 2 at TradingView. What they mean (a halt, or a ticker that belonged to no listed share) is for identify and reconcile.
   - **Assumptions that rest on how a download is labelled, kept and known:** TradingView's US shares are the feed `Cboe One` in this download, and its `NASDAQ` and `CBOE` feeds are indices (`NASDAQ:INDS` at 432, `CBOE:CMBO` at 3,685), so the list of feeds must be looked at again if TradingView is downloaded again. Alpaca's time text and Tiingo's date text are demanded in one exact form and the read stops if a file differs.
   - **Tiingo's date is a calendar date written as midnight UTC.** Moved to New York time it would fall on the evening before, so it is read as written.
   - **A day with zero volume is kept as it is:** 4,769 rows at Alpaca in 15 tickers, 157 at Tiingo, 3 at Massive. At Alpaca they are days on which the ticker belonged to no listed share (SNDK before 2025-02-21, LB from 2021-08-03 to 2024-06-27, SBNY after 2023-03-13), with the last price repeated.
   - On member tickers over the whole window: Alpaca 764,875 rows for 629 tickers, Massive 202,376 for 591 (from 2024-11-05), Tiingo 409,324 for 335. No other problem counted. Each reads in under 2 seconds.
5. **Standardise the corporate-action files and the hand-entered records.** Done on 2026-11-12: every such file is read by a declaration into a described source table; the table at the end of this step lists them. One kind of event at a time, each with its own source table in `shared/market/corporate_action_tables.py` (your choice, 2026-11-11: apart from the bar tables, which share nothing with them but the ticker column; one table per kind, because in one table for all kinds a column's meaning would depend on the kind).
   - **The base class reads plain date text** (2026-11-11): where a declaration states a date and the file holds text, the text is read as `YYYY-MM-DD`, and any other text stops the read. Every date in Alpaca's and Massive's corporate-action files is such text. The function is `column_in_stated_type` (was `cast_rounding_to_whole`).
   - **Cash dividends, done on 2026-11-11** on the table `SOURCE_CASH_DIVIDENDS` (ticker, ex_date, cash_per_share, currency, declaration_date, pay_date, cusip, source_record_id). The first three must be filled. One rule: cash per share above zero. No rule on the dates: a payment before the ex-date and a declaration after it both happen in real markets.
     - **The source's record id is part of the key.** Two real dividends can share ticker, ex-date and amount: Ford on 2025-02-18 paid 0.15 regular and 0.15 supplemental. Without the id the base class would drop one as an exact copy.
     - `AlpacaCashDividends` and `MassiveCashDividends` are declarations only. `TiingoCashDividends` reads the daily bar files and keeps the days whose `divCash` is not zero.
     - **Result for member tickers in the window, no problem counted in any:** Alpaca 9,240 rows for 489 tickers; Massive 9,253 for 485, all in USD, 64 without a declaration date; Tiingo 4,725 for 250.
     - **The three state a day differently, for reconcile:** Alpaca and Massive give one row per record, Tiingo one total per day. Ford 2025-02-18: 0.15 and 0.15 at Alpaca and Massive, 0.30 at Tiingo. DVN 2024-03-14: 0.44 at Alpaca and Tiingo, 0.22 and 0.22 at Massive. FCX 2022-04-13: 0.15 at Alpaca, 0.075 and 0.075 at Massive, 0.075 at Tiingo. So dividends are compared by the day's total per security.
     - **Kept as given:** Alpaca has 54 ticker-days with more than one row and 25 repeats of the same ticker, ex-date and amount (22 under two CUSIPs, such as APA and SLG; 3 under one: Ford, XEL 2024-06-14, TDG 2025-09-02); NWL 2021-06-30 and ALL 2023-03-30 are paid before their ex-date. Massive has 76 ticker-days with more than one row; CL's dividend of 2024-04-19 is declared on 2024-06-13; TEL 2024-11-22 is there twice, equal but for the id. Massive's whole file holds 49,683 rows in 33 currencies other than USD, none for a member.
     - **Checked again on 2026-11-12, for member tickers in the window.** No row is lost: no source has an empty ticker, ex-date or amount, no record id is repeated, and the rows that come out equal the rows in the files (Alpaca 9,295 for every ticker, Massive 1,009,893, Tiingo 4,725). Every name on our side of a class is one of the table's. The amounts are as paid, not changed for later splits: of 251 Tiingo dividends before a later split of the same ticker, 236 equal Alpaca's and the other 15 are Alpaca's double records.
     - **Found by that check, for reconcile: Alpaca's amount for some foreign companies is the amount after foreign tax, and not consistently.** For 15 tickers (ACN, ALLE, AON, CRH, ETN, JCI, MDT, PRGO, STE, STX, SW, TEL, TT, WTW at 0.75 of Massive's amount; NXPI at 0.85) Alpaca equals Massive until early 2023 and is lower from April to June 2023 on, with gaps: STX is lower on two days only, MDT on 11 of 21, TEL only from 2025. ACN: 1.12 at all three sources on 2023-01-11; on 2023-04-12 Alpaca 0.84, Massive and Tiingo 1.12. **Massive is the consistent one:** on all 116 of these days that Tiingo also has, Massive equals Tiingo. So where the two differ this way, Massive's amount is the one to take (your rule, 2026-11-12: go with the source that is consistent).
     - **Alpaca's marks `foreign` and `special` are left out** (decided with you, 2026-11-12). `foreign` does not tell which amounts are after tax: 18 marked tickers are never lower (CB, LIN, SLB, …) and one lower row is not marked (ACN 2023-10-11). `special` was to be kept only if some source can always tell a special dividend from a regular one, and none can. Of 100 member dividends that Alpaca or Massive marks special, they agree on 19. Massive marks none before 2022. Alpaca often gives the regular and the special part as one amount marked special (WRB 2024-06-24: 0.62 at Alpaca, 0.12 and a special 0.50 at Massive) and leaves others unmarked (PCAR's year-end 2.80, 3.20 and 3.00). The raw files keep both marks.
     - **Where each source's dividends reach:** Alpaca's file holds ex-dates from 2020-10-16 to 2026-04-20, Massive's from 2020-12-01 to 2026-04-30; both were downloaded for the window only. 172 member ticker-days are only at Alpaca, most of them a ticker Massive holds under its other name (BF.B, ABC and COR, PKI, RE and EG); 18 of them are marked foreign and all 18 lie before Alpaca's change of 2023.
     - **IBKR's two daily series give the amount, measured on 2026-11-12** (a check outside the pipeline; building it in is reconcile's work). The series adjusted for dividends divided by the one that is not steps on each ex-date; the step times the close before is the dividend. On 8,366 ex-days where Alpaca and Massive agree and IBKR has the ticker, IBKR's amount is within 1% on 8,294 (median distance 0.006%). On all 155 after-tax days it equals Massive's, not Alpaca's. Of 32 other disagreements it sides with Massive on 20 and Alpaca on 12. It also shows 0.15 for FCX where Alpaca and Massive both hold 0.075 and Tiingo holds 0.15. Its limits: 550 of the 629 tickers; NVDA and CSX before their 2021 splits come out 4 and 3 times too high; under OKE and DOC it holds another company's dividends. No step above 0.2% of the price falls on a day that neither list has, apart from those two tickers.
   - **Splits, done on 2026-11-12** on the table `SOURCE_SPLITS` (ticker, ex_date, new_shares, old_shares, new_shares_per_old_share, cusip, new_cusip, source_record_id). The first five must be filled. Two rules: new shares above zero, old shares above zero. **The source's record id is part of the key**, as for dividends: two real splits can share ticker and ex-date. Ashford (AINC) on 2024-07-29 did a 1-for-10,000 and then a 10,000-for-1, to pay off the small holders. Massive's whole file holds 37 such ticker-days in the window, none for a member.
     - **The table holds the two numbers a source states and works out the ratio itself** (your review, 2026-11-12: the names on our side are the same in every source, as for the bars). `new_shares` and `old_shares` are 10 and 1 for a 10-for-1 split, 1 and 8 for GE's 1-for-8. `new_shares_per_old_share` is a formula of the table, like `day` in the minute bars, so no split class has a `convert`. A source that states one factor gives it as new shares for 1 old share. A test fixes which of a source's two numbers is which.
     - `AlpacaForwardSplits`: 50 rows for 43 tickers in the window (the file holds 54), no problem counted. `AlpacaReverseSplits`: 4 rows (GE 2021-08-02, SLG 2021-01-21 and 2022-01-24, AMCR 2026-01-15), each with the CUSIP before and after.
     - `MassiveSplits` reads `split_to` as the new shares and `split_from` as the old: 65 rows for 54 member tickers in the window, no problem counted; 6,618 rows for the whole market. Massive gives no CUSIP.
     - **Alpaca and Massive agree where both have a row:** all 54 of Alpaca's rows are at Massive on the same day with the same ratio. Massive has 11 more. Nine are spin-off factors (IBM 2021-11-04 1.046, GE 2023-01-04 and 2024-04-02, MMM 2024-04-01, LH 2023-07-03, LEN 2025-01-21, FTV 2025-06-30, HON 2025-10-30, DD 2025-11-03). SLG 2021-12-14 at 1.030603 looks like a payment in shares, undone by the reverse split of 2022-01-24 (not checked outside the files). FI 2021-10-04 at 1-for-6 belongs to another company that held the ticker then, for identify.
     - **Kept as given, for reconcile:** DELL 2021-11-02 is in the forward splits at 1973 for 1000. It is the factor of the VMware spin-off, not a split. BKNG's 25-for-1 has ex-date 2026-04-06, after the window.
     - `TiingoSplits` reads the column `splitFactor` of Tiingo's daily bar files and keeps the days whose factor is not 1. Tiingo states one number, so it is given as the new shares for 1 old share: GE's 1-for-8 is `new_shares` 0.125, `old_shares` 1. 41 rows for 33 tickers in the window, all member tickers, no problem counted. The files hold 42 such days of 422,638; the other is BKNG 2026-04-06. No day has an empty factor. Tiingo gives no CUSIP and no record id. A test fixes which way the factor goes.
     - **What Tiingo's 41 factors are.** 25 are splits, each at Alpaca and Massive on the same day with the same ratio; Tiingo rounds to three decimals (SLG 0.971 and 0.97 against 0.971647 and 0.970309). 14 are spin-off factors: DELL 1.973, and 13 on the ex-date of a spin-off in Alpaca's spin-off file or the hand-entered one (FTI, DTE, IBM, EXC, BDX twice, GE twice, BWA, K, ILMN, FTV, HON); Massive has 5 of the 13 with the same factor. 2 belong to another security that Tiingo holds under PARA (0.02 on 2024-09-19, 0.1 on 2025-07-08, with closes of 0.07 the day before), for identify.
     - **Tiingo does not state a spin-off in one way, for reconcile.** Of 16 spin-offs in Alpaca's file whose parent Tiingo holds: 11 are a factor only; 3 are a cash dividend only (DHR 2023-10-02 at 28.186385, DD 2025-11-03 at 47.5, CMCSA 2026-01-05 at 1.6228); K 2023-10-02 is both, 3.67 in cash and a factor of 1.065, and 59.51 / (59.51 - 3.67) is 1.066, so the two say the same thing and must not both be used; XRX 2026-02-09 (warrants) is neither. So Tiingo's dividend list holds spin-off values. Alpaca and Massive list no dividend for K or DD on those days.
     - **Three Massive rows on tickers Tiingo holds, with no Tiingo factor:** FI 2021-10-04 (Tiingo's FI closes at 108.26 that day: it keeps today's company under the ticker, for identify); DD 2025-11-03 (2.39 at Massive, cash at Tiingo); SLG 2021-12-14 (1.030603 at Massive with cash of 2.4392 and 0.3108; Alpaca one cash row of 2.75; Tiingo only the 0.3108).
   - **Stock dividends, done on 2026-11-12** on their own table `SOURCE_STOCK_DIVIDENDS` (ticker, ex_date, shares_paid_per_share_held, cusip, source_record_id), your choice: older and OTC data will hold more of them. `AlpacaStockDividends` is a declaration only; the value is kept as Alpaca states it.
     - **The file's one row is not confirmed anywhere:** RJF, 2023-04-13, 1.3. RJF closed at 92.08 the day before and 92.86 on the day; Massive has no split; the company's own split list ends with the 3-for-2 of September 2021 (raymondjames.com, stock split history, read 2026-11-12). The raw file is kept; reconcile decides on the row.
   - **Spin-offs, done on 2026-11-12** on the table `SOURCE_SPIN_OFFS` (ticker, ex_date, received_ticker, received_shares, shares_held, received_shares_per_share_held, pay_date, cusip, received_cusip, source_record_id). The names `received_…` are your choice of 2026-11-12: `new_cusip` already means the same share's number after a split, and mergers and the unit split also give a holder shares of another company. `ticker` is the company whose holders receive the shares. The first six must be filled. Two rules: received shares above zero, shares held above zero. The ratio is a formula of the table, received shares divided by shares held, as for splits.
     - **The key is ticker, ex-date and received ticker.** One company can spin off two others on one day (United Technologies on 2020-04-03: Carrier and Otis). The record id is not in the key: no case was found of two real spin-offs of the same share from the same company on one day.
     - **The pay date is kept.** It can lie well after the ex-date: Lennar's holders lost the right to Millrose (MRP) on 2025-01-21 and received the shares on 2025-02-07, so the spin-off's value was not knowable on its ex-date.
     - `AlpacaSpinOffs` is a declaration only: 28 rows in the window for 24 companies, all member tickers; the file holds 29 (APTV to VGNT has ex-date 2026-04-01). No empty value, no number at or below zero; 7 rows have no pay date. Alpaca always states the shares held as 1.
     - **Kept as given, for reconcile:** XRX to XRXDW on 2026-02-09 is filed twice, with two ids; one row has no pay date, the other 2026-02-12. Both rows stay and are counted as the same key twice. J gave AMTM shares twice (1 per share on 2024-09-30, 0.060835 on 2025-05-16). Two rows give shares of a company that already existed: T to WBD 2022-04-11 (0.24192) and BDX to WAT 2026-02-10 (0.135343). Four received tickers are not member tickers: THNPF, GRAL, XRXDW twice.
     - **The base class reads CSV files** (2026-11-12): `rows_in_file` in `standardise/raw_dataset.py` picks the reader by the file's ending, `.parquet` or `.csv`, and stops on any other. A CSV file states no types, so every column is read as text and then turned into the type the declaration states; text that is not a number or a plain date stops the read. An empty field is an empty value. Four real Parquet reads (Alpaca minute bars of 2021-11, Massive and IBKR daily bars, Alpaca dividends) give the same rows before and after the change.
     - `ManualSpinOffs` in the new `standardise/market/manual.py` reads `raw/manual/spin_offs.csv`. The file states one number, `new_per_old`, so it is given as the received shares for 1 share held, as Tiingo's split factor. 3 rows, no problem counted: MRK to OGN 2021-06-03 at 0.1, LB to VSCO 2021-08-03 at 0.333333, IBM to KD 2021-11-04 at 0.2. None of the three is in Alpaca's spin-off file, under either ticker. No pay date, CUSIP or record id. The file's `evidence` sentences are not read into the table (your choice, 2026-11-12: no later step calculates with them and the raw file keeps them).
   - **Mergers, done on 2026-11-12** on one table `SOURCE_MERGERS` for Alpaca's three merger files (ticker, effective_date, buyer_ticker, cash_per_share, received_ticker, received_shares, shares_held, received_shares_per_share_held, pay_date, cusip, buyer_cusip, received_cusip, source_record_id). `ticker` is the share given up. Only ticker and effective date must be filled: a merger pays cash, shares or both, so each of those may be empty. Four rules: neither cash nor shares received; cash, received shares or shares held not above zero.
     - **One table, decided from what a merger is** (your demand, 2026-11-12: not from what the files hold). A share is bought and stops existing; its holder is paid a bundle: maybe cash, plus any number of other securities, each at its own ratio (the buyer's shares, shares of a new company as for WestRock, a right to a later payment as for Walgreens), and sometimes a choice between two bundles (Paramount: 15.00 or 1 share). Cash, shares and both are one kind of event with different bundles; three files are Alpaca's way of filing.
     - **The source's record id is part of the key.** One merger can be stated as two records on one day: Paramount (PARA) on 2025-08-07 is one record of 15.00 in cash and another of 1 PSKY share.
     - **Known limits, for reconcile.** Nothing in a row says that two records of one day are a choice and not a sum; Alpaca gives no mark, so prices must judge. A row holds cash and one other security; Alpaca's merger files have no place for a second, and a merger that pays with two is in its unit-split file (below). No file states the currency of the cash, so the table has no currency column.
     - `AlpacaCashMergers`, `AlpacaStockMergers`, `AlpacaStockAndCashMergers`.
     - **The buyer is read into `buyer_ticker` and `buyer_cusip`** (your word, 2026-11-12: it makes sense to have it; first left out because no step of this set needs it). Alpaca names an acquirer in all three files. In a cash merger it is only the buyer. In a merger paid in shares the shares received are the acquirer's, so the same two columns of Alpaca's fill both the buyer and the received share. For this the base class takes each of our columns by name (`read_and_rename_columns`); a rename kept only one of two columns fed by the same column of the source, without a word.
     - **The buyer column is thin for cash mergers.** Alpaca names the buyer in 61 of its 74 cash rows, but in only 4 of the 15 for member tickers (LVMUY for TIF, SMMNY for VAR, HPE for JNPR, PSKY for PARA). It names none for buyers that are not listed (K, TWTR, CTXS, NLSN, CTLT, DAY) and none for three that are (Microsoft for ATVI, Oracle for CERN, American Tower for COR). So an empty buyer does not mean an unlisted one. Of the 49 member rows 34 have a buyer, 27 of them a member ticker. Kept as given: in 6 rows the buyer is the ticker given up (the same-ticker rows), and for WBA it is the code of the right, `931CVR013`.
     - **Empty text is made an empty value** in the buyer's and the received ticker (`empty_text_as_no_value` in `alpaca.py`): four stock mergers give `""` (APO 2022-01-01, FRT 2022-01-01, J 2022-08-29, LIN 2023-03-01). Each is 1 share for 1 into a new CUSIP under the same ticker.
     - **Result in the window, no problem counted:** 70 cash, 72 stock and 24 mixed rows for every ticker; 15, 26 and 8 with a member ticker as the share given up, 49 in all. Alpaca always states the shares held as 1, so the files cannot show whether its cash is per share or per that number of shares; it is read as per share.
     - **What the effective date is, measured against Alpaca's daily bars:** the first day the share no longer trades. 32 of the 49 have no traded day from the effective date on; the last traded day is the session before, or two before (CTLT, ANSS, WBA, HES). CXO and NLSN have one last bar on the effective date itself. Four tickers trade again later as another company (COR from 2023-08-30, INFO from 2024-10-10, COHR from 2022-09-08, DOC from 2024-03-04), for identify.
     - **Kept as given, for identify and reconcile:** ten rows are 1 for 1 under a ticker that goes on trading: the four above, and six where the received ticker is the same ticker (WELL, KKR, KIM, PEAK, PSA with the same CUSIP; CRH with a new one). HES is filed on 2024-09-30 and again on 2025-07-21; it traded until 2025-07-17, so the first is not a merger that happened. JNPR is filed on 2025-07-02 and 2025-07-03. DAY 2026-02-04 is filed twice with two ids and two pay dates. WBA receives 11.45 and 1 of `931CVR013`, a right to a later payment, not a share. Four effective dates fall on a weekend (APO, FRT, KIM on 1 January; CMA 2026-02-01).
     - **Tried on its later use, 2026-11-12** (a check outside the pipeline; your question whether the table works on the data we have). One calculation over the one table: cash plus the ratio times the received share's close, against the given-up share's last close, both on its last traded day. Of the 49 rows: 31 come out within 1% of the last close; 6 are the same-ticker rows and equal it by construction; 4 have no received ticker (APO, FRT, J, LIN) and nothing to price; 4 cannot be priced from the rows as given (WRK, whose received share SW first trades on the effective day; PARA twice, a choice; WBA, whose right has no price, leaving 4.4% of the close unexplained); 4 are off by more (HES 2024-09-30 by 11.6%, the record of a merger that did not happen then; ANSS 5.3%, CMA 5.7%, HES 2025-07-21 4.2%, not looked into). The two double filings (JNPR, DAY) each pass twice. So about a third of the rows need a judgement, and each is a matter of what Alpaca filed, not of the table's shape.
     - **Judged against later datasets and strategies, 2026-11-12** (your demand: not only what is needed now). What is costly to change later is a table's shape, meaning what one row is and what its key is; a column is one line in a declaration, because raw is kept and the pipeline rebuilds from it. The shape holds for: more stocks (small companies, OTC), a second source of mergers (our own names; the record id keeps records of different detail apart), and any strategy that holds a share until it is bought. To add when a source or a strategy asks: a currency for the cash (a foreign buyer); a second row with the same record id for a merger that pays with two other securities, as the unit-split table already does. The buyer was added the same day (above); a strategy about buyers still needs a read by buyer, since reads are by the share given up, and a fuller source of buyers for cash mergers. **Not possible from these files:** a strategy that trades between a merger's announcement and its completion. The files hold no announcement date and no deal that was called off, so every merger is known only from its effective date; that needs a dataset of announcements.
   - **Unit splits, done on 2026-11-12** on their own table `SOURCE_UNIT_SPLITS` (ticker, effective_date, received_ticker, received_shares, shares_held, received_shares_per_share_held, pay_date, cusip, received_cusip, source_record_id). A unit is several securities sold as one, such as a share with part of a warrant; a unit split is the unit given up for its parts. No company is bought and no cash is paid, so it is another kind of event than a merger.
     - **One row for each security received.** A unit can hold two parts or more, so the table has no fixed number of places. No member ticker has a row today, and units are never index members; the table earns its place with a wider set of stocks, where units of a share, a warrant and a right are common among newly listed shell companies, and as a safeguard, since Alpaca filed a merger here once. Rows with the same record id are received together. The key is ticker, effective date, record id and received ticker.
     - Alpaca's record has two places, `new` and `alternate`, so the file is read by two declarations, `AlpacaUnitSplitNewSecurities` and `AlpacaUnitSplitAlternateSecurities`, each giving one row per record. A record with no alternate would come out as a row with an empty value and be counted.
     - **The file's one record is not a unit split but a merger, kept as given for reconcile:** CyberArk (CYBR, not a member) on 2026-02-11 for 2.2005 PANW and 1 of `M26CNT069`. CYBR last closed at 408.85 on 2026-02-10 and PANW at 165.51, so the shares are worth 364.20 and the other part about 44.65: a placeholder for the cash of a merger paid in shares and cash (not checked outside the files). Two rows, no problem counted; none for a member ticker as the share given up; PANW, the share received, is a member.
   - **Security links, done on 2026-11-12** on the table `SOURCE_SECURITY_LINKS` (ticker, effective_date, new_ticker, kind, new_shares_per_old_share, cusip, new_cusip, source_record_id). A share is known by labels: its ticker, which a company can change and another company can take later, and its CUSIP, the number the clearing system gives the share. A link says: what was traded as `ticker` is, from `effective_date`, traded as `new_ticker`. It is what identify needs to follow one security through its tickers.
     - **`kind` says what happened to the holder's line** (you agreed to the column). `rename`: the same security under a new ticker or a new number. `share_class_conversion`: one class of share is turned into another, at a ratio, and ends. The two words are the hand-entered file's; a kind outside them is counted as a problem, since a hand-entered file can hold a slip.
     - **Read whole, not by the tickers asked for.** A link names two tickers and the member may be either: 17 of the 50 rows have only their new ticker among the member tickers (SQ to XYZ; the when-issued lines). So the table has no subject column.
     - **One ratio column, no pair of numbers.** No source of links states two numbers; the hand-entered file states `new_per_old`. A rename is 1 for 1 by its nature, and Alpaca states no number, so its ratio is left empty, not filled in.
     - **The key is ticker, effective date and new ticker.** Several lines can end in one new ticker on one day: DISCA, DISCK and the when-issued WBDWV all become WBD on 2022-04-11; LB and BBWI.WI become BBWI on 2021-08-03.
     - `AlpacaNameChanges` reads `name_changes.parquet`, a file apart from Alpaca's bars: 46 rows, each given the kind `rename`, no problem counted (changed on 2026-11-14: the twelve when-issued rows now get the kind `when_issued_to_regular`; step 6). **Alpaca states only the day it processed the change**, read as the effective date; checked against the daily bars it is the new ticker's first trading day in 40 of the 41 ticker changes. IIVI to COHR is dated 2022-10-18 though IIVI last traded on 2022-09-07 and COHR traded from 2022-09-08. Checked outside the files on 2026-11-12: the company's report to the SEC gives 2022-09-08 for the new name and ticker, and the options clearing notice gives the same day for the new CUSIP 19247G107 (sec.gov, Coherent Corp. form 8-K of September 2022; miaxglobal.com, alert of 2022-09-07). So Alpaca's date is 40 days late and nothing else happened on 2022-10-18. The table is not at fault; the date can only be put right with the bars or the filing, which is the work of identify.
     - **What Alpaca's 46 rows are:** 29 ticker changes; 12 when-issued lines becoming the regular ticker on the day a spun-off share starts (OGN.WI, BBWI.WI, CEGVV, WBDWV, GEHCV, VLTO.WI, SOLV.WI, GEV.WI, AMTM.WI, SNDKV, SOLSV, Q.WI); 5 changes of CUSIP under the same ticker (BG, LH, TEL, APTV, DOC). 38 keep the CUSIP, 3 change both (IIVI to COHR, WWE to TKO, FLT to CPAY). Alpaca does not say which is which, so all are `rename` (your yes, 2026-11-12: the file's own word for all of them is name change); identify decides what a when-issued line is to a security.
     - `ManualSecurityLinks` reads `raw/manual/security_links.csv`: 4 rows, no problem counted (LB to BBWI, DISCA to WBD and PARA to PSKY as `rename`; DISCK to WBD as `share_class_conversion`; each 1 for 1). No CUSIP or record id; the `evidence` sentences are not read, as for the spin-offs.
     - **Tried on its later use** (a check outside the pipeline): for the 45 ticker changes of both sources, the old ticker trades in the session before and the new ticker starts on the day in 44; the one that does not is IIVI to COHR. The close moves by under 10% across 40 of the 44. The four that move more each have another event that day, kept for reconcile: LB to BBWI falls 17.4% (the Victoria's Secret spin-off); FI to XPRO rises from 3.15 to 20.83 (a 1-for-6 reverse split the same day, the one Massive lists under FI); WRK to SW falls 10.3% (Alpaca also files it as a merger for 1 SW share and 5.00); AMTM.WI to AMTM rises 25.6% (when-issued price against the first regular close).
     - **Tickers are taken again by other companies, for identify:** CTRA (Contura until 2021-02-03, Coterra from 2021-10-04), FI (Frank's until 2021-10-01, Fiserv from 2023-06-07 to 2025-11-10), META (a fund until 2022-01-28, then Facebook), COR, GEN, DOC, FB.
   - **Looked for mistakes on 2026-11-12, at your word.** For all 15 corporate-action declarations the rows that come out equal the rows of the file in the window, no file has an empty date or ticker, and no text comes out empty or with spaces around it. For the 7 declarations on Alpaca's spin-offs, mergers, unit splits and name changes every value was compared with the file by record id: none differs, but for the four empty-text tickers made empty.
     - **Found and repaired:** an edit made with the unit splits had left `AlpacaStockDividends` naming two tables, so it could not be read; no test read that class, so the tests stayed green. Two tests now guard it: every declaration names exactly one table, one folder and one file pattern (25 declarations), and the stock dividend is read.
     - **A row with no date is no longer lost** (`in_table_form` in `standardise/raw_dataset.py`). The window filter dropped such a row from every read, without a trace, against the rule that nothing is silently dropped. It is now kept in every read and counted as an empty value. No raw file holds such a row today. Four real reads give the same rows as before.
     - **No code trims hand-entered text** (your word, 2026-11-12): a hand-entered file is typed properly, and a slip is corrected in the file. Text with spaces around it (` LB `) would be kept as typed; no file has any today.
     - **What standardise repairs and what it leaves** (your rule, 2026-11-12): it repairs what needs no other data, which is form only: empty text made an empty value, exact copies dropped, a row with no date kept and counted. Everything that needs the prices or another source is left as given for identify and reconcile: a record filed twice under two ids (it cannot be told from two real events inside one source: Ford's two dividends of 2025-02-18 differ only by id and are both real), a late or wrong date (IIVI to COHR, HES 2024-09-30), a merger filed among the unit splits, a when-issued line among the name changes, two records that are a choice.
   - **Every file of step 5 and its declaration** (window 2021-01-04 to 2026-03-31; rows for every ticker, then for the 629 member tickers; run on 2026-11-12):

     | Raw file | Declaration | Source table | Every ticker | Member tickers |
     |---|---|---|---|---|
     | `alpaca/corporate_actions/cash_dividends` | `AlpacaCashDividends` | `SOURCE_CASH_DIVIDENDS` | 9,295 | 9,240 |
     | `massive/reference/dividends` | `MassiveCashDividends` | `SOURCE_CASH_DIVIDENDS` | 1,009,893 | 9,253 |
     | `tiingo/bars_1day`, column `divCash` | `TiingoCashDividends` | `SOURCE_CASH_DIVIDENDS` | 4,725 | 4,725 |
     | `alpaca/corporate_actions/forward_splits` | `AlpacaForwardSplits` | `SOURCE_SPLITS` | 50 | 50 |
     | `alpaca/corporate_actions/reverse_splits` | `AlpacaReverseSplits` | `SOURCE_SPLITS` | 4 | 4 |
     | `massive/reference/splits` | `MassiveSplits` | `SOURCE_SPLITS` | 6,618 | 65 |
     | `tiingo/bars_1day`, column `splitFactor` | `TiingoSplits` | `SOURCE_SPLITS` | 41 | 41 |
     | `alpaca/corporate_actions/stock_dividends` | `AlpacaStockDividends` | `SOURCE_STOCK_DIVIDENDS` | 1 | 1 |
     | `alpaca/corporate_actions/spin_offs` | `AlpacaSpinOffs` | `SOURCE_SPIN_OFFS` | 28 | 28 |
     | `manual/spin_offs.csv` | `ManualSpinOffs` | `SOURCE_SPIN_OFFS` | 3 | 3 |
     | `alpaca/corporate_actions/cash_mergers` | `AlpacaCashMergers` | `SOURCE_MERGERS` | 70 | 15 |
     | `alpaca/corporate_actions/stock_mergers` | `AlpacaStockMergers` | `SOURCE_MERGERS` | 72 | 26 |
     | `alpaca/corporate_actions/stock_and_cash_mergers` | `AlpacaStockAndCashMergers` | `SOURCE_MERGERS` | 24 | 8 |
     | `alpaca/corporate_actions/unit_splits` | `AlpacaUnitSplitNewSecurities`, `AlpacaUnitSplitAlternateSecurities` | `SOURCE_UNIT_SPLITS` | 1 and 1 | 0 |
     | `alpaca/corporate_actions/name_changes` | `AlpacaNameChanges` | `SOURCE_SECURITY_LINKS` | 46 | 46 (read whole) |
     | `manual/security_links.csv` | `ManualSecurityLinks` | `SOURCE_SECURITY_LINKS` | 4 | 4 (read whole) |

     The one problem counted in any of them is the spin-off Alpaca files twice (XRX to XRXDW, the same key in 2 rows). Massive's three files of tickers in `massive/reference` are not corporate actions; they belong to identify.
   - **Handed to the later steps by step 5**, each with its place above: Alpaca's dividend amounts after foreign tax; the special mark nobody can rely on; dividends compared by the day's total; spin-off factors among the splits of all three sources; Tiingo stating a spin-off as a factor, as cash or as both; RJF's stock dividend; records filed twice (XRX, DAY, JNPR) and a merger record that did not happen (HES 2024-09-30); ten reorganisations among the stock mergers; two records that are a choice (Paramount); the CyberArk merger among the unit splits; Alpaca's late date for IIVI to COHR; the when-issued lines among the name changes; tickers taken again by other companies.
6. **Identify.** Which security each ticker meant on each day, from the membership file, Alpaca's name changes and mergers (they carry a security number that survives a rename), Massive's permanent identifiers, and the hand-entered links. Gives `securities` and `ticker_history`. Its first job is written; its second, the lookup, is not yet.
   - **Two jobs.** First, work out who the securities are: `securities` and `ticker_history`. Second, put the security on every source table, in place of the ticker.
   - **The design, in six points** (your word on it: "the plan does seem to make sense. Especially the structure of the tables"; point 5 was changed the same day after your review).
     1. **Records say who, the bars say when.** A ticker's traded days are divided into stretches in two cases: where the ticker does not trade for a long time (point 2), and where a rename record says the ticker changed hands. That is a rename that brings another security into the ticker (ACE into CB in 2016, PEAK into DOC in 2024), or a rename that takes its security away while the ticker goes on trading for another one (the old IAC became MTCH on 2020-07-01 and a new IAC traded as IAC the same day). The rename links then join stretches into securities. The day of each division is read from Alpaca's daily bars, because a record's date can be wrong (IIVI to COHR is dated 40 days late). A merger record divides nothing by itself; the silence that follows does. So a record the bars contradict cannot split a security: the HES record dated 2024-09-30, after which HES traded on until 2025-07-17.
     2. **A long silence separates, a short gap never does**. The first design divided only where a record said so. But a company can stop trading with no record at all (ABMD, KLG, ZIMV, the three failed banks), and its ticker can later go to another company, also with no record. Then the silence is the only sign, and joining the two would put two companies' prices into one security. How long "long" is, is a setting of the recipe, counted in sessions. On today's files any value from 6 to 657 gives the same 664 stretches: the longest gap inside one security is 5 sessions (IIVIP, a thinly traded preferred share), and the shortest silence that alone separates two companies is 658 sessions (INFO).
        - **No length is safe in general** (your doubt, checked in Alpaca's older bars). Luckin Coffee (LK) did not trade for 30 sessions, from 2020-04-06 to 2020-05-20, and is one company. The ticker AI went from Arlington Asset to the unrelated C3.ai in 31 sessions, from 2020-10-23 to 2020-12-09. So silence is a sign, not a proof.
        - **Proposed length: 63 sessions**, about 90 calendar days. That is the exchanges' own presumed waiting time before a symbol goes to a new security (their shared symbol plan, amended 2016; the exchange that released the symbol can waive it; sec.gov/files/rules/sro/nms/2016/34-77123.pdf). With 63 sessions and the rename of AI to AAIC typed in by hand, both LK and AI come out right.
        - **Every start made by silence stays visible** (your word): each stretch keeps the number of silent sessions before it, and the finished table will carry a doubt for it.
        - **To do, for a sturdier way:** take who held a ticker on a given day from a source that states it. Massive's ticker list can be asked by date, and the SEC's Form 25 dates every removal from an exchange. No free source lists every US symbol change, listing and delisting in one place (Nasdaq's daily list costs 3,500 dollars a month).
     3. **What a ticker means in a source is one line in its declaration.** From it identify makes one small table for the source: "here, ticker T means security S from day A to day B". A new way of using tickers is one more small function.
     4. **One general lookup does the replacing**, for every source and every ticker column (`ticker`, `received_ticker`, `buyer_ticker`, `new_ticker`). It takes the row's ticker, the row's day and the table of point 3. It knows nothing about markets, so a later history of CUSIPs, or company names in news, use the same function. A row it cannot place keeps an empty security and is counted.
     5. **Identify works only on what the recipe asks for** (your point; its form is my choice, at your word "think and decide"). The recipe hands identify the tickers and periods it wants: for this set the membership stays and SPY. Identify never learns what the S&P 500 is; a wider set hands it a longer list. It works in two passes.
        - First, from the wanted tickers it follows the rename links, in both directions, until no ticker is added. The membership file holds only the ticker traded during a stay, so the other names of a member (AAXN before AXON, GAP after GPS) can come from the links alone.
        - Second, it divides and joins those tickers only, keeps the securities that a wanted stay falls in, and names those.
        - Another company under a needed ticker (LandBridge under LB from 2024-06-28) is told apart and gets no name and no row. The finished files hold only members and SPY, and the rename records reach no further (49 of the 50 links name a member ticker), so a name for it would rest on nothing.
        - Every later read asks for the tickers of the kept securities only. The lookup then leaves out the rows that fall in another company's stretch, and counts them.
     6. **A name is an anchor.** `US:FB@2021-01-04` reads "the US security that traded as FB on that day". A rebuild, also one with more history, finds the security that held that ticker on that day and keeps the name; only a security without such a name gets a new one. So the list of names that only grows (D83) is the `securities` file itself, read back by load before a build and handed to identify by the recipe.
        - **The day in a name** (my choice, as proposed): the security's first traded day on or after the window's first day, with the ticker it had that day. DoorDash first traded on 2020-12-09 and is `US:DASH@2021-01-04`; its row still shows the real first day.
        - **Not built yet:** reading the old names back. Until load exists, a name stays the same as long as the window's first day does.
   - **Dividing a ticker into stretches changes no data** (your question). A stretch is one row of a small table: ticker, first day, last day. It is made from each ticker's traded days in Alpaca's daily bars and from the link and merger records. No bar file is split. A bar finds its security later, through the lookup, by its ticker and its day.
   - **The filter gets no step of its own** (your question). The usual rule in such pipelines is to filter where the data is read, as early as possible, and ours does: every `read` takes the tickers wanted. A step of its own would hold nothing but that list. So the list is the first thing identify works out, and the recipe hands it to every read.
   - **What the filter saves.** In the window Alpaca's daily bars hold 20,195 tickers with 14,162,035 traded days. The 629 member tickers and the 23 that the links add hold 768,665 of them, 5.4%.
     - The 23 added tickers: 12 when-issued lines; 7 other names of a member (AAXN, CHK, DINO, GAP, IIVI, SQ, WWE); 4 of other companies, reached through a ticker they once shared with a member (AMR, METV, XPRO, IIVIP) and left out again in the second pass.
     - Other companies under a member ticker: 2,916 traded days, 0.4% (FB from 2025-06-26, LB from 2024-06-28, INFO from 2024-10-10, FI until 2021-10-01, COR until 2021-12-27, GEN until 2021-03-25, CTRA until 2021-02-03, META until 2022-01-28, COHR until 2022-06-30, DOC until 2024-02-29, IIVI from 2023-02-23). They are read with their ticker and left out by the lookup. A read by ticker and period would save too little to be worth a second kind of read.
   - **Point 1 holds on today's files** (a scratch trial). Eleven tickers stop trading for three sessions or more and trade again: FB (763 sessions), LB (730), INFO (658), FISV (610), FI (421), COR (420), GEN (409), CTRA (167), IIVI (115), META (90), COHR (47). Each is a ticker changing hands, and each has a rename or merger record. DOC changes hands with one session between (2024-02-29, 2024-03-04).
   - **How the sources use tickers, seen in the files:**
     - *The ticker traded that day:* Alpaca's bars and corporate actions (ABC's dividends sit under ABC until 2023-08-10), the second minute source (on 2021-08-02 FB trades near 351 and META, a fund, near 14.6), the membership file (FB until 2022-06-09 and META from that day; FISV, then FI, then FISV again), the hand-entered files.
     - *Today's ticker, for the whole history:* Tiingo, IBKR, TradingView. On 2021-03-10 COR closes at 111.83 in all three; at Alpaca that is ABC's close, and COR, then CoreSite, closes at 114.08. Tiingo holds Fiserv's whole history under both FI and FISV.
     - *The company's last ticker, as Massive sees it:* Massive's dividend list. ELV holds ANTM's dividends of 2021. PARA holds ViacomCBS's from 2021-03-12, though today's PARA is another company. A case of its own, settled with the corporate-action tables.
   - **Massive's ticker lists** (`tickers_stocks_active`, `tickers_stocks_delisted`): 36,845 rows, no ticker twice. So a ticker has one row: its holder at the download, or its last one. 633 of the 652 tickers have a row; missing are 9 old names (AAXN, ANTM, BLL, COG, FBHS, NLOK, PKI, VIAC, WLTW) and 10 when-issued lines. The lists give a name, an exchange and a kind for a ticker's latest stretch, not a history; where they give none, name and exchange stay empty. The share-class FIGI is a thin second witness for renames: 11 are shared by two of our tickers (ABC and COR, FI and FISV, MMC and MRSH), and 37 of our tickers have none.
   - **For step 10:** 22 tickers begin or end trading inside the window with no link or merger record. They are new listings (APP, COIN, HOOD, KVUE), spun-off companies (DTM, KD, VSCO and more), three failed banks (FRC, SBNY, SIVB), and three that stop with no merger record at Alpaca (ABMD, last traded 2022-12-21; KLG, 2025-09-25; ZIMV, 2025-10-17; not checked outside the files).
   - **For reconcile:** 8.1 lists OKE and APO at IBKR as another security. On 2025-12-10 their closes equal Alpaca's (73.78 and 149.08); on 2021-03-10 they differ (OKE 44.97 against 50.95, APO 49.80 against 45.53). That looks like an adjustment, not another security. Not confirmed.
   - **Still to write in this step**, one part at a time:
     1. the general lookup and the ticker meanings, tried on Alpaca's daily bars, then Tiingo's, with their closes compared;
     2. Massive's ticker lists standardised: name, exchange and kind;
     3. the membership file standardised, the source of the wanted list;
     4. the corporate-action tables.
   - **The three choices of this step.**
     - *A when-issued line is not part of a security's life* (decided from the bars). BBWI.WI and LB traded on the same eight days at different prices (64.00 and 79.92 on 2021-08-02), and both are filed as becoming BBWI on 2021-08-03. WBDWV and DISCA did the same before WBD. One security cannot have two tickers on one day, so the when-issued line is a line of its own. The twelve such lines in Alpaca's name changes lived 3 to 13 sessions. They now get the kind `when_issued_to_regular` in `AlpacaNameChanges`, told by the symbol: `.WI` at the end, or five letters ending in V. Identify joins only the kind `rename`. This changes step 5, where all 46 rows were `rename`.
     - *The day in a name:* point 6 above.
     - *How Massive's dividend list is read:* still open, decided with the corporate-action tables.
   - **What is written.**
     - `shared/market/security_tables.py` describes the two finished tables: `SECURITIES` (`security`, `doubts`) and `TICKER_HISTORY` (`security`, `ticker`, `first_day`, `last_day`, `first_day_known_at`, `last_day_known_at`, `doubts`).
       - `first_day` and `last_day` are the first and the last day the security traded under that ticker, not the day a company was founded. An empty first day means it already traded under this ticker before our bars begin, and no file of ours says since when; an empty last day means it still trades under it when our data ends. A day that is filled is always a real one: META from 2022-06-09, COIN from 2021-04-14.
       - Two known times, one for each end, stay in the table though no source fills them yet (your word: they are real, useful information).
       - The ticker and day a security was first seen under are not repeated as columns; they are inside the name.
       - A name given twice, or ending in `.2`, is counted as a problem: it would show a fault in the data or the code.
       - The table lists the doubts its rows can carry, each with its sentence for the legend: `first_day_rests_on_silence`, `last_day_rests_on_silence`, `rename_day_differs_from_record`. `Table.doubts` in `shared/table.py` holds such a list for any table, and `count_problems` counts a doubt that is not in it.
       - Name, exchange and kind are added with Massive's ticker lists.
     - `identify/market/securities.py`, in the order the data flows:
       - `renames_to_another_ticker` and `tickers_reached_through_renames`: the true renames, and the tickers to read (629 wanted, 640 with the tickers the renames lead to).
       - `renames_dated_from_the_bars`: each rename with its rename day, the day the bars show it; a rename whose new ticker never trades keeps an empty one, so that it can be counted.
       - `ticker_stretches`: each ticker's days divided at every rename day and every long silence. Each stretch has its first and last day seen, its first and last day where known, the silent sessions before it, and whether each end rests on a silence alone. Its comment states its assumptions and risks.
       - `stretches_joined_into_securities`: renames tie stretches into securities. Two renames that claim one stretch are both refused, so a true tie is lost each time: the price of not guessing. Every rename that ties nothing prints a notice with its reason.
       - `stretches_of_wanted_securities`: keeps the securities that a wanted period fits, whole. A period that fits none, or several, prints a notice. A last day after the window is left empty.
       - `stretches_with_security_names`: each security's name, from its first stretch in the window.
       - `ticker_history_rows` and `securities_table`: the two finished tables.
       - `securities_and_ticker_history`: the one call that runs them in order. The recipe gives it the days of Alpaca's minute bars from some months before the window to some after, the links, the wanted periods, the window, the country and the long silence.
     - **On the real files** (Alpaca's minute bars, long silence 63 sessions): 631 wanted periods on 629 tickers give 609 securities and 637 rows under 636 tickers, each wanted period fitting exactly one security. No problem is counted and no notice is printed.
       - 583 securities have one row, 24 have two, 2 have three (Fiserv: FISV, FI, FISV; Paramount: VIAC, PARA, PSKY).
       - Doubts: 31 first days and 37 last days rest on silence; 2 rows carry the one rename dated differently (IIVI and COHR).
       - The rules that need several rows hold: no ticker means two securities on one day, no security has two tickers on one day, a blank first day is always a security's first row and a blank last day its last.
     - **Tests:** `development/tests/test_identify.py`, 12 tests on small made-up bars, one for each trap. They hand the days over newest first, so every part must sort for itself. One more test in `test_standardise.py` fixes which symbols count as when-issued. 82 tests pass, and 21 deliberate breaks of copies of the code are each caught.
     - **Not marked yet:** the hand-entered links carry no mark of their source, so a row joined only by one of them does not say so.
   - **What was verified**, in the data and against public sources (company releases, SEC filings, exchange notices):
     - **The 12 tickers with two stretches:** all 24 first and last days match public sources, none off by a day. Eleven are two different securities; FISV is Fiserv both times (Nasdaq as FISV, the NYSE as FI from 2023-06-07 to 2025-11-10). Alpaca's CUSIPs agree: they differ across the two stretches of the eleven and are equal for FISV. Two details: Genesis Healthcare (GEN) left the NYSE for the OTC market as GENN, on indirect evidence only; the preferred share that traded as IIVI converted on 2023-07-03, the session after its last trade.
     - **Silences:** 78 in the bars of the 652 tickers. 12 lie between two stretches. 66 lie inside one, in 5 tickers: IIVIP 57, the fund INFO 4, IIVI as the preferred 2, BIIB 2, BBWI.WI 1. The longest is 5 sessions, 8 calendar days. 647 tickers trade on every session of their life. The market itself is never closed for more than 4 calendar days.
     - **Looked for a change of hands the method missed, three ways; none found.**
       - *A change of CUSIP inside one stretch.* Alpaca states a CUSIP for 545 of the 664 stretches: one CUSIP in 525, more than one in 20. Of the 20, 13 have a record (a name-change record under the same ticker, a reverse split, a merger into the same ticker) and LRCX changed with its split. The other six are the same company with a new number, each confirmed in SEC filings: APA (new parent, 2021-03-01), BLK (new parent, 2024-10-01), STX (new parent, 2021-05-19), TPL (trust to corporation, 2021-01-11), LUMN (new legal name, 2021-01-22), HFC (new parent, 2022-03-14, DINO from the next day). The 119 stretches without a CUSIP statement cannot be checked this way.
       - *A jump of the close by more than 1.5 times overnight inside a stretch:* 89 of 816,189 stock-days. 54 have a split or spin-off record. The other 35, in 26 tickers, were each looked up (your word: check). Every one is the same company on both days, with news that explains the move: results and outlooks (AAP, DXCM, NFLX, FMC and others), the bank failures of 2023 (FRC four times, SIVB), a short seller's report (GL), a takeover offer (ZIMV 2025-07-21). None is a split, a spin-off or a ticker changing hands. 27 of the 35 pairs of closes match Yahoo to the cent; the two ZIMV closes of 2023 could not be matched to the cent.
       - *A start or an end with no record:* the 16 tickers that start inside the window, and DASH and ABNB just before it, are all new listings: six first sales or direct listings and twelve spin-offs. The six that end are real ends (next line).
     - **Ends with no record in our files; the events are real, so the files are incomplete.** ABMD: bought by Johnson & Johnson, completed 2022-12-22, 380.00 in cash and a right to a later payment. KLG: bought by Ferrero, 2025-09-26, 23.00 in cash. ZIMV: bought by ARCHIMED, 2025-10-20, 19.00 in cash. The three banks were closed by their regulators and their shares went on trading off the exchanges: SIVB as SIVBQ from 2023-03-28, SBNY under the same ticker from 2023-03-28, FRC as FRCB from about 2023-05-03. For step 10.
     - **Records that are wrong or doubled.** HES dated 2024-09-30: that day the FTC cleared the deal; the merger closed on 2025-07-18 and HES last traded on 2025-07-17. JNPR: completed 2025-07-02, last traded 2025-07-01; the second record, dated 2025-07-03, is unexplained. DAY and the XRX spin-off are filed twice. IIVI to COHR is dated 40 days late.
     - **The rules on using a ticker again** (the exchanges' shared symbol plan): no fixed waiting time. A symbol may go to a new security only if that would not confuse investors, and since 2016 not within 90 calendar days without the consent of the exchange that released it.
     - **A ticker taken over with no silent session happens, between related companies.** In Alpaca's older bars: CB on 2016-01-15 (127.26 to 109.38), JCI on 2016-09-06, IAC and MTCH on 2020-07-01 (IAC 323.40 to 106.71), FOXA and FOX on 2019-03-19. Also found in public sources: GOOG 2014, NWSA 2013, AA 2016, Z 2015, UA 2016, IR 2020, CZR 2020, SIRI 2024. Each has a rename; without that record each of them stays one stretch.
     - **Between unrelated companies** the quickest found is C, from Chrysler to Citigroup in 14 sessions in 1998, and after 2008 AI in 31 sessions. Only well-known names were searched, not small companies or funds.
   - **Found on the way, for later files:**
     - *When-issued lines (file 3).* All twelve spin-offs traded first under a when-issued ticker (DTM WI, VSCO WI, EMBCV, FTREV, VSNTV and others), and Alpaca's name changes hold none of those twelve. Its records cover when-issued lines for twelve other shares only. So a security's life cannot include its when-issued days evenly for all.
     - *The lookup (file 4).* SIVB and FRC traded before the open on the morning after their last regular session (2023-03-10 and 2023-05-01). A stretch ends on the last day with a daily bar, so those minute bars fall after it.
     - *The exchange (file 5).* COHR moved from Nasdaq to the NYSE on 2023-02-23 and kept its ticker. An exchange can change inside one stretch.
   - **What identify assumes, and where each assumption is handled.**
     1. **The set is chosen with hindsight.** It holds every share that was a member at any time in the window, for its whole life in the window: 87.1% of those shares' trading days are inside the index, 6.9% before joining (79 shares) and 6.0% after leaving (73 shares). So in 2021 it already holds shares that only join in 2026 (VRT, CIEN, LITE). A strategy on the members of each day is unbiased only if it picks its shares by membership on that day, and the layer that serves data must make that the only way. A strategy that looks beyond the members of the day, such as one that predicts who joins, cannot be unbiased on this set: it needs every share that traded. That is for the gold set or a wider set.
     2. **Trading off the exchanges is out of scope; the price a share fetched after leaving is not.** A share that leaves its exchange can go on trading over the counter (OTC): no exchange, dealers quote prices and the trades are reported to FINRA. The exchanges' feed does not carry it, and not every broker lets a trader buy it. Three members did: SIVB (as SIVBQ from 2023-03-28), SBNY (under the same ticker from 2023-03-28) and FRC (as FRCB from 2023-05-03).
        - Each share's life comes from its exchange trading only. Rows of other sources on OTC days (the second minute source, TradingView, IBKR, Tiingo and Massive hold them) find no share in the lookup and are counted, not lost.
        - Putting the OTC bars into the set was weighed and not chosen for now; it is planned for later (part 12). It would add a whole life of trading that only one minute source records, the second one, which has no licence and never decides alone; it would need hand-entered links (FRC to FRCB, SIVB to SIVBQ); and that source's extra days add noise to identify (an unrelated older SOLS, single prints that would move a last day). The one thing it would give that matters is the price a holder could still get.
        - That price comes instead as an exit record in step 10, as the standard US research data does with its delisting return: the day a share left its exchange with no merger, and the first price it fetched off the exchanges. For SIVB: its last regular close was 106.04 on 2023-03-09; its last exchange trades were before the open on 2023-03-10, down to 33.40 and 39.40 at 08:35, when Nasdaq halted it; off the exchanges SIVBQ first traded on 2023-03-28 at 4.50 before the open and closed that day at 0.40 (the second minute source; InvestorPlace reports an open of 0.53). Without such a record, a backtest would value a stuck holding at its last exchange price.
     3. **A share's days come from Alpaca's minute bars, not its daily bars.** The days on which a ticker traded are what identify reads to find where a ticker changes hands; it decides no value, so it uses one dataset of one source and leaves comparing sources to reconcile.
        - Alpaca's daily bars cover the regular session only. 14 ticker-days have trades only outside it, and with daily bars those minute bars would find no share: SIVB on 2023-03-10 (11.0 million shares before the halt), FRC on 2023-05-01 (16.2 million), HES on 2025-07-18, and single prints for COR, SBNY, TIF, BIIB and IIVIP.
        - Alpaca's minute bars cover 04:00 to 20:00, the same hours as the set's minute bars, so every minute bar's day lies inside a share's life.
        - The daily bars hold 70 traded days that the minute bars do not, all inside the lives of two thin funds (FB and INFO from 2024 and 2025), none a first or last day. So the minute bars alone lose nothing, and adding the daily bars would only mix two datasets for no gain.
        - Built from the minute bars, the stretches are the same as from the daily bars but for six last days, each one day later: COR, FRC, HES, SBNY, SIVB, TIF. Reading the minute bars' days for the wanted tickers takes about two minutes, against two seconds for the daily bars.
     4. **A rename is taken to mean the same share, one for one, with nothing else.** Five renames come with another record on the same day: WRK to SW (plus 5.00 in cash), PARA to PSKY (or 15.00 in cash), FI to XPRO (a 1-for-6 reverse split), LB to BBWI (the Victoria's Secret spin-off), FBHS to FBIN (the MasterBrand spin-off). All five records are in our files. The tie is right; that day's return comes out right in step 10 only if those records are placed on the renamed share (point 5).
     5. **Records filed under a ticker that means no share on their day:** 117 of 9,566 corporate-action records of our tickers in the window. 35 are mergers, dated the day after the share's last trade, as mergers are; the LB spin-off and the FI split are filed under the old ticker on the rename day; 80 are dividends, most filed by Massive under a company's later ticker. A plain lookup by ticker and day loses them. The lookup must place them: a merger on the share whose stretch ended just before, a record on a rename day on the renamed share, and Massive's dividends through its own ticker meaning.
7. **Coverage.** For each source, security and day: how many minute bars and how much volume it holds, next to the others. A source that holds a fraction of a day is not heard on that day.
8. **Reconcile minute bars.** Alpaca's bar where Alpaca covers the day, the second source's where it does not. Each bar is marked with its source and with whether the other source agrees.
9. **Reconcile daily bars.** The official open, high, low, close and volume by the rule of part 9; `open_known_at` and `close_known_at` by 3.6; marks where sources differ.
10. **Reconcile corporate actions.** Each tested against the price change on its day.
11. **Membership** on permanent names.
12. **Validate** (part 10).
13. **Load**: the files, their fingerprints, the legend.
14. **The data chapter** of `dokimos_explained.md`.

---

## 8. Everything to look out for

Each line is a real case from the raw files or from the last build. The pipeline must come out right on all of them.

### 8.1 Tickers and securities

- **Renames:** LB to BBWI, COG to CTRA, VIAC to PARA to PSKY, DISCA to WBD, CDAY to DAY, FBHS to FBIN, GPS to GAP, ABC to COR, FB to META, ANTM to ELV, FLT to CPAY, RE to EG, PKI to RVTY and more.
- **A conversion, not a rename:** DISCK to WBD, a share class turned into another.
- **One ticker, two companies:**
  - META was a fund in 2021 (14.74) while Facebook traded as FB (358.94);
  - LB is LandBridge later;
  - CTRA traded before 2021-10;
  - PARA is another company after 2025-08;
  - 48 ticker-days in the last build.
- **A company for one day:** AMTM on 2024-09-30 had to be merged into its successor.
- **Spellings by vendor:** `BRK.B` and `BRK/B`; warrants `X.W` and `XW`; two different securities can share a spelling.
- **When-issued tickers:** `OGN.WI`, `BBWI.WI`, `WBDWV` turn into the regular ticker.
- **Exchange test symbols.**
- **Which ticker a source uses:** Alpaca, as traded that day; Tiingo and TradingView, today's ticker for the whole history; IBKR finds no renamed or delisted names under the old ticker (DRE, FBHS, FLIR, FRC, GPS, HES and more).
- **A vendor's series that is another security for a stretch:**
  - PARA at Tiingo and IBKR, 2022-02-18 to 2025-08-06;
  - OKE and APO at IBKR;
  - 17 TradingView tickers, 15 of them foreign listings (`SET:EA`, `XETR:DTE`, `NSE:HAL`, `IG:DOW`).
- **IBKR keeps a company's whole history under today's ticker:** its MRSH holds MMC's years, its TKO holds WWE's, its COHR holds IIVI's. Matching by ticker and day then pairs the wrong rows; it must be matched by security.
- **Hand-entered links:** four are kept (LB to BBWI, DISCA to WBD, DISCK to WBD, PARA to PSKY).
  - Three were removed on 2026-11-11 because Alpaca's name changes hold them exactly, same day and same security number: COG to CTRA (2021-10-04), CDAY to DAY (2024-02-01), VIAC to PARA (2022-02-17).
  - PARA to PSKY stays, against my earlier count of four. Alpaca files it as a merger into a new security number, with two records for the same day: one PSKY share per PARA share, and 15.00 in cash per share for holders who chose cash. The hand-kept row is what says the share line continues.
- **Alpaca's name changes also hold the when-issued steps** (`BBWI.WI` to BBWI, `WBDWV` to WBD) and the earlier life of a reused ticker (the old CTRA became AMR on 2021-02-04).
- **Detecting renames and spin-offs by rule was judged too complex** (your decision); the hand-entered records stay.
- **Names come from a list that only grows** (D83), so a rebuild gives every security the same name again.

### 8.2 Membership

- **One file**, reconciled from two histories that differed on 11 member-days of 662,650. All 11 went one way, settled by S&P's own announcements.
- **S&P's habit on spin-offs:** it adds the new company on its first trading day and removes the displaced member a day later (OGN, GPS, VNO, DXC, VFC, XRAY). It held MasterBrand and Fortrea for two sessions. PHINIA on 2023-07-05 was in neither history and was added.
- **Spun-off companies are members for their first trading day** (checked 2026-11-11). S&P's rule since 2015-10-01: a company spun off from an index member is added to the parent's index before its first trading day, and removed after that day if it does not qualify. S&P's release then moves it to a smaller index the next trading day and lists no S&P 500 line for the one day.
  - Twelve such stays were added to the membership file, each with S&P's release and the rule as its evidence: DTM 2021-07-01, VSCO 2021-08-03, SLVM 2021-10-01, KD 2021-11-04, ONL 2021-11-15, ZIMV 2022-03-01, EMBC 2022-04-01, KLG 2023-10-02, MRP 2025-02-07, SNDK 2025-02-24, RAL 2025-06-30, VSNT 2026-01-05. The file now has 1,278 rows.
  - They rest on the rule, not on a line in S&P's table, so they carry a doubt of their own.
  - Four others do not apply: the parents of THNPF, GRAL and XRXDW had left the index before the spin-off, and AMTM was already in the file from its first day.
  - RAL was also the ticker of another member until 2001: one more reused ticker.
- **No announcement dates.** Of the 618 stays that touch the window, 505 began before it, 113 begin inside it and 115 end inside it. All are known only by the day they took effect, so their known time is left empty (3.5) and they carry the doubt `no_announcement_date`. A strategy may use each stay from its first day (3.5). S&P's own announcements are dated, so the real dates can be collected for the gold set.
- **Only the window was reconciled.**

### 8.3 Time

- **Clock changes** in New York: 16:00 is 20:00 or 21:00 UTC.
- **Ten half days**, closing at 13:00, found from the data: 2021-11-26, 2022-11-25, 2023-07-03, 2023-11-24, 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24.
- **Alpaca's month folders split at midnight UTC**: the 19:00 to 20:00 hour of a month's last day sits in the next month's folder.
- **A few bars start at 20:00.**
- **Everything in part 3.**

### 8.4 Minute bars

- **Alpaca's four lost dates:** 2021-04-19, 2021-10-25, 2022-01-24, 2022-03-08.
  - For 286 to 372 of about 505 members it holds only the first minute, or the first 75 on 2022-01-24.
  - On 2022-03-08 about 70 members have no regular bar at all.
  - The second source has the whole day; its highs and lows match IBKR's on 96% of these stock-days.
  - No other date is like these.
- **The second source's eleven dates with holes:** 2022-08-24, 2022-09-09, 2022-09-28, 2022-09-30, 2023-03-10, 2023-03-13, 2023-03-14, 2023-03-28, 2024-11-13, 2024-11-15, 2024-12-05 (last build).
- **Minutes with no bar:** 7.7% of regular-hours minutes; only 35% of stock-days have a bar in every regular minute. Thin, expensive names most (MTD, AZO, NVR, BKNG, TPL). The data cannot tell "no trade" from "missing", so a gap counts as no trade.
- **The second source against Alpaca:** it leaves some trades out (its day high and low matched the official ones 51% of the time against 97%, last build); no one-minute shift between the two.
- **Absurd values** in the second source, such as a high of 199,999.99.
- **Prices finer than a cent** are real: about a third of Alpaca's minute closes, and more outside regular hours.
- **Duplicate bars.**
- **The minute holding the closing auction** mixes it with after-hours trades (3.6).
- **2023-01-24.** The NYSE ran no opening auction for 2,824 shares. It cancelled about 4,341 trades in 251 of them and marked about 1,369 more, in 84, out of the day's high and low.
  - Alpaca's minute bars and IBKR carry the corrected record: they agree on 48 of 50 disputed highs and 49 of 53 lows.
  - The second minute source still holds cancelled prices.
  - Alpaca's daily bar holds a few (8 highs, 4 lows).
  - TradingView shows only its own exchanges.
  - Wild prices that were not cancelled stay: they were real trades (AT&T's low is 20.7% under the previous close).
- **Bars taken from the second source have no trade count** and are marked. The old set had 543,089.

### 8.5 Daily bars

- **The open and close are auction prices**, not the first and last trade.
  - The last regular minute's close equals the official close on 24.8% of stock-days (median gap 1.6 hundredths of a percent, largest 8.3%).
  - The first regular minute's open equals the official open on 89.0% (NYSE 97.9%, Nasdaq 69.2%).
  - SPY 2021-01-04: official close 368.97, last regular minute 368.85.
- **Daily bars cannot be rebuilt from minute bars** (D91). Exact matches: close by the best rule 99.2%; high 99.3%; low 99.3%; volume under 0.2%.
- **How far off a rebuilt value can be**, against Alpaca's daily bar:

| Value rebuilt from minute bars | Largest gap | Stock-days off by over 1% |
|---|---|---|
| Close, from the last regular minute | 8.3% | 564 |
| Close, by the best rule (average price of the busiest minute after the close, rounded to the cent) | 4.6% | 45 |
| Open, from the first regular minute | 5.0% | 275 |
| High | 37% | 292 |
| Low | 393% | 270 |
| Volume | 79% short | short by over 10% on 8.9% of stock-days |

  The largest high and low gaps are faults in the daily bar, listed below.
- **Minute volumes add up to 97% to 99% of the daily volume.** What the daily volume counts is to be checked in step 9.
- **For SPY the closing price is hard to find in the minute bars** (79%).
- **Zero-volume placeholder rows** in Alpaca's daily file.
- **921 stock-days where Alpaca's daily bar and its minute bars differ by more than 1%**, every one traced:

| Cause | Stock-days | Who is right |
|---|---|---|
| The four lost dates | 548 | the second minute source and the other daily sources |
| The official open is not the first trade | about 270 | both; they are two things |
| A daily high or low that no minute bar reaches | 72 | not settled; see below |
| 2023-01-24 | 11 | Alpaca's minute bars and IBKR |
| Real auction moves, such as AMTM on 2024-09-30 | 24 | the daily bar; every daily source agrees |

- **Lone highs and lows.**
  - Both minute sources agree with each other on 66 of the 72, and IBKR with them on 61 of 67.
  - Tiingo, TradingView and Massive mostly carry the same value as Alpaca's daily bar, so the daily sources are one witness here, not four.
  - You pointed out the minute bars may be the inaccurate side. The data cannot say, so the official value is kept and marked (part 9).
  - **What they most likely are:** real, reported trades away from the market's prices, such as block trades. IBKR leaves those out by its own rule, and it sides with the minute bars. So both sides are right: the daily sources give the official record, the minute bars and IBKR give ordinary trading.
  - **Such a price fills no order** (decided 2026-11-11, on what is most realistic). An ordinary order rests on an exchange and fills only when the public price there reaches it. On those days the public price never got there in either minute source or at IBKR; the trade was most likely arranged away from the exchange and only reported. So an order is tested against the prices the minute bars show, never against a daily high or low they do not reach.
  - Alpaca alone is wrong on a few: NVDA 2024-06-10 (daily high 195.95, minutes 123.10), MRK 2021-06-11 (daily low 15.32, minutes 75.60), TSLA 2021-03-01 and 2021-03-04.
- **Alpaca's daily close is sometimes the last regular trade, not the auction's price:** 68 stock-days found so far, 35 of them on 2022-02-24 (3.6). The other daily sources and the minute bars agree on the auction's price. The last build saw the same: AAPL on 2022-02-24, Alpaca 162.51 against 162.74 in the auction, at Tiingo and at IBKR; and CBOE's closes in early 2021 are half-cent last trades (92.795).
- **Gaps under 1% are not examined.** The highs and lows differ at all on about 0.7% of stock-days.
- **Alpaca's own daily bar was outvoted** by two other sources on about 1,300 opens, 520 highs, 560 lows and 290 closes (last build).
- **Thin second source in the old set:** 65,243 daily opens had no second source. The new set marks such values.
- **The daily sources agree** with Alpaca's daily close: Massive 99.97%, Tiingo 99.67%, TradingView 97.96% (about 99.8% without its 17 wrong tickers); on the open 99.99%, 99.15%, 97.55%.

### 8.6 Corporate actions

- **Without them prices lie.** Without its spin-off IBM shows a false 4.9% one-day loss, L Brands 17%. Before NVDA's split, Alpaca says 1208.88 and IBKR 120.888.
- **Splits:** 64 records, 55 used (last build). Nine "splits" at Massive on spin-off days are the spin-off itself. SLG 2021-01-21 (0.9716, a reverse split with a special dividend) is not confirmed by the price.
- **Dividends:**
  - a few differ by source, and one source repeats one;
  - ADR amounts are net of withholding;
  - five spin-offs are filed as cash dividends.
- **No dividend is dropped** (changed on 2026-11-11 after your question "won't we miss any?"). Every dividend that any source reports is kept, with the number of sources that report it. One reported by a single source gets the doubt `one_source`.
- **Dividends are compared per security, not per ticker.** By ticker, 209 of 9,322 dividends look like one-source, but most are one dividend listed under an old and a new ticker: PKI at Alpaca and RVTY at Massive, ABC and COR, RE and EG. So this comparison runs after the identify step.
- **Counts by ticker, before that step:** Alpaca 9,186, Massive 9,096, Tiingo 4,725 (335 tickers). Alpaca and Massive both report 9,014 and agree on the amount for 97.9% of them. On the days Tiingo covers, 4,572 of 4,758 are in all three lists.
- **A fourth witness against misses: IBKR.** It gives one daily series adjusted for dividends and one not; their ratio steps on every ex-date.
  - On the 549 tickers it covers, 8,659 steps were found.
  - Every step has a dividend in our lists, except 41 steps in three tickers, and all 41 are a matter of names: IBKR's MRSH holds MMC's history, its TKO holds WWE's, and its OKE is another security in those years.
  - So IBKR shows no dividend that our lists lack.
  - The other way: 99.93% of dividends in all three lists have an IBKR step, 97.9% of those in two, 72% of those in one.
- **A wrong dividend exists too.** Alpaca alone lists 5.00 for LMT on 2021-03-09, between two real dividends of 2.60; IBKR shows no step that day.
- **More dividend faults the last build found**, all to be caught again:
  - Alpaca files two dividends of 0.08 whose payment date is weeks before their ex-date (NWL 2021-06-30, ALL 2023-03-30), and 0.025 for EFX; no other source has them;
  - Tiingo repeats real dividends on extra dates (BG 2021-10-15; APH, AOS, MKTX, CARR);
  - FCX: Alpaca and Massive give 0.075, the base dividend; Tiingo and IBKR give 0.15, the amount paid;
  - CRH declares in euros, and Alpaca and Tiingo convert at different rates (under 3% apart);
  - Massive files a renamed company's dividends under its later ticker (ViacomCBS's under PARA);
  - Tiingo and Massive both lack ABC's dividends of 2021, so two silent sources do not prove a dividend wrong.
- **Prices alone cannot confirm a single dividend** (you asked on 2026-11-11). A typical dividend is 0.52% of the price; a typical overnight move is 0.44%, and one in ten is over 1.5%. Over 9,163 ex-dates the price does fall, on average by 84% of the dividend, so the lists are right as a whole. But only 7 dividends are large enough to stand out from an ordinary overnight move. IBKR's two series are daily data too, and they show each one.
- **The check that runs on every build:** a dividend with no step in IBKR's series, or a step with no dividend, is listed and gets a doubt. Very small dividends (MGM's 0.0025) are below what the ratio can show, and about 70 tickers are not at IBKR; those lean on Tiingo's adjusted series through the total-return check, or stay marked.
- **Dividend known times:** Massive's declaration date gives the known time, a median 22 days before the ex-date. 176 of 9,221 have none, and some declaration dates fall after the ex-date.
- **Splits had no known time at all** in the old set.
- **Spin-offs:** 29, of which three are hand-entered (MRK and OGN, LB and VSCO, IBM and KD). Their dates are confirmed by the new share's first trading day; their ratios only roughly (IBM within 1.3%, Merck within 2.8%).
- **A spin-off's value** is the ratio times the new share's close on the ex-date. It is unknown when the new share has no price (THNPF, XRXDW, MRP).
- **A spin-off whose ex-date comes before the new share exists: Millrose** (researched 2026-11-11). Alpaca gives 2025-01-21 as the ex-date and it is right: Lennar's filing says its shares traded without the right to Millrose from the record date, 2025-01-21. Millrose itself first traded on 2025-02-07, thirteen sessions later. Lennar closed at 141.54 on 01-17 and 133.14 on 01-21. So the value that left Lennar on 01-21 could only be known on 02-07 (half a Millrose share at 26.74): a known time later than the day it happened.
- **In 22 of Alpaca's 29 spin-off records the ex-date is the new share's first trading day.** The others: Millrose; THNPF, which has no bars; a second handout of Amentum shares by Jacobs on 2025-05-16; XRXDW, filed twice; BDX's unit merged into Waters, an existing company, on 2026-02-10; and one after the window.
- **Vendors' adjusted series** value a spin-off before the ex-date, so those days never match.
- **IBKR's adjusted series** is an independent check on splits and spin-off values, the hand-entered ones included. A wrong split shows as a price off by 2 or 10 times.
- **Exits:** 28 by cash, stock or mixed merger. One stock dividend no price confirms (RJF 2023-04-13).
- **Spin-offs were stored twice** in the old set.

### 8.7 How it is built

- **Each step runs alone and can be run again.** The old build needed many reruns in a fixed order.
- **Month by month.** A whole-set join ran out of memory at 4.4 GB last time.
- **Nothing but data in the data folders.**
- **Every cleaning rule visible in one place.**
- **The edit log records edits.** The old one had 763 rows that all said "built by".
- **The last build's data checks missed three faults:** an open end stored as a largest number, different kinds of event mixed in one table, and a limit set too high.
- **Second-source licence:** its bars are marked by source, so a set that is published can leave them out.

---

## 9. How a value is chosen between sources

Proposed; confirmed when the daily bars are reconciled. You asked for a clear rule and said you could not think of one. It answers one question: when sources give different numbers for the same day, which number goes into the set? It asks four things, in order.

1. **Are they really the same thing?**
   - Example: Apple, 2021-03-10. The daily bar's open is 121.69; the first minute bar opens at 121.54. One is the opening auction's price, the other the first trade of the day.
   - Both are right, so there is nothing to choose. The daily bar keeps 121.69; the minute bar keeps 121.54.
2. **Did the source see the whole day?**
   - Example: on 2022-03-08 Alpaca holds one minute of the day for most shares, and its daily bar is built from that one minute.
   - A source that holds a small part of a day is left out for that day. The others decide.
3. **Do two different kinds of source say the same?**
   - Example: JNJ, 2022-02-24. Alpaca's daily bar says the close is 158.24; TradingView says 158.14; the minute bars show 423,829 shares at 158.14 in the closing auction.
   - A daily source and the minute bars agree on 158.14, so 158.14 goes in.
4. **Is a daily high or low never seen in the minute bars?**
   - Example: Costco, 2025-03-31. Four daily sources say the high is 995.00; no minute bar in either minute source goes above 948.56.
   - The data cannot say which side is wrong. The official 995.00 stays, with the doubt `not_reached_in_minute_bars`.
   - **When the gap is large, a second opinion is fetched** (your wish, 2026-11-11). See below.

Whatever these four do not settle keeps the official value and gets a doubt, with the other values recorded.

**The small margin (your decision, 2026-11-11).** Two numbers count as the same when they differ by no more than a margin so small it cannot change a result. Its size, decided 2026-11-11: one cent, or 0.01% of the price, whichever is larger.

- **It changes no stored price.** It only decides whether a value counts as confirmed or gets a doubt.
- **An exact match is always tried first**, the margin only after it.
- **What it does**, on 661,897 stock-days: the daily high equals the minute bars' high exactly on 99.37% and within the margin on 99.54%; the low on 99.39% and 99.55%.
- **The two minute sources need a wider one.** The second source rounds to the cent and leaves some trades out. In June 2023, on 3.7 million shared minutes in regular hours, its close equals Alpaca's exactly on 62.0%, within the margin above on 84.4%, within 0.1% on 99.4%, and never differs by over 1%. So a minute bar gets the doubt `second_source_differs` only beyond 0.1% (decided 2026-11-11).
- **Both sizes are settings in the recipe**, written with their reason.

**A second opinion for large gaps.** For a daily high or low more than 1% away from anything in the minute bars (72 stock-days), the value is looked up at one more source outside our downloads. Tried on 2026-11-11 with Yahoo's daily data on seven of them:

| Case | Alpaca's daily bar | Minute bars and IBKR | Yahoo | Outcome |
|---|---|---|---|---|
| NVDA 2024-06-10, high | 195.95 | 123.10 | 123.10 | Alpaca's daily bar is wrong |
| MRK 2021-06-11, low | 15.32 | 75.60 | 75.61 | Alpaca's daily bar is wrong |
| VZ 2026-01-08, low | 10.60 (also Massive) | 40.06 | 40.06 | Alpaca's and Massive's daily bars are wrong |
| COST 2025-03-31, high | 995.00 | 948.56 | 995.00 | still split |
| CCL 2022-08-24, high | 10.95 | 10.12 | 10.95 | still split |
| GILD 2025-04-25, low | 93.37 | 101.02 | 93.37 | still split |
| META 2025-12-12, high | 711.00 | 652.01 | 711.00 | still split |

- **Where the second opinion sides with the minute bars**, the daily value is corrected to it, and the correction is recorded with its evidence in `raw/manual/`, like the other hand-kept records.
- **Where it sides with the daily sources**, the trade is in the daily record of several vendors and in no minute bar. IBKR's rule (part 4) explains it well enough for now: most likely a trade away from the market's prices. The official value stays, with its doubt.
- **Single trades are not downloaded now** (your decision, 2026-11-11: it would take long and is not needed yet). They are left for the gold set.
- **All 72 were looked up on 2026-11-11.** Yahoo's values are kept as they came in `raw/yahoo/bars_1day.csv`, with the day fetched and the address used. The outcomes below are worked out from the sources each time the pipeline runs; they are not stored as a hand-kept file.

| Outcome | Cases | What follows |
|---|---|---|
| The second opinion gives the minute bars' value | 6 | Alpaca's daily value is wrong and is corrected: TSLA 2021-03-01 and 2021-03-04, CMI 2021-06-01, MRK 2021-06-11, NVDA 2024-06-10, VZ 2026-01-08 |
| The second opinion gives the daily bar's value | 60 | the official value stays, with its doubt; no order fills there |
| No second opinion | 5 | the ticker is no longer at Yahoo (COG, JNPR, ANSS, DISH, K); the official value stays, with its doubt |
| The second opinion gives neither value | 1 | PARA 2024-04-04; stays, with its doubt |

- **The gap runs both ways.** In 53 of the 72 the daily bar goes further than the minute bars. In 19 it is the other way round: the minute bars hold a price outside the official day's range (J on 2021-08-03: 135.95 in both minute sources and at IBKR, against an official high of 133.19). Those get their own doubt, `minute_bars_beyond_daily`.
- **A limit of this check.** My minute figure included the ten minutes after the close. On a few earnings days (NFLX 2024-01-23 and 2025-01-21, QCOM 2024-11-06) the price had already jumped in those minutes, so those rows need a second look when the daily bars are reconciled.

**On an ordinary day** none of this is needed, and the simpler rule applies (proposed 2026-11-10, no objection): Alpaca's value when at least one other source backs it; otherwise the value two others agree on; otherwise Alpaca's, with the doubt `one_source`.

**Uncertain rows are marked in general** (your wish, 2026-11-11), through the `doubts` column of part 5, so the gold set can start from exactly the rows that need work.

---

## 10. Checks on the finished set

They report. None stops the build.

1. Every member security and day present, or its absence explained.
2. In every bar: low ≤ open and close ≤ high; no zero or negative price.
3. No duplicate rows; every file sorted. A price jump with no corporate action, and values repeated unchanged for long, are listed.
4. Every known time at or after the time the thing happened.
5. `close_known_at` by year and exchange gives the table of 3.6 again.
6. The official close lies inside the minute where it shows up.
7. **The leak test of 3.7** run on the new set: reading through the known times, no close can be used before it was published.
8. Each daily high and low reached by a minute bar, or marked.
9. Minute volume against daily volume.
10. Agreement between sources, per value and year, as a table.
11. Every value marked with how many sources back it; the count with one source only.
12. Every corporate action explains the price change on its day. Every dividend has a step in IBKR's two series, and every step a dividend (8.6).
13. Total return, built forward as (price + dividend) / previous price - 1, against Tiingo's adjusted series (within 1 hundredth of a percent on 99.98% of days last time).
14. A sample against IBKR's minute bars for sampled days.
15. The differences from the old refined set, explained.
16. The known cases as examples that must come out right: DIS 2021-03-10, SPY 2021-01-04, NVDA 2024-06-10, MRK 2021-06-11, the four lost dates, 2023-01-24, AMTM 2024-09-30, META and FB in 2021, the three hand-entered spin-offs, a half day.
17. Every doubt used in the files has a line in the legend.
18. A count of each doubt per table and year: the list of what the gold set has to improve.

---

## 11. Open points, for your word

Settled on 2026-11-11:

| # | Point | Your answer |
|---|---|---|
| 1 | The folder | `archive/data/refined/sp500/` |
| 2 | The pipeline layout | steps as the big folders; inside each, one folder per kind of data and a general part (part 6) |
| 3 | Extra columns on minute bars | none: no average price, no session mark |
| 4 | How doubts and sources are stored | plain readable columns, explained in the legend |
| 5 | A close whose minute cannot be found | known time left empty; not served before 20:00 that day; the run says so |
| 7 | A date without a clock time | known at the end of that date in the market's own time zone |
| 9 | The 16 unverified spin-offs and the 4 repeated links | done: 12 one-day stays added, 3 links removed (step 1b) |
| 10a | A decision at a minute bar's end | it fills at the next bar's open; a minute ends at its 59th second |
| 10b | The auctions' cut-off times | not simulated for now; the normal mechanism |
| | Dividends | none dropped; counted by source; checked against IBKR's two series |
| | Tests and checks | run by the code when appropriate; one switch turns them off |
| | Changes in raw | the code names its columns and periods and survives them (part 6) |
| | Feed delay | a setting of the broker, not part of the dataset |
| | Marks | one column, `doubts`; nothing else |
| | Agreement between sources | a small margin is accepted; an exact match is tried first |
| | A close with no exact minute | the latest minute bar that is near enough; else empty, not served before 20:00 |
| | A large gap in a daily high or low | marked now, and a second opinion fetched (step 1b) |
| 6 | A record with no announcement date | its known time stays empty; it is usable from the day it takes effect, never before |
| 11 | Single trades for the days that stay split | not downloaded now; left for the gold set |
| 8 | The sizes of the margin | one cent or 0.01% of the price; 0.1% between the two minute sources (you left the choice to me) |
| | An order against a daily high or low the minute bars never reach | it does not fill |

Still open:

12. **Smaller proposals nobody has objected to** stay marked "Proposed" where they stand: the known time of a corporate action with a declaration date, the columns of `corporate_actions`, the common place for things several steps share.
13. **One choice of the identify step is left** (part 7, step 6): how Massive's dividend list is read, decided with the corporate-action tables. The other two were settled on 2026-11-14: a when-issued line is not part of a security's life, and a name holds the first traded day on or after the window's first day.
14. **The long silence** that separates two stretches of a ticker: 63 sessions is proposed (part 7, step 6, point 2). It is set in the recipe when that is written.

---

## 12. Left for the gold dataset and later

- **The gold dataset (E25).** What more data would settle:
  - single trades or the exchanges' auction records: what the lone highs and lows are, the exact second of each auction, which trades were reported late;
  - a second unadjusted daily source for every ticker (Tiingo stopped at 335);
  - announcement dates for index changes and corporate actions.
- **A form of the data for models** that shows which time belongs to which value (E24).
- **Trading off the exchanges (OTC) after a member leaves its exchange** (your plan: to be added later). Each share's life would then run on through its OTC trading: identify reads the OTC days too, FRC to FRCB and SIVB to SIVBQ become links, and reconcile compares the sources that hold those days (the second minute source; TradingView, IBKR, Tiingo and Massive for daily bars). Until then each such share gets an exit record with the first price it fetched off the exchanges (part 7, step 6, point 2).
- **The collectors**: the extract step that downloads the raw data.
- **A source that states who held a ticker on a given day** (your word, 2026-11-14: add this to the plan; PLAN E26). Today identify reads it from rename records and from silence in the bars, and silence is only a sign (part 7, step 6).
  - Massive's ticker list can be asked by date and then names who held a symbol that day. The check of 2026-11-14 found this offered on every plan; that the free plan includes it is not confirmed.
  - The SEC's Form 25 dates every removal of a share from an exchange, and its form 8-K12B every new issuer that takes over a listing.
  - Both need a download, so this is collector work.
  - No free source lists every US symbol change, new listing and delisting in one place. Nasdaq's daily list costs 3,500 dollars a month and covers Nasdaq only.
  - Until then every first or last day that rests on the bars alone carries a doubt.
- **More history.** Raw holds minute bars back to 1992 and 2016. Five years give a Sharpe ratio known only to about ±0.44.
- **Other kinds of data**: news first.
- **Whether to build the Python prototype** is decided once this set exists (O20).

---

## 13. Where each thing is recorded

- **`archive/PLAN.md`**: decisions D87 to D99; §6.1 and §6.4 (the known time), §7.2 (the time rule), §7.6 (the broker's data delay), §7.15 (the layout). Its §7.3 keeps the bar findings and the design in brief, and points here for the rest.
- **`CLAUDE.md`**: names the refined set, its folder and this file.
- **This file**: the complete plan for the dataset.
