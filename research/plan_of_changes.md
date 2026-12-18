# Plan of changes

What to change, delete and create in DOKIMOS before stage 4 and during it, in the order to build it, and why. Everything in it is decided. Parts of it are tried in `research/experiments/`, and are named where they are.

## How this file is used

- **One step at a time.** A step is built only at your word. It is built, tested and reported, and the next one waits.
- **The plan states the design; this file, how to get there.** `archive/PLAN.md` states the whole design as decided, built or not, and says which part is not built yet. This file lays out each step: what it changes, how it is checked, and the measures behind it. When a step is built, the plan stops calling that part not built, and `CLAUDE.md` says where the work stands.
- **Every number is measured** on this PC, on the real set, unless a line names another source. The script that gives it is named beside it. For the engine of step 0.1 the tests are laid out, rule by rule, in `research/tests_behind_the_plan_of_changes.md`.
- This file is deleted when its last step is built.

## The words

| Word | What it means here |
|---|---|
| bar | the summary of one slot of trading in one security: its first price (the open), its highest, its lowest and its last (the close). A slot in which nobody traded has no bar |
| slot | the span of time one bar covers, whether or not a bar is there: one minute, or one day's session. It holds the trades from its start up to, and not including, its end |
| first price, last price | a bar's first price is the price of the first trade made inside it; its last price is the price of the last. The bar is stamped with the moment it starts, and that is not the moment of its first trade |
| official close | the price of the day's closing auction, where all who want to trade at the close meet as the session ends |
| known at | the moment from which a value may be used. A dataset states it for each value |
| instant | a moment at which something can change in a run: a price becomes known, the strategy decides, an order reaches the broker, a split or a dividend takes effect |
| fill | one trade of an order: units, a price, and the moment from which the account has them |
| lot | one purchase, the units it bought, and its closing orders |
| closing orders | a position's stop-loss and take-profit, together. An **exit** is something else: a security that ends, bought out or turned into another |
| board lot | the fixed number of shares some markets trade in, as Hong Kong sets for each share |
| split | a company turns each share into several, and the price falls in proportion: two for one makes 10 shares at 100 into 20 at 50. A reverse split does the opposite: one for five makes 10 shares at 100 into 2 at 500. What is held is worth the same before and after |
| the engine | the part that runs time: its loop moves the run's clock, the broker fills orders, the account keeps the money and the units. At each of the strategy's moments it asks the strategy runner for orders |
| the strategy runner | the part of the product that plays a strategy's file: it asks the Context for the rows the strategy declared, hands them to its feature builders, rule and way to order, and gives the engine back orders |
| the Context | the part of the product that hands out data as it was known at a moment, by the run's clock |
| broker profile | a small settings file that describes one broker: its fees, its slippage and so on |
| model | one of the interchangeable answers to one question about a broker: one way to charge fees, one way to count slippage. In the code today: a "way" |
| weight | the part of the account's worth a strategy wants in one security: 0.6 for 60%. In the code today: a "share" |
| feature | a number a rule or a learner reads: the price over its 200-day average, the return over the last 20 days, a rank among the members |
| feature builder | code that turns the rows it is handed into a feature |
| outcome | what a learner is taught to forecast: a feature taken at a later moment. The return over the 5 days after day d is the 5-day return as it stands on day d + 5, set beside day d |
| learner | the part of a strategy that learns: a model trained on data, or any rule that changes itself |
| written part | a feature builder, a rule that decides, or a way to order, written for a strategy, most often by an AI |
| two worlds | two sets of data that are the same in everything known by a moment, and differ in what is not known by then. A part that uses nothing early does the same on both up to that moment |
| pinned results | the fingerprints of two fixed runs on the real set, `86c880cd8f05b469` and `250c51b9b9217b6e`. They move only if a result moves |

## The rules every step follows

1. **Any dataset, any strategy.** Nothing is designed around the S&P 500 set. A dataset may hold no time at all.
2. **Results are compared, never the code that made them.** No code is fingerprinted or recorded. A set is known by its rows, and a run by the fingerprints of the datasets it read. Code is changed because it needed changing; a result made before is the old code's, and whoever wants to keep one stores it.
3. **Whatever brokers do differently is a model.** It can be swapped, and every number in it is a setting.
4. **Only the Context knows what was known when.** Written code is handed rows. It never holds the Context, a file or the clock.
5. **A run acts on what is known, and on nothing else.** Nothing is shown or used before its dataset says it is known. What is not known yet is waited for. Nothing that becomes known later changes what was done.
6. **Cautious where the data cannot tell.** Where the data allows two readings, the one that cannot overstate a result is taken.
7. **Nothing but the strategy knows how the strategy decides.** The engine, the broker and the Context do the same whether a fixed rule, a learner or a coin toss sent the order.
8. **The strategy decides what to order and how, and when it decides.** The engine only carries it out.
9. **Every strategy is asked at each of its moments.** Nothing is worked out ahead.
10. **A name means one thing,** and says its unit where it has one.
11. **One step at a time,** each checked before the next.

## How every step is built and checked

- **Built in `development/`.** `research/` is for trying what is not yet settled. What is settled is written in the product, and nowhere else first.
- **A test for each new rule or fix,** which fails on the code before it.
- **A case worked out and reasoned by hand for each rule:** a small run whose result is written down, with why, before it is run.
- **Two worlds for every part that must use nothing early.** It needs no second engine to compare with.
- **Counts on every run,** which need no second run: the account balances with the fills and events the run lists; nothing goes below what its account allows; every order ends once; no fill at a price its decision was shown; no fill written before its table says its price was known.
- **A reference worked out apart,** for the engine and for every written part: a plain loop, or a second engine. A reference can be wrong in the same way as what it checks. Where the two differ, the prices are looked at to say which is right; a count of differences decides nothing.
- **Deliberate breaks:** the new code is broken on purpose, one break at a time, and a test must catch each. A break of the core counts only once the core file's time shows it was rebuilt.
- **The core is never rebuilt while tests run.** Windows locks the file.
- **Costs are measured against the core before,** the two run in turn, plugged in.
- **The two pinned results must not move,** unless the step says so and says why.
- **All tests pass at the end of each step:** 389 in Python and 138 in Rust today.
- **In the code:** no nested functions, lambdas or closures; names say what a thing is; Polars; a library is added only when code uses it, with its exact version.
- **Never:** a commit or a push; a change to a raw file or a download without your word; a read of the keys file.

## The steps at a glance

| # | Step | Can a pinned result move |
|---|---|---|
| | The plan, rewritten first | no code changes |
| 0 | The base: the engine on one clock, the names | both, for the moment written on fills and valuings, and for the price of an order that comes inside a bar |
| 1 | A set is known by its rows | no |
| 2 | Settings of any kind | no |
| 3 | The account: its currency, borrowing, short selling | no, with the default settings |
| 4 | A source of made-up data, bars for now | no |
| 5 | The Context as the gate | no |
| 6 | Feature builders | no |
| 7 | The strategy file, its runner, the first parts | no |
| 8 | Learning | no |
| 9 | Checks against published results | no |

Steps 0 to 5 change what is built. Steps 6 to 9 are stage 4 itself.

---

## The plan, rewritten first

**Why.** `archive/PLAN.md` is 4,346 lines and lists 116 decisions. The same rule is often stated in several places in different words, and some rows record how the work went rather than what is wanted. The decisions of this file contradict parts of it. Two rows of the time rule contradicted three others, which is how the engine came to tell time another way than the data. Nothing is built on it until it says, once and in one place, what is wanted.

**What is done, in one pass.**
- Each rule is stated once, in the chapter it belongs to. The list of decisions gives each decision one row and points to that chapter.
- The decisions of this file are written in, as rows D117 to D133, and every passage they touch is rewritten (the table at the end of this file). Where a part is decided and not built yet, the plan says so where it states it; the build plan is the one place that says what is built.
- Nothing about how the work went: no dates of who said what, no options weighed and set aside, no notes of what was built when. A reason that came inside such a note stays, as the reason.
- A row that only repeats another, or only records the work, goes. What it still decides moves to its chapter: the pipeline's folders made before their files (D89), TradingView's daily bars kept as a source (D93), no other file holds the plan (D101), which stage builds what (D114), strategies do not run SQL (D55).
- Where the plan disagrees with itself, a number or a status, the files and the code decide.
- Every chapter is read against the plan as it stands before the pass. Anything that would change a decision, and is not in this file, is asked, not written.

**Its order.** Four parts, each topic in one place.

| Part | Chapters |
|---|---|
| What DOKIMOS is | summary; goal and success criteria; how it works, end to end; principles; scope |
| The design | information; time: the time rule, when each price is known, what happens at one instant; data and the Context; features, outcomes and learning; strategies; the broker: orders and fills, bars that cannot tell, costs, models and profiles; the engine and the account; backtests, sweeps and stores; comparisons, metrics and the viewer; checks and self-tests; strategies that run strategies; interface; extension points; technology; package layout |
| The datasets | the refined S&P 500 set; the macro set |
| Building it | the build plan; later work; decisions taken; decisions open; risks, limitations and lessons; reading list; glossary |

The engine's slices of stage 3 (§22, §24, §25) and §26 to §28 go into the chapters of the broker and the engine. What was measured to show a rule stays beside that rule, as its evidence.

**Done when** you have read it, no rule is stated in two places, every passage of the table at the end is rewritten, and `CLAUDE.md` says that step 0 is next.

---

## Step 0. The base

Two parts, built in this order: the engine, then the names.

### 0.1 The engine on one clock

**Why.** Three things in the product today, each a fact of the code.
- The engine reads the whole history before a run starts, and works out where an order fills as the order is placed, from bars to come. Every rule that touches an order afterwards can use that future, and five faults came of it (`tests_behind_the_plan_of_changes.md`, "What today's engine gets wrong").
- The product tells time in two ways. What a strategy reads counts from the moment each value is known (PLAN D12, D90). What happens to its account counts from the bars' own start and end (D107, D115).
- A bar's first price is the price of its first trade, and that trade can come long after the bar starts. ERIE on 2021-03-01 trades at 9:58 and then not until the minute from 10:07, at 243.54: that is the first price of its hourly bar from 10:00. Counted from the bar's start, an order is filled at 10:00:00 at a price that nobody had traded at yet.

**The principle.** The engine acts, at each instant, on what has become known by then, and on nothing else. What is not known yet is waited for. Nothing that becomes known later changes what was done. Every rule below is this principle applied to one thing.

**Six parts.** Each holds one thing, and cannot do what is another's. Together they are the engine.

| Part | What it holds | What it cannot do |
|---|---|---|
| the clock | the run's clock, and the bars, which no other part holds. It hands out only what is known by the clock | be asked for a time: no request to it names one |
| the waiting orders | the broker's list. An order ends once: a second ending is refused | know a price, or the clock |
| the price an order gets | the rule for one price of one bar (`broker/fills.rs`) | hold anything |
| the account | cash and units, and the most a trade may take (step 3) | |
| the broker | checks the waiting orders against the prices it is handed | ask for a price, or move the clock |
| the loop | the only caller of the one function that moves the clock. At each of the strategy's moments it asks the strategy runner for orders | |

