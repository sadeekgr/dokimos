# The tests behind the plan of changes

What each rule of step 0.1 of `research/plan_of_changes.md` rests on: the question, the script that answers it, and the result. One section for each rule or group of rules, under the name the plan gives it. Every script is in `research/experiments/`.

Unless a line says otherwise, a "case" is drawn by chance: three securities on one-minute bars for an hour, some minutes with no bar, prices that wander by cents, and a strategy whose orders are fixed beforehand: units or a sum, at the market, with a limit or a stop, with a stop-loss and a take-profit, cancels, and too little cash on purpose. Prices are stated as known in one of three ways: as each bar ends; a first price as its bar starts and the others as it ends, which is what the product takes for granted now; or at moments drawn, up to five minutes late.

## The engines the tests use

| Engine | What it is | How far it is trusted |
|---|---|---|
| the product's core | `development/dokimos`, as it is | it is what the others are set against where its rules stay |
| the test engine | `engine_instant_by_instant/the_test_engine.py`: plain Python, in which each rule that was weighed is a setting, so that two rules run on the same case | on the moments the product takes for granted it gives the product's fills, and the same cash and units at every decision: plain orders in 600 of 600 cases (`against_today_s_core.py`); weights in 600 of 600 with whole units and 600 of 600 with fractions, once it holds the product's rules for a weight and its rounding (`weights_against_today_s_core.py`). Against a copy of the product's Rust core with its engine on one clock (`engine_on_one_clock/`): 600 of 600 for each of the three ways prices are known (`against_the_second_model.py`). Its stop-loss and take-profit are simpler than the product's: see "Lots, and the closing orders of a position" |
| the engine in parts | `stages_3_and_4_several_ways/engine/`: the rules of step 0.1 and no other, in six parts, but for an order that comes inside a bar: it gives that order the bar's last price, until it takes rules 3 and 14 (step 0.1, "The reference"). The reference for the engine of step 0.1 | every build of it gives what the test engine gives, to the last digit, on every fill, what every decision is shown, how every order ended, and the account: 54,000 runs, none apart, 165,024 fills (`the_same_as_the_reference.py`). And it gives the product's trades on the real set: see "Against the product on the real set" |

## What today's engine gets wrong

Five faults, each from the engine working out a fill ahead or counting it from its bar's start.

| | The fault | Shown by |
|---|---|---|
| a | A fill is shown from the moment its bar starts or ends, before its dataset says its price is known. A decision in between is shown a price that is not known yet | `engine_under_the_limit/when_a_day_s_prices_are_known.py`: a day's first price is never known as its bar starts |
| b | A cancel that arrives in a slot with no bar acts at once. The order vanishing tells the strategy that no trade will come in that slot | |
| c | A weight stated again is sized from where its earlier order will fill, which is a bar to come | found 3 times in 2,000 pairs of worlds |
| d | An order that bought or sold is listed among the orders that traded nothing: 170 of 1,133 rows of that list, in 130 of 300 cases | `engine_instant_by_instant/each_order_ends_once.py`; `engine_under_the_limit/an_order_that_bought_listed_as_trading_nothing.py` |
| e | Two of the tables a run gives are written in no stated order | |

The product's own tests do not see them. They compare two sets of data that are the same in every bar that had started: see "The kinds of test".

## One clock

`engine_instant_by_instant/the_clock.py`; 300 cases for each line.

| Question | What was run | Result |
|---|---|---|
| Is it right to jump to the next instant and skip the time between? | the same cases with a clock that jumps, and with one that ticks every 10 seconds | the very same fills and decisions in 300 of 300, twice. 19,966 instants by jumping against 106,722 by ticking |
| Can the broker look only every so often? | a clock that ticks every minute, and every 7 seconds | the same in 13 of 300, and in 0. That is another broker, not the same one made slower |
| One clock for each run, or one for the program? | a strategy runs an engine of its own inside every third decision (1,195 inner runs), then reads a price | with a clock for each run, what it reads and its fills are the same as with no inner run in 300 of 300. With one clock for the program, in 222 of 300 where the inner run is set in the same day, and in 0 where it is set in the day after |
| A time handed over with every request, or none? | one wrong time planted: where the engine notes each security's last price to show the strategy, it asks for the bar as of ten minutes later | every fill is the same in 300 of 300, so no check of the account sees it. What the strategy is shown differs in 300 of 300. Where the part that holds the bars also holds the clock, the request takes no time, and the mistake cannot be written |

## Bars known in order

| Question | Result | Script |
|---|---|---|
| Is the set ever known out of the order of its bars? | no: 0 of 761,744 daily bars, 0 of 292,356,282 one-minute bars. In 11 daily bars the other prices are stated as known before the bar's own first price | `engine_instant_by_instant/published_in_order.py` |
| Must a security's bars take effect in the order they happened? | yes. Taken as each is published, no price is used early, and the trades are others in 282 of 300 cases: an order to buy once the price rises to 101 buys at 103 in the second minute, because the first minute, which reached 102, was published later | `engine_instant_by_instant/the_clock.py` |
| Is it enough to wait for the earlier bars that exist? | no. An empty minute is then taken as known to be empty: the engine acts on a later bar while an earlier one may still be published. Two worlds: 247 of 300 | `engine_instant_by_instant/nothing_before_it_is_known.py` |
| What closes it? | a later bar waits until every earlier slot holds a known bar, or is past the moment by which its table says a price is known at the latest: 300 of 300. On the real set it changes nothing | the same |

## From which moment a fill counts

A bar's first price is the price of the first trade made inside it. An order that waits at the broker as the bar starts is filled at that price whatever is chosen. The question is the moment from which the account has the fill. Scripts in `when_a_fill_takes_effect/`.

**When the first trade of a bar comes** (`when_the_first_trade_of_a_bar_comes.py`, `how_soon_a_first_price_is_known.py`; regular session, the whole set). The one-minute bars state how many trades each minute had. With n trades spread evenly, the first comes after about 60 / (n + 1) seconds.

| Trades in the minute | Part of the 271,516,088 minutes that traded | The first trade comes about |
|---|---|---|
| sixty or more | 56.98% | within the first second |
| twelve to 59 | 39.23% | 2 seconds in |
| six to eleven | 2.94% | 6 seconds in |
| three to five | 0.71% | 12 seconds in |
| two | 0.10% | 20 seconds in |
| one | 0.04% | 30 seconds in |

Of all 296,037,810 minutes of the regular session, 8.11% have no trade at all.