The Context answers by the same clock (step 5), and the strategy runner holds it (step 7). The engine reads its bars through its own part, never through the Context.

**When the broker checks.** Only when a price of the table the run fills on becomes known. A bar gives two such prices, its first and its last. Nothing else is ever checked: on hourly bars nothing happens at 10:07, whatever was traded then. A check is the moment the run learns what was traded, not the moment of the trade: an order that waited at 10:00:00 was filled by the first trade of the hour, whenever that came, at that trade's price, and the run writes the fill when that price is known.

**Which price an order gets: the first price made after it.**

| The broker has the order | At the market | With a limit | With a stop |
|---|---|---|---|
| at a bar's start or before: it came before every trade of the bar | the bar's first price | the first price, where the bar opens at its level or beyond it; otherwise its own price, where the bar's lowest or highest price reached its level. A limit's level is its price moved by the penetration, so a bare touch does not fill (PLAN D74) | the first price, where the bar opens at its level or beyond; otherwise its own price, where the bar's highest or lowest price reached it |
| after the bar's start, inside it | nothing of this bar; the next bar's first price | nothing of this bar; from the next bar on, as an order the broker had by its start | the same |
| inside the session's last bar | the day's official close | the official close, where it is at its level or beyond; then from the next session on | the same |

- The bar from 10:00 opens at 100, goes down to 97 and up to 103, and ends at 102; the bar from 11:00 opens at 101. A purchase at the market sent at 9:59 buys at 100; sent at 10:01, at 101. A purchase with a limit at 98 sent at 9:59 buys at 98; sent at 10:01, nothing in the hour from ten: the 97 may have come before it.
- An order that comes inside a bar gets nothing of it, because none of its prices can be shown to come after the order. Not its first, highest or lowest price: each may have been made before. Not its last price either: where the security did not trade again after the order, that is the last price there was, a price the market had already left. While nobody trades a security its price follows the market, and a strategy that sees the market can know it.
- The official close is made as the session ends, so after every order of the session. A dataset states it and when it became known. On a day it states none, as on a day with no closing auction, the order gets the next session's first price.
- Being late is the cost: an order that comes just after a bar starts waits for the next bar. Where that is too coarse, the run fills on the finest bars its dataset has.

**When each price counts.** A fill takes effect at the moment its price is known, as its table states it:

| Table | Its first price is known | Its last price is known |
|---|---|---|
| one-minute bars | as the minute ends | as the minute ends |
| the set's daily bars | as the first minute that traded ends (`open_known_at`): a minute after the session starts on 98.36% of days | when the official close is published (`close_known_at`): a minute after the session ends on most days, up to thirty minutes after |
| a table with nothing finer, and no such columns | as the bar ends | as the bar ends |

On a table of the last kind both prices of a bar count at its end, first prices before last prices; the order still gets the first price. A strategy that decides once a bar loses nothing: SPY above its 200-day average gives the same 56 fills and the same 15,267.87 with daily bars stated that way, and equal parts of 30 securities end 0.003% apart (`on_daily_bars_with_nothing_finer.py`). What such a strategy cannot do is act inside a bar on what happened in that bar: asked at noon, it does not yet know of the purchase made that morning.

**How a run goes, instant by instant.** The clock jumps from one instant to the next, since nothing can change between two. Jumping gives the very same fills and decisions as a clock that ticks every 10 seconds, in 300 of 300 cases, twice, with 19,966 instants against 106,722 (`engine_instant_by_instant/the_clock.py`). At each instant, in this order:
1. The clock is moved to it.
2. What reaches the broker now: an order joins its list, with the first bar that can fill it worked out then, once; a cancel acts as rule 14 says.
3. The broker checks its waiting orders against the prices that became known now, in the order they were made: a bar's first price, then its last, then the first price of the bar after it. All that can trade at one of them trades before the next is looked at.
4. At one price: sales first, then purchases in the order they were placed, and all of it again until a round trades nothing. A sale that closes units of a lot whose purchase trades at that same price waits for it. So a sale can pay for a purchase, and that purchase can give a later sale its units, at the same price.
5. Holdings are valued at the official prices known now.
6. Interest is paid, as each session's day starts.
7. What is set for this instant is done: a split, a dividend.
8. If this is one of the strategy's moments, it is asked, once. It is shown its account as it stands, with this instant's fills.
9. A price made at this very instant, such as a first price a table states as known as its bar starts, is checked last, so that an order sent now can have it.

An order that could not trade, or not in full, stays on the list and is checked again at every later price of its security, until it has traded, is cancelled or expires.

**The rules.** Each is stated here and nowhere else. The last column names the section of the tests' file that shows it.

| | The rule | Why | Shown in |
|---|---|---|---|
| 1 | **One clock for each run.** Only the engine's loop moves it, in one place, and only forward. No request for data names a time | A time named by the asker can be the wrong one. With one wrong time planted, the strategy was shown a price not yet known in 300 of 300 cases, and no check of the account saw it | One clock |
| 2 | **A table that orders fill on states its slots, and by when each is known at the latest.** A bar takes effect only once every slot before it holds a known bar or is past that moment, and so known to be empty. A bar published while an earlier slot is still open waits until that slot holds a known bar or its moment has passed: the engine never looks for a bar that has not come, and nothing is refused for it (PLAN D3). A part of a bar published after the moment its table promised is listed, and what was done stays. A bar whose first price misses that moment takes effect by its last price alone as the moment passes. A table that states no slots, or no moment by which each is known, cannot be filled on | Trades are made in time order, so an order must meet a slot's trades before the next slot's. An empty slot cannot be told from a bar published late until the promised moment has passed. The set has no bar out of order: 0 of 761,744 daily bars, 0 of 292,356,282 one-minute bars | Bars known in order |
| 3 | **An order gets the first price made after it,** as the table above states | While nobody trades a security its price follows the market: the next trade lay from the last by 0.65 times SPY's move from the last trade to the order, over 373,757 silences of thinly traded securities. The bar's last price can be such a price, and gave a strategy within PLAN D19 that follows SPY 0.01% an order more than real life on five-minute bars; the first price made after the order never flattered. A first price handed out later than its bar's start is a price the market had left for 13% to 97% of such orders on hourly bars | Which price an order gets |
| 4 | **An order never gets a price that was already known when it reached the broker, or that its decision was shown.** Counted on every fill of every run | Filled at the last price just shown, one strategy's result fell by 28% and its opposite's rose by 25% | Never a price already shown |
| 5 | **The broker is told the first bars an order can fill in, not the moment it arrived** | It has no need to know how late inside a bar an order came, so it is not told | Which price an order gets |
| 6 | **A fill takes effect at the moment its price is known,** as its table states it. It is shown to the strategy then, and a sale's cash is there from then. There is no setting for it | Counted from the bar's start, the account holds a trade before it was made: by seconds as a rule, and by a minute or more on 1.64% of days and in 6.98% of hours. A strategy asked meanwhile learns that a trade comes, and its price. It changes no trade of a strategy that decides once a bar | From which moment a fill counts |
| 7 | **An order the cash does not pay for is refused whole,** once nothing more trades at its price: sales first, then the purchases the cash pays in full, round after round. Buying what the cash pays and dropping the rest stays as the other setting. Letting the rest wait was built, measured and taken out: it needs a lot that takes its order's units in several fills, and a rule for what still waits once that lot is closed. Fractions are a setting of the broker, off unless stated (PLAN D27); where they are off, an order for a fraction is refused as it is stated | It is what a broker does with an order the account cannot pay for. Over five years the choice moves a fully invested account by 0.03% | What cannot be paid |
| 8 | **The cash of a sale can pay for a purchase at once.** One round of checks in place of "until nothing trades", and a delay before a sale's money can be spent, are settings added when wanted | Inside a minute the price moves little. Measured, a delay moves a fully invested account by 0.6% in five years | Inside one price |
| 9 | **A fee is charged as an order fills, with each fill.** Placing and cancelling cost nothing. A fee counted once for an order that fills in parts is another fee model, added when wanted | It is how the fee model works now: it is asked at each fill and keeps nothing | |
| 10 | **Each order is its own lot.** The units an order traded and their closing orders are one lot, known by the order's id, which the engine gives (PLAN D135). An order that names no lot opens one: a purchase a lot held, a sale a lot sold short (step 3). A close names its lot and a number of units. A closing order sells its own lot and no other. The engine never picks a lot | With one holding for each security, 99 of 1,520 closing orders sold units another order had bought | Lots, and the closing orders of a position |
| 11 | **A stop-loss and a take-profit are settled by the rule the product has,** one bar at a time, from where in the bar the position was taken (`broker/orders.rs`). Once one of the two is reached, both are over | Treated as two more waiting orders, 30 of 2,282 purchases got other fills. Looked at one by one, the product's rule is the right one | Lots, and the closing orders of a position |
| 12 | **A weight is no order.** The strategy's own part turns what it wants to hold into orders: a sum or a number of units, at the market or with a limit (PLAN D28). The engine is handed orders and nothing else | How to order is the strategy's choice | A weight turned into orders |
| 13 | **A strategy decides at any moment it chooses, and is asked once at an instant.** A delay is a length of time, never a number of bars. An order's expiry may still count the bars it could fill in (PLAN §13) | Made to wait for the data's next instant, the trades changed in 264 of 300 cases | Which price an order gets |
| 14 | **A cancel acts from the moment it reaches the broker, but never before the order it cancels has met its first price.** A bar that started before keeps what it does. Where the order is filled, the cancel is void: the order went through, and its closing orders stay | In real life a market order is filled as it reaches the market, and a cancel sent after it finds nothing. Here an order that comes inside a bar waits for the next bar's first price. Could a cancel stop it in that wait, a strategy would cancel its purchases after watching the market fall, where in real life they had already traded: on thinly traded securities that gave 0.0168% a purchase that real life does not give. A position must not lose its stop-loss to a cancel meant for an order | Which price an order gets; Cases worked out by hand |
| 15 | **A split and a dividend take effect as their day starts.** What a broker does with waiting orders at a split is a model of the broker. The one that is built: every waiting order of the security is cancelled, and so are the closing orders of shares held; the strategy is told, and states them again. A bar that becomes known after the split finds no order, and nothing is worked out again | It is what Interactive Brokers and Webull do with orders that stay in force, and what the product does now. Other brokers restate a waiting purchase and a waiting stop to sell in the new shares (FINRA Rule 5330; Schwab, Fidelity): that is a second model, added when a profile of such a broker is wanted | Splits |
| 16 | **Each order ends in one outcome, written once.** Every table a run gives states its order | The product lists 170 orders that bought or sold as having traded nothing, in 300 cases | Lots, and the closing orders of a position |

**What is not done, anywhere in the engine.**
- No part is handed a time to ask for data with.
- No fill is found ahead, as an order is placed.
- No fill counts from its bar's start.
- No rule is worded with the future in it, such as "an order that would have filled".
- Nothing known late is worked back into what was done: no fill is adjusted afterwards.
- No weight is sized by the engine, and no closing order is one more waiting order.
- No part of a fraction is bought, and no smallest sum that can trade is needed.

**What it changes in the product.**

| The product now | It becomes |
|---|---|
| an order's fill is found as the order is placed, from bars to come | found as each price becomes known |
| a fill counts from its bar's start or end | from the moment its price is known |
| an order that comes inside a bar gets that bar's last price | the first price made after it |
| a purchase short of cash spends what there is, and the rest is dropped | it is refused whole, once nothing more trades at its price; spending what there is stays a setting |
| a weight is sized by the engine | by the strategy's own part |
| a position's closing orders are found ahead, for all bars to come | settled bar by bar, by the same rule |
| one holding for each security | lots |
| a cancel that comes too late cancels the closing orders of the purchase; a cancel can stop an order still waiting for its first price | the late cancel is void; no cancel acts before the order's first price |
| an order that traded can be listed as having traded nothing; two tables in no stated order | one outcome for each order; every table in a stated order |

**How it is built.** Each part that could be built in more than one way was built both ways in `research/experiments/stages_3_and_4_several_ways/`, and each way gave the very same trades. What is taken:

| Part | Taken | Why, and what the other way gives |
|---|---|---|
| who runs the loop | whoever holds the run asks it for the next question and hands it the answer | the engine then calls nothing: the strategy runner, or a strategy that runs an engine of its own, holds it like any object. The same cost |
| how the next price is found | merged from each security as the run goes | 18.1 MB against 38.9 MB for every price sorted before the run, on 56,849 bars; and the only way for a table that does not fit in memory |
| how the orders are kept | one list | a list for each security saved no check, since every security has a price each minute, and it invites losing the order the orders were placed in |
| what holds the account | one test, own money at least what is required (step 3) | at 100% and no short selling it is today's three limits to the last digit |
| whole units | rounded down after a billionth is added | rounded down as they are, the product bought 9 units in 1 of 600 cases where the cash paid 10, by a rounding in the last digit |

What costs time is the checking itself: each waiting order is checked at each price of its security. Ten times the waiting orders took 10.7 s against 2.2 s. Keeping the orders that wait for a level in the order of their levels would save most of it; it is done once the engine is right and a measure asks for it.

**How it is checked.** Six kinds of test were put to thirteen faults planted on purpose. None sees everything.

| Kind of test | Faults seen, of 13 | What it cannot see |
|---|---|---|
| the same as the reference | 13 | whatever the reference has wrong too |
| cases worked out by hand, one for each rule | 11 | a rule nobody wrote a case for |
| counts on every run | 4 | a rule broken with the account still balancing |
| two worlds | 4 | anything but a value used before it is known |
| the same run, changed: every moment an hour on, the securities numbered anew, one more security nobody trades | 1 | anything but a dependence on numbering or on the hour |
| two sets of data alike in every bar that had started: the kind the product's tests are today | 0 | a value used early inside a bar that had started |

So each part gets its cases by hand, two worlds, the counts on every run, the reference, and three runs against the product as it is, on the real set: SPY above its 200-day average (56 fills), SPY above its 30-minute average (850 fills), and equal parts of 30 securities (7,151 fills). Two worlds takes the place of today's kind of test.

**No second engine is kept as a reference.** The Python engines of `research/experiments/stages_3_and_4_several_ways/` and `engine_instant_by_instant/` stand as they were when the rules were weighed: they hold neither sessions, closing auctions nor expiries, and bringing them to the rules of slice 2 was judged not worth its work (the owner, 2026-12-11). The product is held by its own tests.

**Slices.** The engine is written in the product, in `development/dokimos/`, part by part. Each part is shown to you as it is built: its code, what it does, its tests.
- **Slice 1:** the engine on one clock, with each table stated as the product takes it now (a first price known as its bar starts, the others as it ends), what cannot be paid dropped, and an order that comes inside a bar given that bar's last price. Every run gives the orders, units, prices and fees it gives now, or the difference is traced to one rule of this step and listed.
- **Slice 2:** each table with the moments its dataset states, the first price made after the order, the cancel of rule 14, and the settings of this step. Both pinned results are pinned again, after each difference in their orders, units, prices and fees is traced to a rule of this step.

**What it touches:** `engine/run.rs`, written afresh; the loops over bars to come in `broker/fills.rs` and `broker/orders.rs`; a new part, the clock (`engine/clock.rs`); `broker/account.rs`; what `engine/run.py` hands the core; the tests of the broker and the engine.

**Done when** each slice passes its checks, each new test fails on the product as it is now, and the cost of a run is measured against the core before.

### 0.2 The names

**What and why.** Four names say something else than they mean. Each is changed in one pass over the code, the tests and the explanation document; the plan already uses the new names.

| Now | It means | Becomes |
|---|---|---|
| `share`, in `{"SPY": 0.6}` | the part of the account's worth wanted in a security | **weight** |
| `way`, `broker/ways/` | one of the interchangeable answers to a question about a broker | **model**, `broker/models/` |
| `share_of_the_trade` and three more settings | a rate or a cost written as a part: 0.001 for a tenth of a percent | **a percentage, named so** |
| `exits`, `ExitOrder`, `OrderExits` and the names built on them in `broker/` and `engine/` | a position's stop-loss and take-profit | **closing orders**. `exits_with_no_payout` stays: it is about a security that ends |

- "Share" then means only a unit of stock (`cash_per_share` stays).
- "Model" then means only a broker's model in the code. The part of a strategy that learns is a `learner`.

**Percentages.** A setting that is a rate or a cost is written as a percentage, and its name says so. A weight and a probability stay between 0 and 1.

| Model | Setting now | Holds now | Becomes |
|---|---|---|---|
| fees, by parts | `share_of_the_trade` | 0.001 for a tenth of a percent | `percentage_of_value_traded: 0.1` |
| spread, fixed | `half_spread` | 0.0001 for a hundredth of a percent of the price | `half_spread_percentage_of_price: 0.01` |
| slippage, by order kind | `market`, `stop` | 0.0002 for two hundredths of a percent of the price | `market_percentage_of_price: 0.02`, `stop_percentage_of_price` |
| cash interest, at the rate | `less` | what the broker keeps, as a part a year | `kept_percentage_a_year` |
| the pipeline's four choices `least_share_of_…` | 0.01, 0.1, 0.8, 0.5 | parts of a volume or of the securities | `least_percentage_of_…`: 1, 10, 80, 50 |

Why a percentage:
- The code already names units: `latency: {seconds: 1}`.
- The numbers arrive that way. A broker's fee page says 0.05%. The interest rates in the data are percentages: 5.33 for 5.33%. The engine divides that rate by 100 now, then takes away a setting written the other way.
- Fewer zeros to miscount: 0.05 against 0.0005.

What holds the risk of a slip:
- Each percentage gets a range of 0 to 100. Each of the 12 number settings of the broker's models may run from nought to infinity now.
- A profile can say its settings back in words, with their units: "fees: 0.10% of the value traded".
- A percentage divided by 100 is not always the very number written as a part: 0.07 / 100 gives 0.0007000000000000001, and so it was for 24,725 of 100,000 values tried. The values the tests and the two pinned runs use (0.01, 0.02, 0.05, 0.1) come out exact.

**What it touches:** the folder `broker/ways/` and every name built on "way", "share" or a position's "exit" in `broker/`, `engine/`, `lib.rs`, `archive/infrastructure/build.rs` and the tests (`test_ways.py` becomes `test_models.py`); the column `share` of decisions made as a table; `pipeline/datasets/sp500.py` and `market_set.py`; `CLAUDE.md`; `archive/docs/dokimos_explained.md`.

**Done when** all tests pass and the two pinned results have not moved. No logic changes in this part, so nothing else may change either.

**Built (2026-12-14). What building it showed:**
- The broker's "concept" became a question and a model's "parameter" a setting, with "way" to model: the three are one vocabulary, in the same lines and the same messages, so they went in one pass.
- The engine already called the part of the account a weight: the path that read a `share` went with step 0.1. Only comments still said "a share a year" or "a share of the price", for a number from 0 to 1. They say "a part" now.
- A model keeps its settings as they are written, as percentages, and divides by 100 as it answers, so what the broker reckons with is the very part it held before. The values in use, 0.01, 0.02, 0.05, 0.1, 0.2 and 1, each give that part exactly.
- The pipeline held more names with "share" for a part than its four choices: the parameters those choices are handed to, and columns of its checks (`share_of_the_daily_volume`, `share_equal`, `share_won`). The parameters are percentages too, divided by 100 where they are set against a volume or a count; the columns are named `part_…`.
- Two descriptions stored in the set's legend said "the share of the session's minute volume". The set was built again for them (2026-12-16, 31 minutes): of its 89 files, 87 came out byte for byte the same as the set built on 2026-12-06, though the pipeline's code had changed since; the legend differs in those two lines alone, and the record of the files in the legend's fingerprint and size and the time of the build. All tests pass on it, and the five runs give the very same 15 tables.
- A profile saying its settings back in words needs each setting to state its unit, which is step 2's.
- Set against the runs before the step, the five runs give the very same fills, valuings and endings: 15 tables, row for row.
- Sixteen breaks, each alone. Thirteen were caught as the tests stood: a percentage taken as a part in each of the four models and in each of the pipeline's four uses, an order that waited for a level slipping as one at the market, a percentage allowed above 100 or below nought, and the set's least daily volume stated as a part. Three were not: the set stating 0.01, 0.8 or 0.5 for 1, 80 or 50 changed no test of the built set, whose made-up days never came near those marks. Two tests now hold a day that does, worked out by hand: a closing minute with half a share of a day's 100; a minute before the open where all three securities trade and one in the minute after; and one where two of the three trade. All sixteen are caught.

---

## Step 1. A set is known by its rows

**What and why.** Results are compared, never the code that made them (rule 2). A built set records beside its data a fingerprint of each data file, taken from the file's bytes. A data file holds more than its rows: how they are packed, and the name and version of the library that wrote it. So the same rows can get another fingerprint.

**What is done.**
1. A file of a set is fingerprinted by its rows: the names and kinds of the columns, in order; the number of rows; then each column's values in order: which are empty, each number as the bytes of the number itself, each text as its length and its letters. Nothing of the file. The order of the rows counts, since a set's files are written in a stated order.
2. The raw files keep the fingerprint of their bytes. They are kept as downloaded and never written again.

**Shown** (`fingerprint_of_rows/by_the_rows_alone.py`):
- the same rows written four ways (as the set holds them, again by Polars, packed another way, by another library) give four fingerprints of the file and one fingerprint of the rows, for two tables;
- each change to the rows gives another fingerprint: a number's last digit, an empty value, a letter, two rows swapped, a row left out, a column renamed;
- a month of minute bars, 4,623,892 rows of 10 columns, takes 1.0 s against 0.07 s for the file's bytes. All 88 files of the set take about a minute, against 2.6 s now (PLAN §9).