| How long after a longer bar starts its first minute that traded ends | Daily bars, 761,744 | Hourly bars as built from the one-minute bars, 4,553,094 |
|---|---|---|
| a minute: the first minute traded | 98.359% | 93.008% |
| one to five minutes | 1.568% | 6.318% |
| five to thirty minutes | 0.063% | 0.640% |
| more than thirty minutes | 0.010% | 0.024% |
| no trade in the whole bar | | 0.010% |

ERIE on 2021-03-01 trades at 9:58 and then not until the minute from 10:07, at 243.54, which is the first price of its hourly bar from 10:00. NVR the same day: not until 10:04.

**The start of the first trade's minute, or its end.** One-minute bars are the finest data the set has, so a trade can be placed to its minute and no closer. Counted from that minute's start the account has the fill early, by seconds as a rule; counted from its end, late by what is left of the minute, and never early. Equal parts of 30 securities, run both ways: the same 7,151 fills, the cash short the same 192 times, and 1,727,638.36 (`stages_3_and_4_several_ways/the_chain_against_today_s_product.py`). The end is taken: nothing is then shown early, and a strategy asked inside the minute cannot learn that a trade comes, or its price, or that none comes.

**Hourly bars on real prices, stated three ways** (`on_hourly_bars_three_ways.py`). Hourly bars built from the one-minute bars, March to May 2021, 64 sessions. A strategy that reacts to its own fills: at ten it buys 10 units of each of five securities; as soon as it is shown the purchase it sends a sale with a limit 0.3% above the price paid; at three it sells what is left. It is asked every minute.

| An hour's first price counts | Five securities that trade every minute | The five that trade the most thinly |
|---|---|---|
| as the hour starts | told of its purchase a minute after ten; it reacts before the trade is known to have happened 13 times of 320 | 204 times of 320 |
| as its first minute that traded ends | told a minute after ten; never before | told two minutes after ten, at the middle; never before |
| ... the same trades as the line above | yes: 640 fills, a gain of −315.58 | yes: 640 fills, a gain of 1,429.23 |
| as the hour ends, for a table that states nothing finer | told sixty minutes after ten; other trades, a gain of −313.01 | other trades, a gain of 1,924.34 |
| the same strategy filled on the one-minute bars | 243 sales at their limit against 206; a gain of −294.77 | 247 against 211; a gain of 963.13 |

How coarse the bars are matters more than the moment a first price counts from.

**Daily bars with nothing finer** (`on_daily_bars_with_nothing_finer.py`). The real daily bars, stated as a dataset with no finer data would have to state them: a first price known as its bar ends.

| Strategy | The set's own statement | Nothing finer than the day |
|---|---|---|
| SPY above its 200-day average, decided at 16:15 | 56 fills; 15,267.87 | the very same 56 fills; 15,267.87 |
| equal parts of 30 securities, stated every fifth session at 16:15 | 7,363 fills; 1,728,068.64 | 7,362 fills; 1,728,013.45: 0.003% apart |
| asked at noon, it sells what it is shown it bought that morning | it holds the morning's purchase overnight on 18 evenings | on 1,314 evenings: at noon it does not know of the purchase yet |

A strategy that decides once a bar loses nothing. What is lost is acting inside a bar on what happened in that bar.

## Which price an order gets

The rule (step 0.1, rule 3): **an order gets the first price made after it.** A bar states its first, highest, lowest and last price, not the second at which any of them was made. An order the broker has by a bar's start came before every trade of the bar, so the bar's first price is the first made after it. An order that comes inside a bar gets nothing of that bar, since none of its prices can be shown to come after the order: it gets the next bar's first price, or, in the session's last bar, the day's official close. What follows is why, in the order of the questions.

**Worked out by hand** (hourly bars with nothing finer, so every price of an hour is known as the hour ends). The hour from ten opens at 100, goes down to 97 and up to 103, and ends at 102; the hour from eleven opens at 101 and stays between 100.50 and 101.80. One unit each:

| Sent at | At the market | Purchase with a limit at 98 | Purchase with a stop at 102.50 |
|---|---|---|---|
| 9:59, or 10:00:00 | 100, the first price of the hour from ten | 98: the hour went through it | 102.50: the hour reached it |
| 10:00:02, 10:01 or 10:30 | 101, the first price of the hour from eleven | nothing: the 97 may have come before the order, and the hour from eleven does not reach 98 | nothing, for the same reason |
| 11:00:00 | 101 | nothing | nothing |

The fills from the hour from ten are written at 11:00:00, those at the first price before the others; those from the hour from eleven at 12:00:00. These cases go into `stages_3_and_4_several_ways/cases_by_hand.py` with the reference's change to rule 3 (step 0.1, "The reference").

**The designs set against it** (`which_price_an_order_gets/designs.py`). All but one give a bar's first price to an order the broker has by the bar's start. They differ in what an order gets that comes inside a bar.

| Design | An order that comes inside a bar gets | Its reasoning |
|---|---|---|
| the first price made after the order (the rule) | the next bar's first price; in the session's last bar, the day's official close | the only prices the bars show to come after the order |
| the next bar's first price, always | the same, and over the night where the order comes in the session's last bar | the rule without the official close |
| the bar's last price | the last trade of the bar it came in | the product's rule today, and PLAN §7.6: "the close is taken as a trade after the order arrived" |
| never a first price | the bar's last trade, and so does an order that waits as the bar starts | "the broker looks at the bar's end" |
| a grace | the bar's first trade up to 20 seconds, 1 minute or 10 minutes into the bar, or in its first half; after that its last | "a short delay hardly moves the price" |
| until the first price is known | the bar's first trade for as long as that price is not known: all through the bar where nothing finer is stated; until the minute of the first trade has ended where the one-minute bars say so | an order that came before a price was known may have it |

**What can go wrong.** Each price a design hands out is traced back to the one-minute bar its trade was made in, and set against the moment the order came.

| The trade was made | What it means |
|---|---|
| after the order, for sure | its minute had not started as the order came. A real order could have had this price. It may be late: an error of size, which no strategy can know when it sends the order |
| in the order's own minute | the one-minute bars cannot tell which came first |
| before the order, and nothing traded since | the last price there was. Nobody traded at another price in between, but the price moves with no trade (below), so it may be gone |
| before the order, and others traded since | a price the market had already left. Whatever the strategy learned in between, it trades at the price from before |
| on a later session | the order is carried over the night. A real order sent inside a session is filled in it |

**The data and the orders.** The year 2023, 250 sessions, 4,781,496 one-minute bars of the regular session, for 60 securities with a bar on every session and no split: the 20 that trade the most (a one-minute bar in 100.0% of the session's minutes, 792 trades in a minute), 20 from the middle (98.6%; 80 trades), the 20 that trade the least (47.6%; 32 trades in a minute that traded). Bars of five minutes, half an hour and an hour are built from the one-minute bars; the daily bars are the set's own, with their official close. In every slot of every security one order is sent as the slot starts, one 2 seconds in, one at its middle, one a second before it ends, and one at a second drawn by chance. The price is set against what was traded as the order came: the last price of the one-minute bar the order came in, or, where that minute had no trade, the first price of the next minute that traded.

*1. When the trade handed out was made* (`what_each_design_hands_an_order.py`). Hourly bars, 29,860 orders for each group, each sent at a second drawn by chance. First the 20 that trade the most; in brackets, the 20 that trade the least.

| Design | After the order, for sure | In its own minute | Before, nothing traded since | Before, others traded since | Carried over the night | Apart from what was traded, at the middle |
|---|---|---|---|---|---|---|
| the first price made after the order | all | none | none | none | none | 0.176% (0.181%) |
| the next bar's first price, always | all | none | none | none | 16.68% | 0.213% (0.210%) |
| the bar's last price | 98.38% (95.63%) | 1.62% (1.67%) | 0.00% (2.70%) | none | none | 0.175% (0.170%) |
| a grace of 1 minute | 96.66% (94.79%) | 3.32% (2.48%) | 0.02% (2.73%) | none | none | 0.169% (0.165%) |
| a grace of 10 minutes | 81.65% (81.76%) | 3.32% (3.27%) | 1.75% (6.25%) | 13.27% (8.73%) | none | 0.143% (0.135%) |
| the first price in the bar's first half | 48.11% (48.57%) | 3.32% (3.34%) | 1.75% (7.06%) | 46.81% (41.03%) | none | 0.130% (0.121%) |
| the first price all through the bar | 0.00% (3.02%) | 1.70% (1.66%) | 1.75% (4.44%) | 96.54% (90.88%) | none | 0.192% (0.180%) |
| the first price until its minute has ended | 96.68% (93.96%) | 3.32% (3.34%) | 0.00% (2.70%) | none | none | 0.169% (0.156%) |

"Never a first price" is the bar's last price for an order that comes inside a bar. The rule and the bar's last price on the other bars:

| Bars | the rule: apart | the bar's last price: made before the order, nothing traded since | the bar's last price: apart |
|---|---|---|---|
| five minutes | 0.041% (0.039%) | 0.00% (16.15%), and 19.65% (17.53%) in the order's own minute | 0.040% (0.018%) |
| half an hour | 0.126% (0.129%) | 0.00% (5.47%) | 0.126% (0.117%) |
| an hour | 0.176% (0.181%) | 0.00% (2.70%) | 0.175% (0.170%) |
| a day | 0.441% (0.451%): the official close | none: the official close is made as the session ends | the same price |

*2. On one-minute bars* (`on_one_minute_bars.py`), the finest bars the set has, so nothing finer is there to measure against: the rule and the bar's last price side by side. One order at a second drawn by chance in every five minutes: about 384,000 for each group. The set states how many trades each minute had; with n trades spread evenly, all of them lie before an order that comes at any second of the minute with a chance of 1 in n + 1.

| | The 20 that trade the most | 20 from the middle | The 20 that trade the least |
|---|---|---|---|
| the bar's last price: the chance it was made before the order came | 0.29% | 2.20% | 3.61% |
| the rule: how long the order waits for its price, at the middle; for 99 orders in 100 | 30 seconds; under 1.0 minute | 30 seconds; under 1.5 minutes | 69 seconds; under 17.6 minutes |
| the two prices apart, at the middle; for 99 orders in 100, with the official close in the session's last minute | 0.0055%; within 0.073% | 0.0144%; within 0.127% | the same price; within 0.332% |

*3. An order sent two seconds after a bar starts,* as when a decision is made as a bar ends and the order takes two seconds. How far from what was traded as it came, at the middle, the 20 that trade the most:

| Design | Five minutes | Half an hour | An hour | A day |
|---|---|---|---|---|
| the first price made after the order | 0.080% | 0.218% | 0.301% | 1.018% |
| the bar's last price | 0.080% | 0.218% | 0.302% | 1.018% |
| a grace of 20 seconds or more; until the first price is known | 0.043% | 0.048% | 0.047% | 0.204% |

This is the cost of the rule: such an order is filled a bar late. A grace is near in price because it hands the order a trade made in the seconds before it came. The remedy is finer bars: on one-minute bars the same order waits less than a minute.

*4. A strategy that acts on what it saw inside the bar* (`acting_on_what_was_seen_inside_the_bar.py`). It reads the one-minute bars while its orders fill on coarser ones. Five minutes into each hour it buys where the last price it has seen is 0.05% or more above the hour's first price, and sells two hours after the hour started. On daily bars it does the same at noon, at 0.3%, and sells two sessions later. A second run buys where the price is below. What a purchase earns, set against the same purchase filled on the one-minute bars, in hundredths of a percent, for the 20 that trade the most:

| The purchase is handed | Hourly, after a rise (7,333 purchases) | Hourly, after a fall (7,176) | Daily, after a rise (2,108) | Daily, after a fall (1,848) |
|---|---|---|---|---|
| the bar's first price (all through the bar; a grace of 10 minutes or more; the first half) | +21.45 ±0.24 | −21.31 ±0.23 | +153.56 ±3.14 | −138.73 ±2.90 |
| the bar's last price | −2.32 ±0.88 | −1.01 ±0.91 | −7.31 ±2.70 | −5.29 ±2.88 |
| the next bar's first price | −2.42 ±0.88 | −1.12 ±0.91 | −13.14 ±4.73 | −1.82 ±4.68 |

A first price handed out late gives a strategy that follows a rise the price from before the rise: 1.5% too much for each purchase on daily bars. The other two groups give the same: +18.32 and +19.41 on hourly bars, +127.53 and +129.38 on daily bars.

*5. Orders that wait for a level* (`limit_and_stop_orders_under_each_rule.py`): a purchase with a limit below the last trade, and one with a stop above it, sent inside a bar at a second drawn by chance; valid until its session ends, or for three more sessions on daily bars. Set against the same order filled on the one-minute bars, the 20 that trade the most; "earns" is in hundredths of a percent for each order, a filled one valued at the last price of the time it was valid for:

| What the bar it comes in gives the order | Half-hour bars, limit 0.05% away (64,568 orders; the one-minute bars fill 90.0%) | Daily bars, limit 0.3% away (4,940; 89.1%) |
|---|---|---|
| nothing: the order waits for the next bar, as the rule has it | fills 78.2%; none that the one-minute bars do not fill; an order earns 0.56 ±0.20 less | fills 79.9%; none; 10.69 ±3.52 less |
| its last price only | fills 80.9%; none; 0.53 ±0.20 less | fills 81.6%; none; 7.39 ±2.97 less |
| all of itself up to 10 minutes in | fills 86.8%; 1.9% of them not filled by the one-minute bars; 2.85 ±0.16 more | fills 82.0%; 0.1%; 6.16 ±2.94 less |
| all of itself, whenever the order comes | fills 97.1%; 7.3% of them not filled by the one-minute bars; 15.32 ±0.19 more | fills 97.4%; 8.5%; 84.35 ±3.09 more |

**Real cases, one by one** (`cases_looked_at_one_by_one.py`). A count of differences does not say which design is right. So one real order of each kind is taken, on hourly bars, with the one-minute bars around it: the first of its kind in the year, for the security that trades the most (TSLA) and the one that trades the least (ERIE).

| | The order | What was traded | What each design hands it | Which is right |
|---|---|---|---|---|
| 1 | ERIE, 2023-01-03, at the broker at 13:00:00 as the hour starts. No trade from 12:55 to 13:10; the hour's first trade is in the minute from 13:10, at 245.05 | 245.05, ten minutes later | every design: 245.05. "Never a first price": 244.47, the hour's last, made at 13:49 | 245.05: the first trade made after the order. Written at 13:00:00, the bar's start, the fill is shown to a strategy asked at 13:05 at a price nobody has traded at yet; written when the price is known, at 13:11 |
| 2 | ERIE, 2023-01-04, 12:45:20. The hour's last trade was in the minute from 12:40, at 242.88. No trade until 13:07, then 242.01 | nothing for 27 minutes; then 0.36% lower | the bar's last price: 242.88, made 5 minutes before the order. The rule: 242.01, made 22 minutes after | 242.01 is a price the order could have had, for sure. 242.88 is the last price there was, and the price moves while nobody trades (below) |
| 3 | TSLA, 2023-01-03, 11:00:02, two seconds into an hour in which it fell 3.9%. The minute from 11:00: first 110.91, last 110.99 | 110.99 | the rule: 106.70; the bar's last price: 106.71, made 59 minutes later. A grace, or until known: 110.91, made in the order's own minute | The real fill was near 110.9. The rule is an hour late and 3.86% off: late, with nothing known early. The grace is near, and its trade most likely came before the order. On one-minute bars the same order gets 110.99 or 110.98 |
| 4 | TSLA, 2023-01-03, 10:20:17. The hour opened at 111.65 and had fallen to 110.41 by 10:19. The minute from 10:20: 110.38 to 110.96, last 110.86 | 110.86 | the rule: 110.91 (11:00); the bar's last price: 110.91 (10:59). The first price in the first half, or all through the bar: 111.65, made 20 minutes before the order | 110.91: 39 minutes late, 0.05% off. 111.65 is wrong: the market had left it by 1%, and a sale gets 0.7% more than anybody was paying |
| 5 | TSLA, 2023-01-03, 15:30:00, inside the session's last hour. The minute from 15:30 opens at 108.09 | 108.09 | the rule: the official close, 108.10. The next bar's first price, always: 109.58, the next morning. The bar's last price: 108.06 (15:59) | 108.10, made after the order and on its day. The next morning's price is a night later and 1.38% away |
| 6 | TSLA, 2023-01-03, 12:50:30: buy with a limit at 104.90, 0.2% under the last price. The hour's lowest price, 104.79, was made in the minute from 12:48; after the order the lowest is 104.93 | the limit is never reached again in the hour | all of the bar, whenever the order comes: filled at 104.90. Every other design: not filled in this bar | Not filled. The 104.79 was made two minutes before the order came |

| Design | 1. At the broker as the bar starts | 2. After the bar's last trade | 3. Just after the start | 4. Inside, trading goes on | 5. In the session's last bar | 6. A limit after the low |
|---|---|---|---|---|---|---|
| the first price made after the order | right | right | a bar late | right, late | right | right |
| the next bar's first price, always | right | right | a bar late | right, late | wrong: over the night | right |
| the bar's last price | right | the last price there was | a bar late | right, late | right | right |
| never a first price | wrong: a bar late | the last price there was | a bar late | right, late | right | right |
| a grace of 10 minutes or more; the first half | right | the last price there was | near; a trade from before the order | wrong: a price the market had left | right or wrong | wrong where the order comes inside the grace |
| the first price all through the bar | right | wrong | near; a trade from before the order | wrong | wrong | wrong |

**A price the market had left** (`a_price_the_market_had_left.py`). The bar's last price, where it was made before the order, reads nothing from after the order: it is the last price there was. Two questions decide whether the order could have had it.

*While a security does not trade, does its price stay where its last trade was?* A trade is made when a buyer and a seller meet. Between trades, those who wait to buy and to sell move their prices as the market moves. Every silence of the 20 securities that trade the least in 2023, a minute or more with no trade inside a session, 373,757 of them, with an order at a second drawn by chance inside it: the next trade lay from the last by 0.650 (±0.008) times SPY's move from the last trade to the order, and 0.706 (±0.005) times SPY's move from the order to the next trade.

| SPY's move from the security's last trade to the order | Silences | SPY moved, on average | The security's next trade against its last, on average |
|---|---|---|---|
| down 0.20% or more | 353 | −0.27% | −0.18% |
| down 0.05% to 0.20% | 11,342 | −0.08% | −0.05% |
| less than 0.05% | 349,100 | 0.00% | 0.00% |
| up 0.05% to 0.20% | 12,638 | +0.08% | +0.05% |
| up 0.20% or more | 324 | +0.27% | +0.21% |

The price follows the market while nobody trades it, so the last trade was no longer on offer when the order came, by about two thirds of the market's move since. The 20 from the middle have 25,446 silences, and in 25,407 of them SPY moves less than 0.05% before the order: too little to read the measure by.

*Can a strategy use it?* The error of the bar's last price is the market's move before the order, which a strategy can know; the error of the first price made after the order is the move after it, which no strategy can know when it sends the order. A strategy within PLAN D19 (it reads no security finer than its orders on it are filled on) reads SPY's one-minute bars and the security's own bars. Three quarters into each bar but the session's last, where SPY has moved by a threshold or more since the bar started, it buys if SPY rose and sells if it fell, and closes at the day's official close, the same under every design. The 20 that trade the least, in hundredths of a percent an order:

| Bars, and SPY's move it waits for | Orders | Where the bar's last price was made before the order | The bar's last price | On the one-minute bars | The first price made after the order |
|---|---|---|---|---|---|
| five minutes, 0.05% | 125,435 | 47.0% | +2.16 (±0.31) | +1.12 (±0.31) | +0.97 (±0.31) |
| half an hour, 0.10% | 25,922 | 4.7% | +3.75 (±0.64) | +3.65 (±0.65) | +3.13 (±0.64) |
| an hour, 0.15% | 10,520 | 1.1% | +5.75 (±0.94) | +6.56 (±0.97) | +5.26 (±0.93) |

On five-minute bars the bar's last price gives the strategy about one hundredth of a percent an order more than the one-minute bars: the price from before SPY's move, which the strategy knew of. Where bars are long against the silences it does not show. The first price made after the order gives a little less than the one-minute bars on every length: it never flatters. A strategy that reads the security's own one-minute bars while its orders fill on hourly bars, which D19 forbids, earns 0.29% an order with the bar's last price where that price was made before the order, against 0.11% on the one-minute bars (29 such orders of 472).

*Is the measure itself sound?* (`checks_of_the_stale_price_measure.py`.) The very same 125,435 orders on five-minute bars, each given a direction drawn by chance in place of SPY's: the bar's last price +0.64 (±0.31), the first price made after the order +0.60, the one-minute bars +0.61. With nothing known, no design gains, so the measure is not tilted; the gain of the bar's last price shows only where the direction follows SPY. One real order of the strategy: HII on 2023-01-03, the five-minute bar from 9:30, the order at 9:34:05. SPY was at 384.13 when HII last traded, in the minute from 9:30, at 229.68, and at 385.07 as the order came: +0.24%. The strategy buys. The bar's last price hands it 229.68, from before SPY's rise; HII's next trade, in the minute from 9:35, was at 229.81.

**What a strategy can still do while an order waits for its price** (`a_free_look_before_the_price.py`). Under the rule, every price an order gets is made after it, so nothing the strategy knows when it sends the order is in the price. But between the order and its price the strategy can still act on what it sees: cancel the order, or send the opposite order. In real life a market order is filled the moment it reaches the market, and nothing sent after it undoes it. The test: each hour from ten to two, at 5 minutes 20 seconds into the hour, buy one unit at the market; at 50 minutes 20 seconds, where SPY has moved 0.1% or more since, undo it; what is kept is sold at the day's official close. Hourly bars, 2023. Real life is stood in for by the one-minute bars, where a cancel of a filled order finds nothing and a sale is filled at 50 minutes 20 seconds. What undoing is worth to the strategy in the simulation and not in real life, in hundredths of a percent a purchase:

| Design, and how it undoes | Where SPY rose: the 20 that trade the most | the 20 that trade the least | Where SPY fell: the 20 that trade the most | the 20 that trade the least |
|---|---|---|---|---|
| the first price made after the order, undone by a cancel | −1.82 (±0.38) | −0.82 (±0.32) | +0.14 (±0.36) | **+1.68 (±0.31)** |
| the first price made after the order, undone by a sale | +0.05 (±0.09) | +0.42 (±0.09) | +0.25 (±0.09) | +0.16 (±0.08) |
| the bar's last price, undone by a sale | −0.04 (±0.09) | +0.06 (±0.08) | +0.26 (±0.09) | +0.14 (±0.07) |

23,636 purchases of the most traded and 24,880 of the least traded; 31.8% undone where SPY rose, 25.9% where it fell. The bar's last price cannot be undone by a cancel: the bar the order came in had started and keeps what it does.
- **A cancel in the wait is a way to cheat the rule.** The order waits for its price, so a cancel would stop it, where in real life it had already traded. Cancelling purchases of thinly traded securities after SPY fell gives 1.68 hundredths of a percent a purchase that real life does not: their prices follow the market late, and the cancel avoids the fall still to come in them. So no cancel acts before the order it cancels has met its first price (rule 14), as in real life.
- **An opposite order in the same wait** gives both designs 0.05 to 0.42 hundredths of a percent a purchase: both orders get one price, where in real life they trade at two. No rule of prices can split two orders that wait for one price; finer bars shrink it.

**The official close** (`when_the_official_close_is_made.py`). The price of the closing auction, where all who want to trade at the close meet as the session ends. The set states when each official close became known: the end of the busiest minute in the 30 minutes from the session's end whose range holds it. Of 761,744 daily bars, 761,739 state it: 0 before the session's end, 1 in its last minute, 644,788 (84.6%) a minute after, 111,441 (14.6%) 2 to 5 minutes after, 5,509 (0.7%) 6 to 30 minutes after. So a trade at the official close was made as the session ended, after every order of the session. The 5 that state none are days with no closing auction: Tiffany's last day (2021-01-07), Silicon Valley Bank (2023-03-10) and Signature Bank (2023-03-13) halted, Biogen on 2023-06-09, Hess's last day (2025-07-18). There the official close may be an old trade, and an order gets the next session's first price. The closing auction is no regular bar's trade: in the one-minute bars it falls in the minute from 16:00, so the regular session's last hourly bar ends with a trade of 15:59, and the official close is a price of its own. On daily bars the day's last price is the official close itself.

**So.**
- A bar's first price goes only to an order the broker had by the bar's start. Handed out later, it is a price the market had left (case 4), fills orders the price never reached (case 6), and gives a strategy 0.2% to 1.5% a trade it could not have had.
- An order that comes inside a bar gets the first price made after it. That price is never one the market had left, and nothing a strategy knows can tilt it; a cancel cannot stop the order before it.
- The cost is being late on coarse bars (case 3). A run whose orders come inside bars fills on the finest bars its dataset has.

On the whole set (`engine_instant_by_instant/which_price_inside_a_bar.py`): a minute's last price lies 0.02% from the next minute's first at the middle, a day's last price 0.45% from the next day's first.

**The broker told an order's first bars, or the moment it arrived** (`engine_instant_by_instant/orders_between_the_price_points.py`): the same fills and decisions in 300 of 300, for every rule and delay tried. So it is told the bars, and holds no moment inside one.

**Must a strategy decide only at the instants the data has?** (the same script) Each decision moved to the next instant something becomes known: 2,114 of 4,070 decisions had to move, and the trades are others in 264 of 300 cases. So a strategy decides at any moment.

**One delay or two** (`engine_instant_by_instant/one_delay_or_two.py`). An order 20 seconds on its way and its fill reported 20 seconds late, against one delay of 40 seconds: the same trades in 44 of 300 cases. Against one delay of 20 seconds and the fill reported at once: 295 of 300. The delay of an order decides which price it gets; the report's own delay changes little, and is not built.

## Never a price already shown

`engine_instant_by_instant/inside_one_instant.py`. On the real set, 30 securities over 1,316 days: each day at 16:15 the account goes, in equal parts, into the five securities that moved most on the day just shown.

| The account, from 1,000,000 | The five that rose most | The five that fell most | Fills at a price already shown |
|---|---|---|---|
| an order goes to the next price made, the next day's first | 1,459,184 | 1,142,577 | 0 of 15,381 |
| filled at once at the last price just shown | 1,046,033 | 1,433,613 | every fill |
| filled at once at the first price of the day just shown | 320,225,405,694,663,872 | 0 | every fill |

Every fill of every run is counted against it. A closing order counts as decided when its order was: a closing order already beyond its level as its position is taken fills there and then, by the product's rule, and is no such fill.

**Asked again inside the instant, after its order has filled?** On real known times nothing fills after the answer, so there is nothing to ask again about: 300 of 300 the same. On tables whose first price is known as the bar starts, asked again, 485 of 5,643 fills come at a price the strategy had been shown through its first fill. So it is asked once.

## What cannot be paid

`engine_instant_by_instant/what_cannot_be_paid.py`, `engine_on_one_clock/when_cash_is_short_by_the_minute.py`.

**By hand.** The account holds 9 units of one security and 100 of cash. At ten it sells the 9 and buys 9 of another, both at 100. The one sold has no bar until the minute from 10:04, known at 10:05.

| What a purchase does that the cash cannot pay | On that case | In 300 cases |
|---|---|---|
| the rest waits | 1 unit at 10:01; the sale at 10:05; the other 8 at 10:05, with the sale's money | 17,769 units bought |
| the rest is dropped, as the product does now | 1 unit at 10:01; the other 8 never | 15,998 units; other trades in 257 cases |
| the whole order waits | 9 at 10:05 | 15,103 units |
| refused | none | 13,482 units |

**A fraction.** Where units come in fractions and a part of a fraction is bought, each leftover of a rounding is cash again and buys a still smaller part, without end. Bought in one piece or not at all, nothing is left over, and no smallest sum that can trade is needed. With that rule in the test engine and in the engine in parts, every build still gives what the test engine gives.

**On the real set** (`engine_instant_by_instant/on_the_real_set.py`): equal weights in 30 securities over 1,316 days, fully invested. The account ends at 1,602,267.59 with the rest dropped, 1,602,414.78 with the rest waiting, 1,602,674.03 with the whole order waiting, and 1,602,803.52 with the order refused: 0.03% from the lowest to the highest, over five years.

## Inside one price

`engine_instant_by_instant/what_cannot_be_paid.py`, `inside_one_instant.py`; cases with the cash short.

| The order of the checks at one instant | Other trades than the first line, in 300 cases | With one round only |
|---|---|---|
| a bar's first prices, then its last; at each, sales first, then purchases as placed | | 24 cases differ |
| every price of the instant together, sales first | 216 | the same 216 |
| every order as it was placed | 225 | 252 |
| purchases first | 223 | 256 |

- *Why first prices before last prices.* A purchase is made at the first price of its minute, 100, and a sale at the last price of its own minute; both become known at the same instant. Taken together, the sale goes first and pays for all 9 units at 100: with money that came in later in the minute than the price it buys at. Taken in the bars' order, 1 unit is bought at 100 and the other 8 at the minute's last price.
- *Again until nothing trades.* A chain of six orders in one instant, each purchase paid by the sale before it: all six trade, in 3 to 5 rounds; with one round, four, three or one of them. One round is another assumption, not an error: the freed money is then usable at the next price.

| The cash of a sale can pay for a purchase | In 300 cases | 30 securities by the day, fully invested |
|---|---|---|
| at once | 17,769 units bought | 1,602,414.78 |
| not at the price the sale was made at | other trades in 237 cases | 1,592,597.60 |
| not in the sale's own bar | 247 | 1,594,410.06 |
| from the next instant | 247 | 1,592,597.60 |

## Lots, and the closing orders of a position

**Which units a closing order sells** (`engine_instant_by_instant/closing_an_order.py`). Order 1 buys with a stop-loss; order 2 sells those units; order 3 buys again; the price falls.

| | On that case | In 300 cases |
|---|---|---|
| one holding for each security | order 1's stop-loss sells the units order 3 bought | 99 of 1,520 closing orders sold units another order had bought; 123 found nothing to sell |
| a sale can name the order it closes | right only where it names one | 67 closing orders; 65 found nothing |
| each purchase a lot of its own | order 3's units are not touched | none, and none |

**The product's rule, or each closing order one more waiting order** (`engine_instant_by_instant/where_the_exits_part.py`). 300 cases, 2,282 purchases with a stop-loss and a take-profit; the two give other fills for 30.

| Orders | What happened | Which is right |
|---|---|---|
| 20 | The position was taken at a limit, inside a minute, and the price went on down through the stop-loss in that same minute. The product closes it there; as a waiting order the closing order comes a minute or more later, or never where the data ends | **The product.** Buy 6 with a limit at 105.39, stop-loss 105.38. The minute opens at 105.55 and its lowest price is 105.30. Coming down from 105.55 the price was at 105.39 before it was at 105.38, so the stop-loss was reached after the purchase |
| 6 | One closing order was reached while another order's sale had left nothing to sell. The product ends both closing orders there; as waiting orders only that one ends, and the other later sells units another order bought | **The product.** Once one of the two is reached both are over |
| 1 | A cancel named the order while it waited, and came too late to stop the purchase. The product then cancels the closing orders | **Neither:** the cancel is void and the closing orders stay (rule 14 of the plan) |
| 1 | Two sales at one price, units for one of them, served in another order | lots end the case |
| 2 | Other cash or other units, from an earlier one of these in the same case | |

**Each order ends once** (`engine_instant_by_instant/each_order_ends_once.py`): 4,654 orders and about 4,200 closing orders, each ended in exactly one way.

## Splits

- **The set:** 53 splits. In 0 of them is a bar from before the split known only after it takes effect: a one-minute bar is known as it ends, and a day's prices before the next day starts.
- **What brokers do** with orders that are waiting as a split takes effect. Interactive Brokers cancels orders that stay in force at a split and at a reverse split alike ([its page](https://www.interactivebrokers.com/support/faq/content/68621616)); so does Webull. The US rule for brokers, [FINRA Rule 5330](https://finra.org/rules-guidance/rulebooks/finra-rules/5330), asks that a waiting purchase and a waiting stop to sell be adjusted at a split into more shares, leaves a waiting sale with a limit and a stop to buy as they are, and asks that every waiting order be cancelled at a reverse split; Schwab and Fidelity describe adjusting, on the pages found.
- **By hand** (`stages_3_and_4_several_ways/cases_by_hand.py`): a purchase with a limit at 99.50 waits as its security splits two for one and trades at 50. Left as it was, it would buy the new shares at 50. It is cancelled. The same for a stop-loss at 95 on shares held.

## A weight turned into orders

`stages_3_and_4_several_ways/strategy/orders/the_sum_at_the_market.py`. The broker takes orders and nothing else. A strategy's own part turns the part of the account it wants in a security into a market order for a sum: the part wanted of the account's worth, less what is held, less what its own waiting orders still have on their way. With that part and the engine handed orders only, the three runs of "Against the product on the real set" give the product's fills, and SPY held at one, two and minus one times the account gives a plain loop's fills.

## The engine in parts

`stages_3_and_4_several_ways/how_large_and_how_fast.py`.

| Part | File | Lines of code | Built two ways |
|---|---|---|---|
| the clock of a table | `engine/table_clock.py` | 55 | slots of one length; slots listed, as a calendar's sessions |
| the bars and the run's clock | `engine/held_bars.py` | 195 | every price sorted before the run; merged from each security as the run goes |
| the waiting orders | `engine/waiting_orders.py` | 105 | one list; a list for each security |
| the price an order gets | `engine/price_an_order_gets.py` | 24 | |
| the account | `engine/account.py` | 70 | three limits; one test |
| the broker | `engine/broker.py` | 322 | |
| the loop | `engine/run.py` | 122 | the engine asks the strategy; the run is asked for its next question from outside |

One place in the engine and on the strategy's side together calls the function that moves the clock.

On 56,849 real one-minute bars of 30 securities, with 60 questions and 90 orders left waiting: each way of each part gives the same 824 fills, in 2.1 to 2.4 s. Merged, the bars take 18.1 MB against 38.9 MB sorted. Kept by security, the orders save no check: 1,039,405 either way. With 900 orders left waiting: 10.7 s and 10,264,900 checks.

## Against the product on the real set

`stages_3_and_4_several_ways/the_chain_against_today_s_product.py`. The strategy is a file; the runner serves it its rows by the run's clock; its own part turns what it wants to hold into orders; the engine in parts fills them. The product runs the same strategy as code.

| Strategy | The product | The chain, in each of six builds |
|---|---|---|
| SPY above the average of its last 200 closes, 1,316 questions, units in fractions, dividends | 56 fills; 10,000 becomes 15,267.87 | the very same 56 fills, units and prices to the last digit; 15,267.87. Each fill written 60 seconds later: when its price became known |
| SPY above its 30-minute average, each minute of March 2021, 8,970 questions | 850 fills; 10,111.95 | the very same 850 fills; 10,111.95; each 60 seconds later |
| equal parts of 30 securities, stated every fifth session, whole units, 1,000,000 (two builds) | 7,151 fills; 1,727,916.69 | with each table stated as the product takes it: the very same 7,151 fills, moments too; 1,727,916.69 |

With each price taken when it is known, and what cannot be paid dropped: the same 7,151 orders give other fills, the cash is short 192 times against 185, and the account ends at 1,727,638.36, 0.016% lower: a sale whose first trade came later that morning cannot pay for a purchase made before it. With what cannot be paid left waiting: 7,363 fills and 1,728,068.64.

## The account held to one test

`stages_3_and_4_several_ways/the_account_held_to_one_test.py`; step 3 of the plan.
- By hand: with 25% required, 1,000 of its own money holding 3,000 may spend 1,000 more. Under the US rules 10,000 may buy 20,000, or sell 200 units short at 100. Under the least of 2,000 it borrows nothing and sells nothing short. At 100% and no short selling it gives the cash to the last digit.
- A build with this account gives what the test engine gives, in every case of "The engines the tests use".
- SPY held at one, two and minus one times the account, stated again each session, against a plain loop of twenty lines: the very same 22, 1,315 and 1,315 fills; 10,000 becomes 18,981.89, 31,032.19 and 4,545.36 in both. The cash goes down to −35,434 and the units to −27.2. No interest, borrow fee or forced sale is in it.

## A strategy's side in Python or Rust

`a_strategy_s_side_in_python_or_rust/`, on the product as it is. Each strategy is run three ways, each giving the very same eleven tables to the last digit, and A the same answers in every repeat:
- **A**: the strategy in Python, asked by the core at each of its moments, reading through today's Context;
- **A0**: A's answers, recorded, handed back by Python at the same moments: what asking Python costs, with no work;
- **B**: the same answers handed to the core beforehand, so no Python is asked at any moment. A − B is the most a strategy's side in Rust could save.

Middle of five runs (three for the third), on this PC plugged in:

| | SPY by the day, 2021-2025 | SPY by the minute, 2023 | the 20 best of the members by their 20-day return, daily, 2023-2025 | learns: a least-squares fit each month, 30 securities, 2023-2025 | runs 9 backtests of its own each month on SPY, 2023-2025 |
|---|---|---|---|---|---|
| decisions; fills | 1,255; 42 | 97,140; 10,081 | 752; 18,167 | 752; 4,483 | 752; 15 |
| A | 0.639 s | 16.018 s | 29.479 s | 11.124 s | 2.133 s |
| A0 | 0.049 s | 2.331 s | 0.568 s | 0.080 s | 0.036 s |
| B | 0.018 s | 0.128 s | 0.503 s | 0.067 s | 0.017 s |
| the strategy's Python, share of A | 86.9% | 74.1% | 97.3% | 98.7% | 96.7% |
| of it, rows read through today's Context, a decision | 428.5 µs | 110.0 µs | 36,755 µs | 7,358 µs | 627 µs |
| features computed | 11.2 µs | 10.1 µs | 1,139 µs | 7,124 µs | 62.8 µs |
| learning, or the backtests of its own | | | | 26.7 µs | 2,025 µs |
| deciding | 0.4 µs | 0.3 µs | 225 µs | 51.5 µs | 0.8 µs |
| the product's Python around the strategy, a decision | 42.7 µs | 33.8 µs | 237 µs | 96.2 µs | 52.9 µs |

- The engine in Rust is small: B's time in the core is 0.001 to 0.093 s; the 324 inner runs of the fifth take 0.117 s in all.
- Deciding is at most 0.6% of a run, and turning a decision into orders in Python at most 0.8% (4.0 µs a decision by the day; 18,498 orders at 5.9 µs each in the third). These are the parts PLAN D59 puts in Rust.
- Reading rows through today's Context is the largest part: 22% to 94% of a run. Loaded once and cut at each moment, as step 5 builds it, the minute strategy ran in 3.607 s against 16.018 s, with the same answers; its rows fell from 110.0 to 2.0 µs a decision.
- Features cost what they are written to cost: the learner's three returns took 7,124 µs a decision with a Polars filter for each security, 1,770 µs from one table by the day.
- What then leads is the product's Python around the strategy at each moment: 22.8 µs a decision, 61% of the minute strategy's run once its rows are loaded once. It builds the account over every declared security at every moment: 18 to 34 µs a decision for one security, 107 to 237 µs for 609.
- Crossing from the core into Python and back: about 4.3 µs a decision. It stays while features are Python, in either design.

## The kinds of test

`stages_3_and_4_several_ways/which_test_sees_which_fault.py`. Thirteen builds, each with one fault planted. A cell: the cases the build failed, of the cases of that kind. The first line is the sound build: a kind of test that fails it is itself wrong.

| The fault planted | The same as the reference, of 240 | Two worlds, of 80 | Two sets alike in every bar that had started, of 80 | Counts on every run, of 240 | Cases by hand, of 21 | The same run, changed, of 240 |
|---|---|---|---|---|---|---|
| none | 0 | 0 | 0 | 0 | 0 | 0 |
| *Something is used before it is known* | | | | | | |
| a first price taken as known as its bar starts | 160 | 65 | 0 | 110 | 12 | 0 |
| an empty slot taken as known to be empty at once | 113 | 16 | 0 | 0 | 1 | 0 |
| an order can fill at a price its decision was shown | 121 | 0 | 0 | 90 | 5 | 0 |
| a holding valued at a price not known yet | 87 | 6 | 0 | 0 | 0 | 0 |
| a fill written at the moment its bar starts | 240 | 53 | 0 | 225 | 18 | 0 |
| *A rule is broken, with nothing used early* | | | | | | |
| the checks of an instant made once | 22 | 0 | 0 | 0 | 1 | 0 |
| purchases checked before sales | 123 | 0 | 0 | 0 | 1 | 0 |
| the rest of a purchase dropped where it should wait | 178 | 0 | 0 | 0 | 2 | 0 |
| a cancel acts from when it was decided | 4 | 0 | 0 | 0 | 1 | 0 |
| the other closing order left waiting when one fills | 218 | 0 | 0 | 0 | 1 | 0 |
| a dividend paid twice | 87 | 0 | 0 | 87 | 1 | 0 |
| a limit filled where the bar only touches it | 90 | 0 | 0 | 0 | 1 | 0 |
| orders gone through security by security | 228 | 0 | 0 | 0 | 0 | 81 |
| **faults seen, of 13** | **13** | **4** | **0** | **4** | **11** | **1** |

- The kind the product's tests are today sees none of the thirteen. It keeps whole every bar that had started, known or not, so it cannot see anything used early inside one.
- Two worlds sees what is used before it is known, and only that. An order filled at a price its decision was shown is not seen by it: that price was known, the trade was only impossible. The count on every fill sees that one.
- The same as the reference sees every fault, and nothing the reference shares. The reference's weights and its closing orders stood through tens of thousands of equal runs before they were set beside the product.
- A case by hand sees the rule it states, and no other.

## What a strategy is served

- **The Context as it is, checked from outside** (`engine_instant_by_instant/the_context_at_scale.py`): 3,000 of 3,000 reads of daily bars give exactly what the set's rule gives, 21,248,455 values, none before it was known; 300 of 300 reads of one-minute bars.
- **A wrong time, and a way back to the table** (`stages_3_and_4_several_ways/a_wrong_moment_on_the_strategy_s_side.py`), on SPY above its 200-day average:

| What is planted | Answers changed, of 1,316 | Seen by the engine's own counts | Two worlds apart, of 11 pairs |
|---|---|---|---|
| nothing | 0 | | 0 |
| the rows are served by a time the asker names, and it is a day late | 32 | no | 4 |
| a feature builder reaches one row past what it was handed; cuts of the table are handed | 41 | no | 4 |
| the same feature builder, handed copies | 0 | | 0 |

Where the rows are served by the run's clock, no read names a time and the first cannot be planted. The two worlds looked only at the strategy's yes or no; they should look at the numbers a feature builder gives.

## Cases worked out by hand

`stages_3_and_4_several_ways/cases_by_hand.py`: small runs whose fills are written down, with why, before they are run, each stating one rule. Both builds they are run on give every one of them (`the_cases_by_hand.py`). The three marked * hold the bar's last price for an order that comes inside a bar, and are written again with the reference's change to rule 3; the two marked + are written with it.

| The rule it states |
|---|
| what cannot be paid waits, and a sale pays for it at once |
| which price an order gets, by when the broker has it * |
| an order that reaches the broker two seconds into a bar gets the next bar's first price * |
| an order the broker has by a bar's start can use the whole bar; one that comes inside it, nothing of that bar * |
| an order that comes inside the session's last bar gets the day's official close; on a day with none, the next session's first price + |
| a cancel that reaches the broker before the order it cancels has met its first price does not stop it + |
| a limit fills at its own price, a stop at the first price that jumps over it |
| a limit that is only touched does not fill |
| of a stop-loss and a take-profit one fills, and the other is over |
| a cancel that reaches the broker inside a bar leaves that bar what it does |
| a cancel that reaches the broker as a bar starts ends the order before that bar |
| a cancel acts from the moment it reaches the broker, not from the moment it was decided |
| a cancel that comes too late is void, and the purchase keeps its closing orders |
| an order for a fraction of a unit is refused where the broker trades whole units |
| where fractions are on, a quantity with a fraction is bought in one piece or waits; a whole number is bought unit by unit |
| an order that waits as its security splits is cancelled |
| the closing orders of shares held are cancelled as their security splits |
| a dividend is paid in cash for each unit held as it takes effect |
| a sale short of units waits inside the instant for a purchase of its security |
| the checks of one price are made again until nothing more trades |
| at one price, sales are checked before purchases |
| a bar takes effect only once every slot before it holds a known bar or is known to be empty |
| a sum of money is worked out from the account as it is known (a weight turned into an order) |