**What it touches:**
- `pipeline/load/build_record.py`: a file of a set is fingerprinted by its rows.
- `pipeline/shared/file_tables.py`: the `sha256` column of `file_identifiers` becomes `fingerprint_of_rows`.
- `pipeline/load/written_set.py`; the tests `test_load.py` and `test_sp500.py`.
- On disk: each set's `file_identifiers` is written again by the next build.

**How it is checked:** the experiment's cases become tests. A rebuild of both sets with the new code must write the same rows as now, so every fingerprint of rows taken before the build equals the one taken after.

**Done when** both sets carry fingerprints of their rows, that rebuild leaves every one of them as it was, and all tests pass.

**Built (2026-12-16). What building it showed:**
- The experiment wrote a column's kind as the library spells it, `Datetime(time_unit='ns', time_zone='UTC')`. A library that comes to spell a kind otherwise, as Polars once turned `Utf8` into `String`, would then change every fingerprint of the same rows. The product writes each kind under a word of its own, `moment, ns, UTC`, and refuses a kind it has no word for.
- The experiment joined the texts of a list with a mark between them, and refused a text that held the mark. The product takes in a list as its count of elements and then the elements as a column of their own, so it needs no mark, refuses nothing, and takes a list of numbers by the same rule.
- The columns' names and kinds go in as texts do, by the one rule for texts.
- Cases worked out byte by byte: a text, a number and a list with an empty value of each; a day, a moment, a length of time, a whole number and true or false; a number of each size; a list with an empty element, an empty list and a list of none; a text with a letter of two bytes.
- Twenty-six breaks, each alone. Twenty-three were caught as the tests stood. Three were not: a text's length counted in letters; a list of none giving an element; a list's empty elements dropped. No case had a letter of more than one byte, or an empty element or a list of none whose bytes were worked out. Two cases were added, and all twenty-six are caught.
- On the real sets: 41 s for the 88 files of the S&P 500 set, 293,250,600 rows (5.5 s to read them back, 35.4 s to take them in), against 4.5 s for their bytes; 0.2 s for the macro set.
- Both sets built again (the macro set in 2 seconds, the S&P 500 set in 27 minutes). The fingerprint of rows taken before the build is the one the set's record holds after it for every file but each legend, which differs in the one line that says what the record's column means; those files are byte for byte the same as well. The macro set had not been built since 2026-12-06, and its code had changed on 2026-12-08: its rows did not move. 369 tests pass, and the five runs give the very same 15 tables.

---

## Step 2. Settings of any kind

**What and why.** A broker profile chooses a model for each question and gives it settings: `{"fees": {"by_parts": {"per_order": 1.0}}}`. Every setting must be a number now. That is too little:
- "what is sold first" in step 3 is a word: `largest` or `in_proportion`;
- a fee capped at a most holds another fee model inside it. The plan says this works (§26.2, rule 5); the product cannot do it;
- a part of a strategy names an input, or holds other parts (step 7).

**What is done.** Each setting declares what it takes.

| A setting takes | Example |
|---|---|
| a number, with its range and its unit | `per_order: 1.0`; a percentage from 0 to 100 |
| a whole number | `count: 1` |
| a text | `input: trend` |
| one name among a few | `sold_first: largest` |
| another model | `of: {by_parts: {...}}` |
| a list of models | `of: [{...}, {...}]` |

**Shown** (`registry_of_parts/`): the change was made on a copy of the registry. Its structure did not change: a question is a trait, a model is one file, found by the same build script. The broker's own fee model compiled with no line changed. Six tests pass, among them a wrong name three levels deep, refused before anything is built.

**Two things to hold:**
- An order's type is built once for every order. That path must stay as fast for numbers as it is. It is measured against the core before.
- In a profile a list means "try each of these". A setting that takes a list of models says so in its declaration, so its list is read as one value.

**What it touches:** `broker/models/registry.rs`, `mod.rs`, `contracts.rs`; `lib.rs` (the types that cross from Python); `broker/profiles.py` (the reader); `engine/run.py` (an order's type); `test_models.py`.

**Done when** the experiment's six cases pass as tests of the product, all tests pass, the two pinned results have not moved, and the cost of making an order is measured.

**Built (2026-12-16). What building it showed:**
- The experiment kept one kind of value for what is stated and for what is checked. The product keeps two: what a profile states, and a model in full, a value for each setting in the order declared. A model is built only from the second, so a value that was never checked cannot reach one.
- A model in full names its values by the model's own names, which are fixed, so building an order's type copies no name. Read from Python, checked and built, a limit at a price takes 0.45 millionths of a second and a market order 0.21, against 0.57 and 0.25 on the core before; the daily and the minute benchmark, timed in turn on either core three times, take the same (1.11 to 1.21 s and 1.13 to 1.17 s; 0.23 to 0.24 s and 0.24 s).
- A number's unit is the words that follow it where it is said: "for each order", "% of the value traded", "s". A profile in words is then one line a question, "fees by_parts: 0 for each order, 0.005 for each unit, 1 at the least, 0.1% of the value traded", and a part written for a percentage reads "0.0002% of the price at the market".
- A text also names a model that is given no setting, so `of: by_value` and `of: {by_value: {}}` are one model.
- No model of the broker takes a text, a name among a few, a model or a list of models yet. Two questions made up in the tests hold them: `charge`, with a charge by value and one capped at a most, and `trigger`, with a threshold, one that fires while all of a list do, and one that holds a charge. The six cases run on them, and on the broker's own fees for the first.
- Nothing in the product sends a text or a model held back to Python yet, so two functions of the core, marked for the tests, say what the core read and give a model of every kind back.
- In the reader, a list means "try each of these" at any depth; where a setting takes a list of models the list is one value, and each model in it may still name several values: the trend above 1 or above 2, with the curve below, are two lists of two.
- The old reader refused a text given for a number by itself. The core does now, with the rest: "fees by_parts: per_order takes a number, not the text one". True or false is still refused by the reader, since the core would read it as 1.
- Forty-one breaks, each alone. Forty were caught as the tests stood. One was not: a model named by its name alone coming out as its question's default, since the test named the default. A case that names another model caught it.
- 129 tests pass in Rust and 373 in Python; the two pinned results have not moved; the five runs give the very same 15 tables.

---

## Step 3. The account: its currency, borrowing, short selling

Four slices, each built and checked by itself: 3.0 the currency, 3.1 borrowing, 3.2 short selling, 3.3 falling short.

### The design, for all four

**One balance sheet,** the same whatever the broker:
- cash, in a stated currency, which may go below nought: that is a loan;
- units of each security, which may go below nought: that is a short;
- sums owed to the account, or by it, from dividends and other events.

**Its own money** is one sum: cash, plus what it holds at the prices its holdings are valued at, plus what it is owed, less what it owes.

**The rules are models,** chosen in the profile like slippage, and each number in them is a setting. A model's own memory stays in the model: a count of day trades, the day a call was made.

**One test in place of three limits.** The account has three limits written into it now: a purchase spends at most the cash; a sale sells at most what is held; no fill leaves the cash below nought. All three are one test: **after a trade, the account's own money must be at least what is required.** With "required" set to the whole of what is held, and short selling off, that test gives exactly the three limits. So today's behaviour is the default settings, not a separate case.

The same test gives the right buying power. With 25% required, an account with 1,000 of its own money that holds 3,000 may hold 4,000, so it may buy 1,000 more. Buying power is the account's own money over what is required, less what it holds, never the cash balance (a lesson of PLAN §28).

**Shown** (`stages_3_and_4_several_ways/the_account_held_to_one_test.py`): written so that at 100% it gives the cash to the last digit, the one test gives the reference's trades in every case drawn. With a loan and a short allowed, SPY held at one, two and minus one times the account, stated again each session, gives the very same fills as a plain loop of twenty lines: 22, 1,315 and 1,315 fills, and 10,000 becomes 18,981.89, 31,032.19 and 4,545.36. No interest, borrow fee or forced sale is in those runs.

### Slice 3.0. Money has a currency

**What the data says:**
- No price states a currency. Nothing in the package states the currency of an account or of a fee.
- Massive's ticker lists state one for every ticker: `usd` for all 36,845.
- The pipeline already knows which row of those lists is a security's own. For 607 of the set's 609 securities there is one. For two there is none, because another company has taken their ticker since: IHS Markit (`INFO`, now a fund) and EchoStar (`SATS`, now a preferred share).
- The other sources state no currency for a security.

**What is done.**
- The pipeline writes a `currency` column in `securities`, the way it already writes each security's kind: from the list rows that are the security's own. Where those rows disagree the column stays empty and the row says so.
- Everything of a security is in that security's currency: its prices and its dividends. The dividends table already has a currency column. It stays, and is only checked against the security's.
- The two securities with no row of their own get one by hand: two rows, each with its evidence, in a new file of `raw/manual/`. The two rows are shown to you with their evidence before they are written.
- A run states the currency of its account, and the profile the currency of its fees. A security in another currency, or with none stated, is refused, naming it.
- A rate series named for interest must state that it is a percentage, as the macro set does ("Percent"). The engine takes it for one unasked now.

Changing one currency into another is a model for later. One line for the whole dataset would be less work and could not hold two currencies in one set; a currency beside every single amount would touch every table and every source.

**What it touches:** `pipeline/shared/market/security_tables.py`, `standardise/market/massive.py`, `identify/market/ticker_details.py`, the hand-entered file and its reader; the set's description (`configs/datasets/sp500.json`) and `data/declarations.py`, which name the column; `engine/run.py` and `broker/profiles.py`; their tests. One rebuild of the S&P 500 set, at your word, after step 1.

**Done when** every security of the set states a currency, a run in another currency is refused by a test, the rebuild changes only the `securities` file, the legend and the record of the build, and all tests pass. A rebuild takes about 23 minutes (PLAN §23).

**Built (2026-12-16). What building it showed:**
- Massive writes a currency in small letters, `usd`; the set stores the code, `USD`, as the dividends already did, and counts a currency that is not three capital letters as a problem.
- The rows entered by hand go through the same choice as the list rows: one more row of the security's own. A hand-entered currency against a list row's is no currency, with `currencies_differ`, never a silent choice.
- The evidence for IHS Markit and EchoStar: their annual reports (Forms 10-K of fiscal 2021 and 2024) list the shares on the New York Stock Exchange and on Nasdaq and state their worth in dollars. They do not say "US dollars" in so many words.
- A run checks every security it may come to hold, those an event would hand it included, and names each that is in another currency or states none.
- A rate's unit is read through the Context, from the table that states no time, as any read is.
- Twenty-two breaks, each alone, all caught as the tests stood.
- The rebuild (2026-12-16, 29 minutes): 85 of 89 files byte for byte the same; `securities` gains its column, the legend two lines, `raw_files_read` the hand-entered file, and `file_identifiers` the three new fingerprints. 378 Python tests pass; the five runs give the very same 15 tables.

### Slices 3.1 to 3.3. The questions, and what is built now

| Question | Models built now | Their settings | Left for later |
|---|---|---|---|
| **margin**: how much of its own money must the account have for what it holds? | `by_percentage` | the percentage required for a purchase, while held, for a short sale, while short; the least own money to borrow, and to sell short | a test by scenarios; settings for single securities; a stricter test once a day |
| **an order the account cannot carry**: the question `not_enough_cash`, built in step 0.1, with "cannot carry" measured by the one test | `refused`, `trimmed` | none | |
| **falling short**: the account has less than required | `sold_at_once`, `nothing` | what is sold first: `largest` or `in_proportion` | a call with days of grace; a band of tolerance |
| **loan interest**: what borrowed cash costs, counted by the day | `at_the_rate`, `nothing` | the percentage a year added to the run's rate | tiers by the size of the loan; posting once a month |
| **short selling**: may this be sold short? | `never` (the product now), `always` | none | a list; from data; shares called back |
| **borrow fee**: what a short costs each day | `nothing`, `fixed` | a percentage a year of the short's value | a rate for each security; from data |
| **below nought**: the account's own money is gone after a gap | `owed` | none | reset to nought |

- **Idle cash earns nothing by default.** A run that wants interest names a rate series.
- **US rules** are one profile: 50% for a purchase, 25% while held, 50% and 30% for a short, 2,000 dollars as the least.
- **Your broker** is another profile: `borrow_fee: nothing`, and 2,000 as the least own money to sell short.
- **Rules that changed on a date** (the US day-trading rule until 2026-06-03, settlement in two days until 2024-05-28) come later, as a model whose settings carry dates.

**When the margin is tested.** Against every price a bar of the broker's data shows: its first price, its worst price and its last. For what is held the worst price is the bar's lowest; for a short, its highest. Nothing finer than the data in use is pretended. As every other check, it is made when those prices become known.

Why not the last price alone (`margin/what_a_test_on_the_close_misses.py`). One security bought with half the money borrowed, the most the US rule allows, and held for up to a year: 36,481 such purchases, over every security of the set.
- 5,576 fall short at some day's lowest price.
- 529 of those, 9.5%, never fall short at a close while held. A real broker, watching all day, would have sold.
- 2,246 more are seen by the close only later: 3 sessions later at the middle, 216 at the most.
- So the close gets about half of the forced sales wrong: 2,775 of 5,576 come late, or never.

One holding or several:
- With one holding, the bar's lowest price is exactly the account's worst moment.
- With several, their lowest prices come at different times of the day. All at once is too strict, the close too mild. Such a bar **cannot tell**. It is settled on finer bars where the run names them, and otherwise by the profile's rule, cautious or optimistic, and listed, as the engine does for a stop-loss and a take-profit reached in one bar.

**A forced sale** fills as a stop does: at the price where the account falls short, or at the first price where the bar opens beyond it. It has no decision behind it, so the count of fills at a price already shown leaves it out.

**What the strategy sees.** One measure, used twice: what can this account carry right now? The broker uses it to cut or refuse an order. The strategy is shown its result before it decides: its own money, what is required, and the room left.

**Closing orders for a short.** A sale that opens a short is a lot like a purchase (step 0.1, rule 10): its stop-loss lies above its price and its take-profit below, and the same rule settles them with the sides turned.

**The slices:**
- **3.1 Borrowing:** `margin`, the order the account cannot carry, `loan_interest`, and what the strategy sees: its own money, what is required, the room left, what it has borrowed, and what its loans have cost so far.
- **3.2 Short selling:** `short_selling`, `borrow_fee`, events while short, closing a position, closing orders for a short.
- **3.3 Falling short:** `falling_short`, `below_nought`, forced sales, the bar that cannot tell.

**What it touches:** `broker/account.rs`; new folders of models under `broker/models/`; `engine/run.rs` and `run.py`; `broker/fills.rs` and `orders.rs` for the sides; `broker/account.py` (what the strategy is shown); the tests of the broker and the engine.

**How it is checked:**
- cases worked out by hand, to the cent;
- cases drawn by chance, with loans and shorts: the account balances, and is never beyond what its model lets it carry;
- two worlds;
- a plain loop written apart, as above;
- published numbers: S&P's own 2x Leverage Daily and Inverse Daily indices, which state their daily formula (2022: −38.41% and +19.15%).

**Done when**, slice by slice, those checks pass, and with the default settings every result stays the same to the last digit: all tests, and the two pinned results.

**Slice 3.1 built (2026-12-16). What building it showed:**
- **The test is asked only of a purchase the cash does not pay.** A purchase the cash pays is always carried: its cash is above nought, so it owes nothing, and its own money is more than all it holds. So the default path asks nothing new, and the five runs take the time they took, but for the run that states a weight each minute, 3 to 6% longer: each of its decisions reads the room.
- **Written as one sum:** the account's own money that what it holds does not tie up is its cash plus what it holds times one less the part required. A purchase is carried where the part required of its price, and its fee, are no more than that. At a part of one the sum is the cash itself, to the last digit, with no separate case.
- **The security traded counts at the trade's price,** every other holding at the price it is valued at. 100 units bought at 100 and traded at 120 are worth 12,000 in the test, not 10,000.
- **What the account is owed is left out of the test.** The prototype left it out; PLAN §14.3 counted it in the account's own money. Counted in, the test at 100% is no longer the cash: a broker that lends nothing would lend against a dividend not yet paid. The plan now says worth for the sum with what is owed, and own money for what the broker tests.
- **The prices a holding is valued at moved from the run into the account,** which needs them at every purchase it tests.
- **A loan with no rate named would cost nothing, unsaid.** A run whose broker lends, and whose `loan_interest` counts from the run's rate, is refused before anything is replayed where it names none. Each model says which it is: `margin` whether it lends, `loan_interest` whether it counts from the run's rate.
- **Market orders for weights sized purchases by the cash and refused a weight above one.** It now sizes them by the room. A sum spent lowers the room by as much and a sum brought in raises it by as much, whatever the part required, so nothing else in it changed. At a broker that lends nothing the room is the cash, and its orders are the same to the last digit.
- **Kept at the most the broker lends, an account's purchases are cut the other way round.** It buys after a rise, and is not carried where its price comes lower than the one shown. SPY at twice the account's worth, trimmed: of 721 purchases, 388 fill in full, 176 are cut, 157 buy nothing.
- **The plain loop's numbers are the product's own.** The prototype decided at 16:15, filled at the next open and traded sums of money in any fraction: 22 and 1,315 fills, 18,981.89 and 31,032.19. The product decides a minute after the open, fills at that close and trades thousandths: 33 and 1,378 fills, 18,818.14 and 30,688.25. At once its worth, the gap to the fund's total return of 18,947.7 is the first day: bought at 371.33, not 368.79.
- **Not in this slice:** S&P's 2x Leverage Daily index, which needs its daily formula as a strategy; and anything sold for an account that falls short, which is slice 3.3. Until then such an account is only kept from buying.
- Forty-five breaks, each alone. Forty-one were caught as the tests stood. Four were not: a close that counted what it sells as still held, an account with exactly the least own money taken for one below it, what cash earns taken off what loans have cost, and a room shown below nought. Each got a case worked out by hand, and is caught.
- 138 tests pass in Rust and 389 in Python; the two pinned results have not moved; the five runs give the very same 15 tables.

---

## Step 4. A source of made-up data, bars for now

**What and why.** A part of the product that writes a whole dataset from a short description and a seed. Every later step needs it: a part is tested on two worlds, and such a pair must be made on demand.

**What it writes:** a dataset as the pipeline writes one, with its description, so the Context serves it like any other. Bars only for now; single trades can be added beneath the minutes later, and no reader changes.
- securities, and a calendar of sessions;
- one-minute bars, with minutes that have no bar, and the daily bars built from them, so the two always agree;
- for every value, the moment it is known, drawn too: a bar's first price apart from its other prices;
- events, each with the day it became known: splits, dividends, a security that leaves;
- a list of members that changes over time;
- a series whose values are revised, and a table that states no time.

**What it is asked for:**
- **two worlds:** the same description and seed for everything known by a moment, another seed for what is not. Every value known by that moment is the same in both, and so is whether a bar is there;
- datasets of shapes nothing like the S&P 500 set: with no calendar, with no time at all.

**What it touches:** creates `development/dokimos/data/synthetic.py` and `development/tests/dokimos/data/test_synthetic.py`. The plan's layout names a folder `data/sources/`; with one file it sits in `data/` until a second source joins it. It leaves alone the small datasets the present tests write by hand: they hold cases worked out by hand.

**How it is checked:** the same seed gives the same fingerprint of rows (step 1); the daily bars equal the minutes summed up, by a plain loop; two worlds are the same in what is known by their moment, row for row, and differ in the rest; the Context serves the set at moments drawn by chance.

**Done when** those checks pass, and the tests of step 0.1 are written on its worlds.

---

## Step 5. The Context as the gate

### What the Context is responsible for

One thing: **what may be known, by whom, at a moment.**
- It knows what the strategy declared it reads.
- It knows, for every value, when it became known.
- It hands out rows: only declared ones, only those known by the run's clock. With them, the moment each became known.
- It says who is in the universe at that moment.
- It passes on the account, as the engine gives it.

**It computes nothing.** No average, no return, no table shaped for a learner.

**It reads the run's clock, and is never told a time.** The engine's part that holds the bars and the Context answer by the same clock, which only the engine's loop moves. Served rows by a time the asker names, with that time a day late, a strategy changed 32 of its 1,316 answers, and no count of the engine saw it: its fills were honest (`stages_3_and_4_several_ways/a_wrong_moment_on_the_strategy_s_side.py`).

### Three kinds of code, and who writes each

| | What it is | Who writes it | What it can reach |
|---|---|---|---|
| The product | the Context, the engine, the broker, the strategy runner | written once, tested, not touched for a strategy | the data |
| A strategy | a file of settings: what it reads, when it decides, which parts it uses | you, or an AI from your note | nothing: it is not code |
| Written parts | a feature builder, a rule that decides, a way to order | an AI, most of the time | only the rows and numbers it is handed |

**The strategy runner holds the Context, and a written part never does.** The runner asks the Context for the declared rows at each moment and hands copies on. A written part cannot ask for another moment, another security or another table, because it has nothing to ask with. It is a plain function of rows and numbers, tested with numbers written by hand. Handed the Context itself, a part could still not reach a later moment or an undeclared table, but it could keep and change what it was handed, or ask row by row and make a run crawl.

### What changes in the Context

| Now | It becomes |
|---|---|
| It is closed in time and open in everything else: a strategy told it may hold SPY read 1,108 daily closes of Apple, and nothing refused or recorded it | A strategy declares what it reads. Any other read is refused, naming what was declared (PLAN §12 says this of a strategy's file) |
| It is made for a moment the asker names | It reads the run's clock |
| It searches the files again at every moment | It loads what the strategy declared once, and at each moment cuts out what is known |
| It cannot say when a value became known | A read can ask for that moment, as a column |
| It computes one thing itself: the total-return index | The index becomes the first feature builder of step 6, with its tests |

**What a strategy declares it reads:** which datasets, tables and values; which securities, as a universe or by name; and how far back: a number of rows, a length of time, or "everything known", said out loud. How far back is also worked out from what the feature builders need, and the two are checked against each other: a feature builder that needs more than was declared is refused.

### Rows loaded once

**Why.** Every strategy is asked at each of its moments (step 6). With the Context as it is, that is slow, because each read searches the files again. With the declared rows loaded once it is fast:

| | The Context now | Rows loaded once | The same |
|---|---|---|---|
| SPY against its 200-day average, 1,316 decisions (`the_gate/`) | 0.672 s | 0.066 s | the same 56 fills |
| SPY against its 30-minute average, each minute of March 2021, 8,970 decisions (`the_gate/`) | 1.495 s | 0.335 s | the same 850 fills |
| SPY against its 30-minute average, each minute of 2023, 97,140 decisions, on the product (`a_strategy_s_side_in_python_or_rust/`) | 16.018 s | 3.607 s | the very same tables |
| the last 253 closes of all 609 securities, read at one moment (`the_gate/`) | 31.8 thousandths of a second | 1.95 | the same rows at 40 of 40 moments |

A strategy over every security, decided daily, spends 42 s reading with the Context as it is and 2.6 s with rows loaded once. A sweep runs one strategy many times, so it pays this once for each run: the runs of a sweep share one working copy of the set (PLAN D104), and each loads its declared rows from it.

**How it stays safe.**
- The rows sit inside the Context. At each moment it cuts out those known then and hands over copies, which can be read and not written. A copy holds nothing else. A cut of the whole table would be quicker, and leaves a way back to the table: a feature builder that reached one row past its cut changed 41 of 1,316 answers; handed a copy, the same mistake changed none.
- "Loaded" means opened from the run's working copy, memory-mapped (PLAN D104). Nothing is brought into memory before it is handed out, so a small machine still gets the same rows.

### What protects against written code

Six feature builders were written as an AI might, and each was put to each protection (`written_code/`). Two worlds of SPY, the same up to 2023-10-16 and different after; 451 moments asked.

| A feature builder that | Handed only what is known | The test on two worlds |
|---|---|---|
| is honest | the same in both worlds | passes |
| asks for "the return of the next day" by mistake | gives no value: the next row is not there | has nothing to compare |
| scales with "every row" by mistake | harmless: every row it holds is known | passes |
| reaches through what it was handed | blocked by a copy; works on a cut of the table | catches it on a cut |
| opens the set's file itself | **not stopped** | **does not see it** |
| has 2022's dates written in from memory | **not stopped** | **does not see it** |

- **Mistakes cannot read the future.** This is the common case, and handing only what is known closes it.
- **Handing copies closes the way back** through what was handed.
- **One gap is left: code that opens the data file on the disk by itself.** Python lets any code open any file.
- **Dates written in from memory** read no data at all, so no program can stop them (PLAN §18, §28). What holds it: your note is implemented literally, each number records where it came from, and a strategy is also run on made-up data and on days after the AI's knowledge ends.

For the gap:
- **No check reads the code.** It would not be robust (PLAN D57 stays).
- **An instruction to whoever writes a strategy,** a person or an AI: a written part uses only what it is handed. It opens no file and reads no data by itself. It goes into the working rules (`CLAUDE.md` and PLAN §19).
- **A review of every written part** before it is used, for that one thing.
- **A room of its own in stage 7** (PLAN §18): written code runs in a process that can open nothing. Measured, it adds 77 millionths of a second at each decision (`written_code/the_cost_of_another_process.py`).

**What it touches:** `information/context.py` and `working_copy.py`; a description of what a strategy reads, in `data/`; `engine/run.py`; their tests; `CLAUDE.md`.

**How it is checked:**
- at moments drawn by chance, and a nanosecond before each, the loaded rows give what today's read gives. Today's read stays in the tests as the reference;
- a read outside what was declared is refused, for each kind of read;
- the test that caps a process's memory (§18.7) still gives the same rows;
- the costs above are measured again on the product.

**Done when** those checks pass, all tests pass, and the two pinned results have not moved.

---

## Step 6. Feature builders

**What a feature builder is.** Code that turns the rows it is handed into a feature: the average of the last 200 closes, a return over 20 days, the swing of daily returns, a rank across members, the total-return index. What a learner is taught, an outcome, is a feature too, taken at a later moment, so it is built by the same code: there is no other kind.

**Its one rule.** It is only ever handed rows. It has no way to the files, the datasets or the clock.

**Every strategy is asked at each of its moments, and its feature builders compute then, from the rows known then.** No value is computed over the whole history, and none is kept between runs. Four ways to get the answers of one strategy were run on the real set and gave the very same trades (`the_gate/the_cost_of_asking_at_each_moment.py`):

| | Asked, the Context as it is | Asked, rows loaded once | A list of answers made before the run | One feature built over the whole history, each value handed out on its day |
|---|---|---|---|---|
| Can a mistake read the future | no | no | no | yes; held by tests alone |
| Works for a strategy that looks at its account | yes | yes | no | no |
| By the day, 1,316 decisions | 0.672 s | 0.066 s | 0.025 s | 0.019 s |
| By the minute, 8,970 decisions | 1.495 s | 0.335 s | 0.068 s | 0.035 s |

The second is taken, for every strategy.
- It is the only way that works for all strategies. A list cannot serve a strategy whose answer depends on its account, such as "sell if I am down 5%".
- It is 3 to 10 times slower than the fourth, and that is 0.05 to 0.3 s on these runs. Five years of minute decisions on one security come to about 19 s against about 2.
- In the fourth the feature builder holds the future in its hands. Two ordinary mistakes use it (step 5).

Building features ahead for the whole history, under a guard as strict as the Context's that shows the very same values, is later work (PLAN §26), taken up when a measure asks for it. A feature costs what it is written to cost: the same three returns took 7.1 ms a decision with a filter for each security, and 1.8 ms from one table by the day.

### What a feature builder is made of

- **One file,** found by its file, as a broker's model is, with settings of any kind (step 2).
- **One job:** rows and its settings in, numbers out. It keeps nothing between two moments.
- **It says what it needs:** which values, and how far back for its settings. The strategy runner checks that against what the strategy declared (step 5).
- **In Python,** as the whole of a strategy's side is (step 7).
- **It can be made of others:** one number over another. It is handed their numbers, not rows.

**First ones:** only what step 9's strategies need. The total-return index, a return over n bars, an average, the swing of daily returns over 252 bars, a rank across members. Written in research so far (`stages_3_and_4_several_ways/strategy/calculations/`): the last value, an average, a return over n rows, the swing, one number over another.

**What it is held to:**
- two worlds, with the moment of the change drawn many times, looking at the numbers a feature builder gives and not only at what the strategy then answers;
- a reference worked out apart, by hand or by a plain loop. A feature builder can be wrong without using the future, and only a reference sees that (a lesson of §13);
- a feature builder whose memory fades but never ends states how many rows back it starts.

**What it touches:** creates `development/dokimos/computation/` with a folder for the feature builders, one file for each, and their tests. The total-return index moves out of `information/context.py`, with its tests.

**Done when** each first feature builder passes its test on two worlds and its reference, and the strategy "SPY above its 200-day average" gives its 56 fills through the strategy runner.

---

## Step 7. The strategy file, its runner, the first parts

**A strategy is a file** of settings, not code (PLAN §12). It states:
- what it reads (step 5);
- when it decides: every bar, every minute, a clock time, a calendar rule, the moment an event becomes known. A dataset with no calendar gives no calendar rules; its strategy names moments;
- its features, each under a name, from feature builders (step 6);
- its rule: what it wants to hold, from its features and from its account;
- how it orders: the part that turns what it wants to hold into orders.

**The strategy runner** asks the Context for the declared rows, hands them to the feature builders, hands their numbers to the rule, and answers the engine's one question at each moment. It checks the whole file before anything runs: a name no part has, a setting a part does not take, a number out of its range, a feature builder that needs more rows than were declared, each refused with the place in the file where it stands.

**Parts** are one file each, found and checked like the broker's models. Built first: only the parts step 9's strategies need.

**A strategy can be made of two.** One reads daily bars and decides "buy today". The other is asked every minute of that day, reads the minute bars, and decides when to send the order, and of what type. They share a note. The engine sees one strategy and asks one question at each moment.

**How the file states its features.** Two forms were built and give the same answers. In one the file lists its features, each under a name, and the rule names those it uses: one feature feeds several parts, is computed once at each question, and has one address when a setting of it is swept. In the other each is stated in place, where it is used, and one used twice is written twice. The first is taken.

### How a strategy answers: with orders

A strategy answers the engine with orders and nothing else: a number of units or a sum of money, its type, its price, how long it waits, its closing orders, and, where it acts on a lot or an order it already has, that one's id. The engine gives every order an id (PLAN D135).

**What a strategy wants to hold is not an order.** "60% of my account in SPY" is turned into orders by the strategy's own part, the one PLAN §12 calls the execution policy. It chooses whether that is a sum at the market, a number of units with a limit, or something else. The broker never sees a weight (PLAN D28).

**What that part is handed:** the account as the strategy is shown it, with what each holding is worth, and the strategy's own orders the broker still has, each with what it still has to trade. How it deals with those earlier orders is its own rule. The first such part states a market order for the sum that is missing, counts its waiting orders as on their way, and cancels none; where it holds too much, it closes units of lots it names, which lots being the strategy's choice, stated in its settings.

**Orders and lots.** Each order opens a lot of its own, with its closing orders (step 0.1, rule 10). So a strategy must be able to:
- open a lot, with an order that names no id;
- close a number of a lot's units, by the lot's id;
- state the closing orders of a lot again, by its id, since an event that changes a lot's units cancels them (step 0.1, rule 15), or state them as none; stated for some of its units, those are split off as a lot of their own, with an id of its own, unless the broker's model takes closing orders only on a whole lot;
- cancel an order the broker still has, by its id.

**Shown** (`stages_3_and_4_several_ways/the_chain_against_today_s_product.py`): with strategies as files, the first parts, and the engine handed orders only, the three runs give what the product gives now: 56, 850 and 7,151 fills.

### Order types

**A strategy names any type by its name and its settings:** `{"limit": {"price": 98.0}}`. The core lists the types it has, and refuses an unknown one at once, naming those it knows. So a new type changes nothing in how a strategy states an order.

**Stop-limit and trailing stops are more than one file each.** The core asks a type one thing now: which single price do you wait for? A stop-limit waits for one price and then for another. A trailing stop's price moves with the market. The question grows first, so that a type can keep something from one bar to the next. Built when a strategy needs one.

### Where a strategy's side runs

**In Python: the strategy runner, the feature builders, the rules that decide and the ways to order. In Rust: the engine, the broker, the account and the point-in-time index.** Five kinds of strategy were run on the product, with their Python side asked at every moment, and with the same answers handed to the core beforehand so that no Python is asked at all (`a_strategy_s_side_in_python_or_rust/`; "A strategy's side in Python or Rust", in the tests' file). Every way gave the very same tables.
- Deciding is at most 0.6% of a run, and turning decisions into orders at most 0.8%: in Rust they would save almost nothing.
- The engine in Rust takes 0.001 to 0.09 s of a run.
- The time is in reading rows through today's Context (22% to 94% of a run), which step 5 cuts; in features as they are written; and in the product's Python around the strategy at each moment, which builds the account over every declared security. Writing that part lean is later work (PLAN §26).
- Crossing from the core into Python and back costs about 4.3 millionths of a second a decision.

The strategy runner holds the run and asks it for the next question (step 0.1), so nothing in the core calls back into Python.

---

## Step 8. Learning

**What a learner is.** The part of a strategy that learns from the past in place of following a fixed rule.

**Who knows about it: the strategy alone** (D127). Nothing outside the strategy knows that it learns, or when. There is no "learning day" in the design.

**Two jobs, and a part that says when** (D136, PLAN §11.5).
- **Learn:** handed what it is taught (features beside the outcomes that followed, or the strategy's own record of its decisions, fills and worth), it gives what it learned.
- **Forecast:** at every decision, handed what it learned, which it cannot change, and the features of now, it gives forecasts. The rule turns them into what to hold.
- **When it learns** is a part named in the strategy file, found by its file: never, once, every n decisions (n = 1 is every decision). Another rule is another file. The runner asks the learner to learn only when that part says so.
- **How it learns** is the learner's setting: again from its whole window, or by updating with what is new, where it can; the runner then hands it only the new rows.
- What it learned is kept in the strategy's memory, one for each run. A learner that keeps something in itself is refused at its first decision.
- At a moment it learns, it is handed only rows known then: what came before is its past, and nothing after exists for it. A learner written for a strategy uses only what it is handed (D125), checked by review.
- Its forecasts are worked out on one thread where it adds them up from parts.

**A test period** (D137) is optional in the strategy file: from its start the learner learns no more, and the report shows its results apart. Without one, nothing changes.

**Shown:**
- No file of the engine, the broker or the Context holds a word about learning.
- A strategy that learns again about every three months ran on the engine with nothing changed (`learning/a_strategy_that_learns_by_itself.py`). Asked at 1,316 moments, it learned at 18 of them by its own choice; no fill broke the time rule and the account balanced.
- A strategy can play time forward by itself, with an engine of its own (`learning/a_strategy_that_runs_an_engine_of_its_own.py`). Nothing is built for it. Inside 18 of its 1,316 decisions, a strategy ran 72 whole backtests on the bars it had been handed. No inner run was handed a bar of a later day than the outer run had reached. The outer run was the very same as one with the same answers and nothing run inside. Each run has a clock of its own (step 0.1, rule 1), so an inner run cannot move the outer one's.

**Tried, to choose how a strategy learns** (`how_a_strategy_learns/`). One strategy that learns, on the real set: each day at 16:15 it gives each S&P 500 member a forecast of the next day's return, less the members' average, from its returns over 1, 5, 20 and 60 days, each a z-score across the members. The forecast is a least-squares fit over the last 250 days. It holds the 10 highest in equal parts. No costs were charged.
- **Where the learning runs changes no trade.** The strategy learned inside the run every 63 decisions (16 fits). A job outside the run made the same 16 fits, each from a Context of its moment, kept with that moment. Another job worked out every forecast ahead. All three gave the very same 17,111 fills and the same worth at every close.
- **Forecasts kept as a dataset need nothing new.** Kept with the moment each was worked out, and read through the Context like any data, they gave the very same decisions again.
- **The test on two worlds finds a fit made on the future.** In the second world, every daily price from 2025-01-02 on was moved by a random factor of 0.9 to 1.1. Every way decided the very same before 2025 in both worlds, but one. A fit made on the whole set and used from 2022 changed all of its 694 decisions before 2025.
- **The stamp is what protects.** The same forecasts, stamped with the moment their fit was made, were served at the last decision only: the Context kept them from the 1,315 before. Stamped with their decision's moment instead, they gave the leaking run again, and nothing could tell.
- **Reading costs the time, not learning.** Each run took 58.7 s learning inside the run, and 122.6 s learning at every decision. The fits made ahead took 2.2 s, then 56.7 s for the run. The forecasts made ahead took 56.9 s, then 1.0 s for a run that held them in memory, and 7.8 s for one that read them through the Context. Each decision reads 312 days of closes for about 500 members; one fit takes about 2 ms.
- **A fit made once and never again is another strategy.** One fit, on what was known at 2023-12-29, was used unchanged from then on. From 2024 on, it held 35% of what the strategy that learns every 63 decisions held. The fit made on the whole set held 50%. Learning at every decision held 74%.

**Four ways to build a strategy that learns, tried** (`architectures.py`, `each_architecture_compared.py`):
- **A1:** one piece of code that decides by itself when it learns.
- **A2:** a learner with two jobs, learn and forecast, called by the runner on the schedule the strategy file states. The runner hands back what it learned, and hands forecast a copy it cannot change.
- **A3:** a trainer run to a moment, whose learning the runner stamps with that moment; then a trader run that never learns, and refuses a stamp later than its own first decision.
- **A4:** phases the run states: when learning is allowed, and when orders are.

Each was tried on three strategies: least squares; a bandit that learns from its own account alone, following each day the rule, momentum or reversal, under which its account grew more; and a rule with no learner.
- **Built differently, the same trades.** A1 and A2 gave the very same fills for each strategy. Learning until 2023-12-29 gave the very same holdings from then on in all four. The rule alone gave the very same fills as written today and through the runner, in 67.3 s and 68.1 s.
- **Only learning inside the run learns from its own account.** The bandit of A1 and A2 kept learning. A3's trader and A4 kept what was learned by 2023-12-29. A4's bandit learned nothing: in its phase without orders the account never moved, so every reward was nought.
- **A mistake A1 cannot catch, and A2 cannot hold.** Told to stop learning at 2023-12-29, A1 learned on where its code forgot to check: 501 of its 564 decisions from then on changed, and nothing said so. In A2 the learner has no moment of its own to learn at. A learner that kept something in itself, or changed what it learned while forecasting, was refused at its first decision. So was a trader handed what was learned on the whole set.
- **What none of the four stops.** A learner that reads the data file itself, every day in it. The test on two worlds found it where it read its own world's file: 694 of 1,005 decisions changed. Where it read the real file by a fixed path, the test missed it. An audit hook in the same process sees a file opened by Python or NumPy, but not one opened by Polars. Only a process that can open nothing stops it (D125, stage 7).
- Every other run made the very same decisions before 2025 in both worlds. No fill broke the time rule, and every account balanced.

**Heavier models** (`heavier_models.py`, `a_forest_twice.py`). scikit-learn 1.9.1 and LightGBM 4.7.0 were installed apart and deleted after. The data: what was known at 2025-03-31, with 31 returns of each member as features, the setup this step plans, over 250 and 750 days (125,140 and 374,011 samples).
- **Learning once:**
  - least squares: 9 ms and 27 ms;
  - 500 boosted trees: 1.3 s and 3.0 s;
  - a network of 64 and 32: 3.7 s and 11.0 s;
  - a forest of 50 trees of depth 20: 5.6 s and 23.9 s, so about 2 and 8 minutes for the paper's 1,000.
  - Building the samples took 0.42 s and 1.22 s; one new day's took 2 ms.
- **Learning again at each of 1,005 decisions,** on 750 days, would add 21 minutes for least squares, 71 minutes for the boosted trees, 3.4 hours for the network, and 7 hours for the 50 trees: about 134 hours for the paper's 1,000. Every 63 decisions it adds 20 s, 70 s, 195 s and 421 s.
- **Changing what was learned with the new day alone** took 0.1 ms to 34 ms.
  - For least squares it gives the very same model, by taking out the day that left the window and putting in the new one (forecasts within 5e-16). A run that learns at every decision then costs 4 s more, not 21 minutes.
  - For the others it is another model: of its ten highest forecasts, 0 to 3 were among those of the model learned again.
- **A forest is the same only on one thread.** Learned twice with the same seed, it grew the very same trees. Its forecasts, added up on all threads in the order they finish, differed for 329 of 503 members, by up to 2.6e-18. Added up on one thread, they were the very same.
- **What was learned weighs** 8 KB for least squares, 1.5 MB for the boosted trees, 0.14 MB for the network, and 7 to 8.5 MB for 50 trees, about 170 MB for 1,000. Copying it to another process and back took up to 22 ms, about 0.2 s for 1,000 trees.

**What a learner learns from is features.** A learner that wants 31 past returns for each company, or sequences of 240 days scaled in its own way, gets them from feature builders. What it is taught is a feature taken at a later moment: "what happened after day d" exists only for days whose "after" is already known. The Context does not know.

**The strategy to build.** No published strategy that learns was found with code and with results inside 2021 to 2025. So ours is a test of the design, not of a number. It takes the best-specified published setup, Krauss, Do and Huck (2017):
- **reads:** for each member, its daily closes, 990 days back;
- **features:** 31 returns for each day (over 1 to 20 days, then 40, 60 and so on to 240); **taught:** whether the next day's return was above the middle of all members;
- **learns:** a forest of 1,000 trees, fitted on 750 trading days, used for the next 250, then moved on by 250;
- **holds:** the 10 members with the highest forecast, in equal parts, for one day. The paper also sells short the 10 lowest, which needs step 3.

The data fits two such rounds, trading about 2024 and 2025. The forest needs one library, added with its exact version when this step is built.

**Done when** the strategy runs through the strategy runner and gives the very same trades as a plain Python replay with the same library and the same seed, and passes its test on two worlds.

---

## Step 9. Checks against published results

**Why.** The strongest check of the whole chain is a strategy whose result someone else published, compared year by year. "Positive, and of the published size" is too loose to catch a fault (a lesson of §13). These join the plan's reference strategies (§7.5): one list, each checked against its published result where one exists. The engine is also checked against cases worked out and reasoned by hand, each stating one rule (step 0.1).

| Strategy | What it proves | Years we can check | Needs |
|---|---|---|---|
| Holding SPY | dividends, the account | 2021 to 2025 | step 7. 2021 uses one close from the raw files (373.88 on 2020-12-31) and then gives +28.75%, the published figure |
| S&P 500 Equal Weight | membership day by day; every split, spin-off and merger | 2022 to 2025 | steps 6 and 7 |
| S&P 500 Low Volatility | a feature, a rank, weights from a feature | 2023 to 2025 | steps 6 and 7 |
| S&P 500 2x Leverage Daily, Inverse Daily | borrowing and short selling, by a stated daily formula | 2022 to 2025 | step 3 |
| The strategy that learns | the design, for a very different kind of strategy; no published number to match | about 2024 and 2025 | step 8, and step 3 for its short side |

**What the lessons of §13 ask of it:**
- **A second source for every figure.** A published number is used only once a second source agrees. The figures so far come from S&P's own pages; a second source for each is still to be found.
- **Weights set again every day,** where the published figure assumes money fully invested.
- **An index needs parts of its own:** third-Friday dates, the upkeep between two resets, a cash takeover put back into the other members.
- **A difference that is expected is said in advance,** such as an index that resets at the close it reads, where the account fills at the next price.

**Where the data is short, nothing is wrong with the program.** Two ways to still check those years:
- from the first reset we can form (2021-03-19 for Equal Weight), compare with S&P's own daily level of the index, if its pages give it;
- for the rest, compare the program with a plain replay of the same rule that starts on our first day.

**Done when** each strategy's yearly results are set beside the published ones, with each difference explained or listed as open. A check informs; it sets no pass mark in advance.

---

## The decisions, and the passages of the plan they rewrite

The rows follow the plan's last, D116 (idle cash earns nothing unless a run names a rate series). Each is written into `archive/PLAN.md` when it is rewritten, with every passage named here.

| Row | Decision | Step | Passages of PLAN.md it rewrites |
|---|---|---|---|
| D117 | One clock for each run, moved only by the engine's loop. The engine acts at each instant on what is known by then, waits for what is not, and works nothing out again. One part, the clock, holds the bars and hands out only what is known by it. An order gets the first price made after it: a bar's first price if the broker had it by the bar's start; otherwise nothing of that bar, and the next bar's first price, or the day's official close in the session's last bar. A fill takes effect at the moment its price is known. What cannot be paid waits: whole units one by one, a fraction or a sum in one piece. Each order is its own lot, with its closing orders, settled bar by bar. The engine is handed orders, never a weight. A fee is charged with each fill. No cancel acts before the order has met its first price, and one that comes too late is void. A bar published late is listed, and what was done stays. Each order ends in one outcome; every table a run gives states its order | 0.1 | §4 principle 2; §6.4, the bars' known times; §7.2; §7.6; §7.9, the time rule's check; §17.4; §22.1 to §22.5; §24.2; §25.2; §26.2, rules 2 and 8; §27.1; §27.2; §28; D12; D18; D20; D21; D90; D92; D95; D107; D115; the glossary; the lessons of §13 |
| D118 | Names: a weight; a model of the broker; a percentage for every rate and cost; a slot, the span one bar covers (a stretch stays the days a ticker meant one security); closing orders, a position's stop-loss and take-profit (an exit stays a security that ends); a lot, one purchase with its closing orders; a board lot; a learner; a feature builder; the strategy runner | 0.2 | §26's title; every "way" of §7.6 and §22 to §28; every "share" meaning a part, a weight or a security (§3, §7.3, §7.6, §17, D25, D98, D115); "model" meaning a learner (§4, §7.1, §7.4, §17, §26.7, and the rows of §11 that use it); "exit" meaning a stop-loss or take-profit; D110; D111; the glossary |
| D119 | A set is known by the fingerprint of its rows; the raw files keep the fingerprint of their bytes; a run records the fingerprints of the datasets it read, and no code | 1 | §4 principle 10; §2, "reruns exactly from its record"; §7.1, the backtest store; §7.3, load; §7.7, the spec and the run id; §8.4.2; §8.4.3; §9, stage 5; §17.5; §17.6; §17.13; §17.15, point 10; §18.7, point 10; D36; D84; D99; D102 |
| D120 | A setting declares what it takes: a number with its range and unit, a whole number, a text, a name among a few, a model, a list of models | 2 | §26.2, rule 5; §26.9 |
| D121 | Each security states its currency, taken from the source that states it; everything of a security is in that currency; a run states its account's, and refuses another | 3.0 | §17.3; §17.5; §17.7; §17.10; §18; §22 |
| D122 | The account is one balance sheet. Borrowing, short selling and falling short are models. One test holds it: after a trade, its own money is at least what is required. The margin is tested against every price a bar shows | 3.1 to 3.3 | §7.6; §9, stage 3; §22.4; §22.7; §24.6; §25.2, rules 5 and 13; §25.6; §26; D110; D114; D115 |
| D123 | Made-up data is written by a part of the product, from a description and a seed; bars now, single trades in stage 6 | 4 | §7.3, sources; §9, stages 2, 3 and 6; D49; D114 |
| D124 | The Context is the gate. A strategy declares what it reads; the declared rows are loaded once and cut at each moment by the run's clock; a read can state when each value became known; the Context computes nothing. The strategy runner holds it; written parts are handed rows | 5 | §7.1; §7.3, the Context, `ctx.feature`, `ctx.tri`, "a feature computed beforehand"; §7.5, `decide(ctx)`, `on_fill`, the execution policy's Context; §7.10; §18; §19; §20; §21; §23.3; §24; D28; D56; the glossary |
| D125 | Written code uses only what it is handed: an instruction to whoever writes it, and a review of each part. No check reads code (D57 stays). A process of its own in stage 7 | 5 | §7.1, rule 2; §7.9, the row "data path"; §7.10; §7.11, working rule 4; §7.15, `checks/datapath`; §9, stage 4 |
| D126 | Every strategy is asked at each of its moments. A feature builder is handed rows and computes at that moment; an outcome is a feature taken at a later moment, with no code of its own. No value is computed over the whole history, and none is kept between runs | 6 | §7.4; §7.9, the self-tests of planted look-ahead; §7.15, `computation/`; §8.3; §9, stage 4; §10, features built ahead under a guard; §13, the lesson on the key of the cache; D13; D47; D55 |
| D127 | Learning is the strategy's own: it learns at its own moments, from rows known then, and the engine runs none | 8 | §7.1, the engine's line; §7.4; §8.3; §9, stage 4; D35; D82 |
| D128 | One list of reference strategies, each checked year by year against its published result where one exists; the engine is also checked against cases worked out and reasoned by hand | 9 | §7.5, the reference strategies; §7.9, the self-tests "benchmark" and "replication"; §9, stage 4's "done when" |
| D129 | A strategy's side is Python: the strategy runner, the feature builders, the rules that decide, the ways to order. The engine, the broker, the account and the point-in-time index are Rust | 7 | §6's opening; §7.5, "a new Rust component"; §7.12; §7.15; §8.3; §8.7; §9, stage 4; §10, the per-moment Python written lean; D59; D81 |
| D130 | No screening mode: every run goes through the broker, and the engine is handed orders only. A faster way is later work, shown to give the very same results | 0.1 | §7.6, screening mode; §8.3; §8.7; §9, stage 5; §10; D59 |
| D131 | A bar that cannot tell is settled by the profile's rule, cautious by default, and every run counts and lists such bars. The worst and best case of a whole run, by runs that branch at each such bar, is later work | 0.1 | §1; §2; §3's worked example; §7.6, "worst case and best case"; §9, stage 5's companion runs; §10; §25.6; D23; D76; O18 |
| D132 | Walk-forward choosing trains on the previous 3 years by default; the length is a setting | the plan | §3's worked example; §7.7; §9, stage 5; D72 |
| D133 | The minute bars are the record after the exchanges' cancellations of trades; single trades with their cancellations are for the gold set. A ticker silent for 63 sessions, about the exchanges' 90 calendar days, separates two stretches; the number is a setting of the recipe, and on today's files any from 6 to 658 gives the same securities | the plan | §6.2, retractions; §17.7; §17.8; §17.15; D100 |

---

## The experiments

All in `research/experiments/`. Each folder is deleted when its step is built: its cases become tests of the product.

| Folder | What it holds | Step |
|---|---|---|
| `stages_3_and_4_several_ways/` | the engine written in parts in Python, the reference for the engine of step 0.1, with each part that has a choice built two ways; the strategy's side on top of it: declared rows, feature builders, rules and ways to order as one file each, strategy files, the runner in two forms; twenty-one cases worked out by hand; every build against the test engine and against the product on the real set; the account held to one test; thirteen planted faults put to six kinds of test; the size and the cost of each part | 0.1, 3, 5, 6, 7 |
| `when_a_fill_takes_effect/` | how long after a bar starts its first trade comes, over the whole set; an hourly example and a daily one on real prices, with a first price stated as known at different moments | 0.1 |
| `which_price_an_order_gets/` | the designs for the price an order gets from a bar, on 60 securities over 2023, on bars of five minutes to a day: each price traced to the minute its trade was made in; orders that wait for a level; a strategy that acts on what it saw inside the bar; one real case of each kind where the designs part; how a security's price follows the market while nobody trades it; what a strategy can take from a stale price, from a cancel, or from an opposite order; when the official close is made | 0.1 |
| `engine_instant_by_instant/` | a test engine in plain Python where each rule that was weighed is a setting, so that two rules run on the same case; its checks against the product's core, on plain orders, on weights and on closing orders; the clock that jumps against clocks that tick | 0.1 |
| `engine_on_one_clock/` | a copy of the product's Rust core with its engine on one clock, used as a second check of the test engine; a purchase that cannot be paid with the money of a sale not yet made, on hourly and on one-minute bars | 0.1 |
| `engine_under_the_limit/` | helpers that load a built copy of the core; when a day's prices are known; an order that bought, listed by the product as trading nothing | 0.1 |
| `what_a_run_shows/` | what the engine holds before its first decision; how often a bar is missing; a strategy that turns a weight into an order itself | 0.1, 7 |
| `fingerprint_of_rows/` | the same rows written four ways: four fingerprints of the file, one of the rows | 1 |
| `registry_of_parts/` | settings of any kind, on a copy of the registry | 2 |
| `margin/` | what a test on the close misses | 3 |
| `the_gate/` | asking at each moment against the other ways, by the day and by the minute; a wide read; rows cut for many moments at once | 5, 6 |
| `written_code/` | six feature builders put to each protection; the cost of a process of its own | 5 |
| `feature_values/` | a running average changes its last digits when older rows are removed: 163,644 of 727,738 values. It matters only if values are ever computed for many moments at once | 6 |
| `a_strategy_s_side_in_python_or_rust/` | five kinds of strategy run on the product with their Python side asked at each moment, and with the same answers handed to the core beforehand: where a run's time goes | 7 |
| `learning/` | a strategy that learns, run on the engine unchanged; and a strategy that runs whole backtests of its own inside one decision | 8 |
| `how_a_strategy_learns/` | one strategy that learns, run six ways on the real set and on a second world: learning inside the run, every 63 decisions or at every decision; its fits made ahead by a job, each kept with the moment it was made; its forecasts made ahead; one fit made once and then never again; and one fit on the whole set, the fault the test on two worlds must catch. Then its forecasts kept as a dataset, read through the Context, stamped as made and stamped wrong | 8 |
