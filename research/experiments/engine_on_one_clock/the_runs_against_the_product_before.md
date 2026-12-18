# The runs of step 0.1 against the product before it

Made with `the_three_runs_on_either_product.py`, `the_two_pinned_runs_on_either_product.py` and `runs_of_both_products_side_by_side.py`, in this folder. The product before is the copy in `research/experiments/the_product_before_step_0_1/`. The fills and the worths of the first two sections are those of slice 1, of 2026-12-09; what the first part of slice 2 moved has a section of its own. The times are of 2026-12-10, the best of three, on this PC, both products run one after the other.

## The three runs

| Run | Before | Now |
|---|---|---|
| SPY above its 200-day average | 56 fills; 10,000 becomes 15,267.87; 0.052 s | 88 fills; 15,268.33; 0.039 s |
| SPY above its 30-minute average, March 2021 | 850 fills; 10,111.95; 0.247 s | 1,270 fills; 10,111.84; 0.147 s |
| Equal parts of 30 securities, every fifth session | 7,151 fills; 1,727,916.69; 0.074 s | 9,862 fills; 1,727,877.97; 0.256 s |

The product now takes orders only; each run states its weights, and names market orders for weights to turn them into orders, in thousandths for the SPY runs and in whole units for equal parts. What each difference comes from:
- **A weight is sized in units at the price shown, not as a sum at the price filled.** Before, a weight of one was a purchase of all the cash at the price it filled at. Now it is the units closest to the account's worth at the price shown, and they fill at another price. SPY by the day: on 2021-01-05 at 16:15 the close shown is 371.33, so 10,000 / 371.33 = 26.930 units are ordered; they fill at the next open, 369.71, and leave 43.71 of cash. Before, the 10,000 bought 27.048227 at 369.71.
- **The next decision weighs the weight against what is held then.** On 2021-01-06 the cash left, 0.117 of a unit at 373.55, is bought; it fills at 376.10 and takes the 0.116 the cash pays. Such purchases make most of the 32 fills more by the day and the 420 more by the minute. Nothing is carried over: where the difference is under half a step, nothing is sent, so no order is sent for cash a step cannot buy: none by the day, against 980 with a sum for the sum missing.
- **A purchase short of cash at its fill price takes what the cash pays.** Its units were sized at the price shown; filled at a higher one, the cash pays fewer, and one step more than the cash pays trades nothing: 48 such orders by the minute.
- **A close states units at the price shown, the closest amount its lot trades in.** Equal parts: the first difference is ABC's sale on 2021-01-12. Both products show the same account the evening before: 344 ABC, worth 36,928.40 at 107.35, against 34,779.39 wanted, so 2,149.01 too much, 20.02 units: 20 are closed. Before, a sale of 2,149.01 in money filled at the open, 107.49, and sold 19.99 units, rounded down to 19. Every later difference follows from these.
- **A close of several lots is a fill for each.** Closing units that span lots makes one fill per lot.
- **No order under half a step.** Before, a sale for a sum under a unit's price was sent, and traded nothing: 769 such orders then; now 8 trade nothing, purchases whose fill price outran the cash.

## The two pinned runs

| Run | Before | Now |
|---|---|---|
| Daily brackets on a hundred shares | 262,738 fills; ends at 100,667,723.10; 1.142 s | the same 262,738 fills, each on the same day with the same units and price; 100,667,722.96; 1.007 s |
| Orders on ten shares every half hour of May 2022, by the minute | 10,797 fills; 50,241,692.52; 0.151 s | the same 10,797 fills; 50,241,692.52; 0.235 s |

- **Every order and every lot's closing orders end once, in `endings`.** Daily, 262 now end with nothing traded, all of them lots' closing orders: 21 cancelled as their security's units changed, and 241 still waiting as the data ends. Before, none was listed. By the minute: 383 lapsed and 706 still waiting, the 1,089 listed before, and 8 lots' closing orders still waiting.
- **Units handed out are rounded down to a thousandth.** The daily run's worth is 0.15 lower from 2026-02-10. That morning BDX hands out 0.135343 of a WAT share for each share held, and the WAT held is now short of the exact number by less than a thousandth.
- **A valuing is written as its official price becomes known**, not at the bar's start, so the fingerprints change. Pinned again: `d025a2a3a7fea24a` (262,738, 469, 262) and `60e6fbc9edbb56eb` (10,797, 14, 1,097).

## Each price counted from the moment its table states it known

The first part of slice 2, set against the same five runs as they were just before it (2026-12-10). The pinned results are pinned again: `fd0b3497182bb22b` and `edddf2c3719aafb6`.

| Run | Its trades | What moved |
|---|---|---|
| SPY above its 200-day average | the very same 88 | each written 60 seconds later: a day's first price is known at 9:31 |
| SPY above its 30-minute average | the very same 1,270 | each written 60 seconds later: a minute's first price is known as the minute ends |
| Orders on ten shares by the minute | the very same 10,797 | the 735 at a first price written 60 seconds later |
| Daily brackets on a hundred shares | the very same 262,738, on the same days | written in the order their prices are known; a day's earlier valuings differ, its last does not, but on two days |
| Equal parts of 30 securities | 9,856 against 9,862 | a sale known later no longer pays for a purchase known earlier |

- **The daily brackets.** A fill at a day's first price is written at 9:31 (148,551 of them) or later, and one at its other prices as that day's close is known: 16:01 (98,958), 16:03, 16:04, 16:05. The account is valued as each official close becomes known, several times a day, so a valuing of 16:01 no longer holds a sale whose price is known at 16:04. At the last valuing of each day cash and worth are the same, but on two days: CBOE on 2023-06-05 and Biogen on 2023-06-09, where the set states no moment for a price, so the fill counts from the end of the day's hours, after that day's last valuing.
- **Equal parts.** The first 150 fills are the same. On 2021-02-10 the first prices of 27 of the 28 securities traded are known at 9:31, and Abbott's at 9:33. Before, all 28 were taken at 9:30:00, and the sale of 2 Abbott at 125.79 helped pay for 8 Applied Materials at 106.94. Now the purchases come at 9:31 with that sale still to come: the cash pays 7, and the eighth is dropped, as what cannot be paid still is. It ends at 1,727,432.48 against 1,727,877.97.
- **The times did not move:** 0.038, 0.142, 0.253, 1.013 and 0.219 seconds for the five runs, within the 5% a time varies by from the measure below.
- **A fault the run's own safeguard found on the way.** A lot's closing orders were stamped with the moment their purchase was written, 9:31, in place of the moment its trade was made, 9:30. A stop-loss already beyond its level as the lot is taken then looked filled at a first price the broker had not had the order for, and the daily brackets stopped at their first such fill. A lot is now taken as its trade is made.

## The first price made after the order

The second part of slice 2, set against the same five runs as they were just before it (2026-12-10). An order that reaches the broker inside a bar had been given that bar's last price. It now gets nothing of that bar: the first price of the next bar there is, or, where its session ends first, the day's official close.

**How it is built.** As an order reaches the broker it is told two numbers: the first bar of its security that starts then or after, and the first official close made after then. It meets every price of those bars, and every one of those closes where it takes part in the closing auction (below). The close is shown to the broker as its session in one bar, known by its last price alone, so the rules on a session type, on an expiry and on a fill's moment need nothing of their own for it.

**Three ways were weighed** for which orders the close fills:
- *By the slot the order comes in:* the close goes to an order that comes inside the session's last slot. It needs the slot of any moment worked out, and leaves two holes: an order that comes at 15:50:30 for a security that does not trade again before the close waits until the next morning, though the closing auction came first; and so does one that comes exactly as an empty last slot starts.
- *Only an order still waiting for its first price:* the plan's first rule, built first. A limit that waited since the morning took no part in the auction.
- *Every order that takes part in the auction,* the one built, at the owner's word: at an exchange a limit waits in the book, and the closing auction fills it where the close goes through its level, whenever it came. It needs no state, where the second needed one: whether the order had met a price.

**What moved.**

| Run | Before | Now |
|---|---|---|
| SPY above its 200-day average | 88 fills | the very same fills, valuings and endings |
| SPY above its 30-minute average | 1,270 fills | the very same |
| Equal parts of 30 securities | 9,856 fills | the very same |
| Daily brackets on a hundred shares | 262,738 fills | the very same; pinned result unchanged, `fd0b3497182bb22b` |
| Orders on ten shares by the minute | 10,797 fills; 1,097 orders that traded nothing | 10,796 fills; 1,098; pinned again, `847ca3c5f1fe9721` |

The first four decide as a bar ends or between sessions, so none of their orders reaches the broker inside a bar. The run by the minute decides on the half hour with one second of latency, so each of its 7,560 orders reaches the broker one second into a minute. Each of its differences is one of four:
- **Its 2,520 purchases at the market.** 2,514 had the last price of the minute they came in, counted from that minute's end; they now have the first price of the next minute that has a bar (the very next for all but 3), counted a minute later. The other 6 came in a minute with no bar and fill as before.
- **Five of those purchases buy another number of whole units** for their 5,000 at the other price, and the closing orders of those five sell that number, at the same moment and price as before.
- **131 limits to buy 0.2% below the last price** had filled at the last price of the minute they came in, where it was at their level or beyond. They now fill later: 10 at their own price in a minute that reaches it, 121 at the first price of a minute that opens beyond it.
- **One such limit now lapses.** Alphabet, 2022-05-03, decided at 12:30 with the last price at 2,339.90: a limit at 2,335.22. The minute from 12:30 ended at 2,334.43, where it had filled. It gets nothing of that minute now, and the rest of the session goes no lower than 2,337.57.

The other 8,140 fills are the very same in moment, units, price and fee. The run ends at 50,241,799.52. It still has 14 bars that could not tell, no fill against the time rule and no valuing that does not balance.

**A finding on the way.** A run can be valued on bars shorter than a session, as one test is, on hours. The last price of the hour from 15:00 is made by 16:00, as the session ends, and is no closing auction: it is the hour's last trade, which may have come before an order of that hour did. The clock takes an official price as an official close only where its bar is the whole session, so the core is now handed the start of each official price's bar.

**Under a profile that fills after hours,** bars that start as the session ends do not wait for the official close to be known. On a day whose close is published later than 16:01, an order that came inside the session's last minute meets the first price of the minute from 16:00 first, and gets it. Under the first profile nothing fills after hours, and it cannot happen.

**Broken on purpose, each break alone, and each caught:** an order meeting the bar it came inside of; an official close given to an order that came after it was made, or to one that had met a price; the closing orders of a lot bought at a close started a bar late; the first bar and the first close told one off, as an order comes exactly at a start or at a close; any bar's last price at the session's end taken as an official close; the close handed out before a bar made before it, before the deadline of an empty last slot, or ahead of the other prices made by then; and the time rule letting a fill pass in a bar its order came inside of, or at a close made as its order came.

**The times did not move:** 0.037, 0.136, 0.26, 1.03 and 0.214 seconds for the five runs, the fifth a tenth less than before, as it fills a minute later and checks no order against the minute it came in.

## The closing auction

Set against the same five runs as they were after the first price made after the order (2026-12-10).

**Which orders take part.** At a US exchange the closing auction fills the orders in its book: limits, and orders at the market. A stop is in no book: as a rule the broker holds it, and sends it once a trade reaches its price, so the auction cannot fill it. So in the engine every waiting order at the market or with a limit meets each closing auction made after it reached the broker. A stop does not, and only the trades of a bar set it off. Of a lot's closing orders, the take-profit, a limit, takes part, and the stop-loss, a stop, does not. The core tells them apart by what the order type itself states, whether it waits behind the orders already at its price, never by its name.

**The after-hours case was wrong.** Under a profile that fills after hours, the minute from 16:00 was handed out as soon as it was published, at 16:01, while the closing auction it comes after was published as late as 16:30. An order still waiting as the session ended then met the first price after the session before the auction, and got it. Trades are made in time order, and the auction comes first (§8.5 of the plan), so this broke the plan's own rule, the more so once every waiting order takes part. On the refined set it touches 116,950 of the 761,744 daily bars, whose close is published two to thirty minutes after the session.

**How it is built.** The clock now holds each security's prices as one line in the order they were made: each bar's first price, then its other prices, and the official close each session ends with, between the other prices of a bar that ends then and the first price of a bar that starts then. Each waits for the one before it. The close's deadline is that of the table of the days, for the refined set the end of the day's hours: a session with no closing auction is known to have none only then, and the bars after it wait until then. The closing auctions reach the core as their own table, apart from the prices the account is valued at: the closes whose moment the table of the days states. The five days the set states no such moment, Biogen's of 2023-06-09 among them, were halted days with no auction: they value the account, and no order fills at them. The code that worked out, for each official price, whether its bar was a whole session goes: the table of the days is the one the account is valued on, by the plan.

**What the drawn worlds found.** The clock's test against a plain walk over every minute, on 2,000 worlds drawn by chance, was given a session that ends at 10:30 with a closing auction for each security, held or not, on time or late. It found two faults on the way. A late price was listed when the clock's line came to it, which a close's deadline, stated by another table, can hold back past the moment it was published: every late price is now listed as it is published, worked out once as the clock is made. And the walk itself let the moment by which everything is settled go back when a late minute's deadline came before a missing close's. Both are fixed.

**What moved.**

| Run | Before | Now |
|---|---|---|
| SPY above its 200-day average | 88 fills | the very same fills, valuings and endings |
| SPY above its 30-minute average | 1,270 fills | the very same |
| Equal parts of 30 securities | 9,856 fills | the very same |
| Daily brackets on a hundred shares | 262,738 fills | the very same; pinned result unchanged, `fd0b3497182bb22b` |
| Orders on ten shares by the minute | 10,796 fills; 1,098 orders that traded nothing | the very same fills, valuings and endings, 10 of them listed later; pinned again, `62ae483520df96eb` |

No fill moves. On the real minute bars, a limit that a close goes through has, each time, been reached by an earlier minute. None of the 384 day limits that lapse in the run by the minute has a close through its level. The ten endings listed later are lapses of day limits. A day limit lapses at the first minute after the session, and that minute now waits for its security's closing auction. These ten are of days whose close is published three, four, thirteen or fourteen minutes after the session.

**Broken on purpose, each break alone, and each caught:** a stop taking part in the auction; an order at the market taking none; every order meeting every close, whenever it came; closing orders never meeting a close; the bars after a close not waiting for it; a close put in line after a first price made as it is; a session with no auction holding nothing back; a close not waiting for the deadline of an empty last minute; a late close not listed, or handed out all the same; the time rule letting a closing order fill at a close made before its lot was taken; the run stopping a take-profit that fills at the very close its lot was bought at; and a close whose moment its table does not state taken as an auction. One more break, closing orders meeting a close made before their lot was taken, could not be caught: the clock hands prices out in the order made, so that case cannot arise, and the check that stopped it is gone. The time rule still checks every closing order's fill on its own.

**The times:** 0.038, 0.137, 0.271, 1.113 and 0.226 seconds for the five runs, best of three. The daily replay takes about a tenth of a second more than before: each of its 100 securities' lines now holds a closing auction for every day. It stays below the 1.142 seconds of the product before step 0.1.

## The cancel, and the lapse at an expiry

Set against the same five runs as they were after the closing auction (2026-12-11).

**What a cancel does now.** Hourly bars, each due by the end of the hour after it. A limit to buy at 98.50 waits; the hour from ten goes no lower than 99, the hour from eleven has no bar, and the hour from twelve opens at 98. A cancel reaches the broker at 11:30. Until noon a bar of the hour from eleven could still come and fill the limit, so the cancel acts at noon, and ends the order before the hour from twelve's first price, which would have filled it. Before, the cancel acted at 11:30, as it reached the broker, and the order vanishing told the strategy that no trade had come in the hour from eleven, before anyone could know it. The rule: a cancel ends its order after every price made before it reached the broker, once each is known or past its deadline. A bar under way as it reaches the broker keeps what it does.

**An order still waiting for its first price.** Under hourly bars, an order at the market and a limit to buy at 100 reach the broker at 10:30, and both are cancelled at 10:45. In real life each traded, or was checked, as it reached the market, before the cancel was sent. So each meets the first price of the hour from eleven, 101, before its cancel ends it: the order at the market buys at 101 and its cancel is void, and the limit ends there unfilled. This holds only for an order that reached the broker while its market was open for it, as the profile states. A limit sent at 8:00, under a profile that fills limits in the regular session alone, waits at the broker for the market to open; cancelled at 8:30, it ends at 8:30, since it never reached the market.

**The lapse at an expiry was off the plan.** The plan says an order lapses at its expiry, whether or not more bars come. As built on one clock, it lapsed at its security's first bar after the expiry, and where none came it was still waiting as the data ended. Under daily bars, a day order lapsed only at the next day's bar. It now lapses once every price made before its expiry is known or past its deadline, so a day order takes part in its closing auction and lapses as that auction is known. One whose expiry lies past the end of the data is still waiting as the data ends: the run never reaches its expiry.

**How it is built.** A cancel and an expiry at a moment are each a place in their security's line of prices, in the order made: after the bar under way at their moment, and after the official close made by then. The clock hands out a place by the same rule it hands out a price: once every price before it is known, or past its deadline. That rule is now one function, used for a bar's first price, for an official close, and for a place, where there had been one for each. At an instant, the broker checks the prices that became known then before it takes in what reached it then: every price known at an instant was made before it, and a cancel that reaches the broker at 11:00, as the hour from ten becomes known, leaves that hour what it does. The broker no longer works out expiries at a moment; it ends an order when the run tells it, and counts the bars of an order that waits a number of bars.

**What the drawn worlds checked.** The clock's test against a plain walk over every minute, on 2,000 worlds drawn by chance, now draws up to four places in each world as well, each told to the clock at a moment drawn apart from it. 3,780 places are reached, each at the moment the walk gives, and 312 lie past the data and are never reached.

**What moved.** Nothing: the five runs give the very same fills, valuings and endings, row for row, and both pinned results are unchanged. None of them sends a cancel. The minute replay's 384 day limits that lapse now lapse once their day's closing auction is known, or known to be missing, not at the first minute after the session, which waited for that auction anyway; they end in the same order.

**Broken on purpose, each break alone, and each caught:** a place reached without waiting for an empty slot's deadline; a place reached before its own moment, whether the line had reached it or passed it as the clock was told; a place the line had passed waiting for what comes after it; a place past the data reached; places kept in the order told, not the order in the line; a cancel or an expiry taking from the bar under way what it does; a place handed out after the prices of its instant made after it; the run acting on a place before the prices made before it; an expiry never put in the line; a cancel ending at once an order still waiting for its first price; an order that came while its market was closed meeting its first price before its cancel; an order its cancel ends once it has met a price never ended; an order whose cancel was sent listed as still waiting as the data ends; what reaches the broker taken in before the prices known at its instant; and the broker never noting, or noting only at the second, that an order has met its first price. Three of these were not caught at first, and two tests were written for them: an order that waits until 23:00 lapses no sooner, though every price before 23:00 is known at 12:01, which catches both places reached before their moment; and a cancel that reaches the broker as an hour becomes known leaves the order that hour.

**The cost.** As first written, the run by the minute took a fifth longer: 0.27 to 0.29 seconds, against 0.214 to 0.226. The broker noted, for every order that met a price, that it had met one: about 30 orders looked up at each of some 400,000 prices. That note changes once only, at the order's first price, and is now taken then alone. The times: 0.037, 0.132, 0.258, 1.061 and 0.225 seconds for the five runs, best of three.

## A purchase the cash does not pay for

Set against the same five runs as they were after the cancel (2026-12-11).

**The rule.** With 450 of cash, one order for 10 units at 100 buys nothing: the cash pays 4 of them, so not all, and the broker refuses the order whole. Ten orders for one unit each buy four, in the order they were placed, and the other six are refused. An order is one lot, bought whole or not at all. Before, the one order bought the 4 the cash paid for, and the other 6 were dropped.

**When it is refused.** When its price comes, never as it is placed: a limit to buy waits for its price whatever the cash, and is refused there where the cash does not pay. And at that price, not while a sale there can still pay for it. 1,000 of cash holds 10 SPY. At eleven SPY opens at 100 and another security at 50, and four orders meet those prices: buy 20 of the other; sell the 10 SPY; sell 10 of those 20; buy 5 SPY. In the first round the sale of SPY brings in 1,000, which pays for the 20, and nothing is left for the 5 SPY. In the second round 10 of the 20 are sold for 500, which pays for the 5 SPY. Refused in the first round, that order would have missed money that came at the very same price. So the broker goes round, sales first and then the purchases the cash pays in full, until a round trades nothing; only then does it settle the purchase placed first among those still unpaid, and go round again.

**Why not as it is placed.** The price an order trades at is not known as it is placed, so an order that looked paid for can fall short at its price, and the refusal there is needed either way. And a sale and a purchase placed together would have the purchase refused for money the sale brings in at the same price.

**Letting the rest wait was built first, and taken out.** The plan said the rest stays with the broker and is bought as the cash allows. Built, it needed more than the one rule: a lot that takes more units of its order in later fills; a rule ending what still waits once that lot's stop-loss has sold it, so that a stopped position is not bought again with no stop-loss; an order filled in part that then lapses listed as having traded; and what a strategy is shown of an order half bought. The policy that turns weights into orders rests on nothing being carried from one decision to the next, which no longer held. The owner chose refusal, which is what a broker does. All of that is out of the core again. Three things are new: the account buys in one step, which buys all a purchase asks for or says the cash does not pay it; the broker settles unpaid purchases after its rounds; and the model that refuses.

**The other model moved with it.** Buying what the cash pays and dropping the rest stays as the broker's other model. It is now settled at the same moment as a refusal, once nothing more trades at the price, so the purchases the cash pays in full are bought before one it does not pay is trimmed. An order the cash pays none of is listed as refused for cash under either model, where it was listed as having traded nothing.

**What moved.** The two pinned runs give the very same tables, and their pinned results stand: their accounts are never short of cash.

| Run | Before | Refused whole, the default | Trimmed, the other model |
|---|---|---|---|
| SPY above its 200-day average | 88 fills; 15,268.33 | 104 fills; 28 purchases refused; 14,966.49 | the very same fills and valuings |
| SPY above its 30-minute average | 1,270 fills; 48 purchases the cash paid none of; 10,111.84 | 828 fills; 2,675 refused; 9,961.75 | the very same fills and valuings; the 48 listed as refused for cash |
| Equal parts of 30 securities | 9,856 fills; 11 the cash paid none of; 1,727,432.48 | 9,777 fills; 65 refused; 1,727,644.11 | 9,856 fills, the first 3,957 the same; 12 refused; 1,727,338.78 |

Each refusal has one cause. The three runs state weights, and market orders for weights sizes a purchase to the cash at the last price shown. Where the price it then trades at is higher, the cash does not pay for all of it. Before, it lost a unit or a thousandth of one; now it is refused whole. On 2021-01-19 SPY closes above its average, and the run orders 26.849 units for all its cash. They were bought at the next open, 381.11. Now that order is refused, since the open is above the close it was sized at, and so is the next day's; the order of 2021-01-21 is bought on the 22nd, 26.63 units at 382.25. The run by the minute is asked each minute, orders again each minute, and is refused until a minute opens no higher than the price it was shown: 2,675 times in a month.

Under the model that trims, the run of 30 securities parts from before on 2023-05-24. A purchase of Align Technology the cash did not pay was trimmed to one unit, at 281.45, before a purchase of Allstate was looked at, which then got 2 units of its 4. Now Allstate's 4 units, which the cash pays in full, are bought first, and nothing is left for Align.

**Broken on purpose, each break alone, and each caught:** a purchase the cash does not pay bought in full all the same; the fee left out of whether the cash pays; a purchase settled as it first meets its price, by the account or by the broker's round; the model not asked, and what the cash pays bought; a sum that pays no unit going on to buy; a purchase the cash does not pay never settled; the rounds not going on once one is settled; the purchase placed last settled first; a sale that still waits settled as a purchase is, which makes the broker go round without end, so the tests are stopped at their time limit; an order refused for cash listed as having traded nothing, and one whose sum pays no unit listed as refused; a lot opened without its order's closing orders; one round at each price; the model that refuses buying what the cash pays; and trimming as the default.

**The times:** the settling after the rounds costs about a hundredth of the daily replay, timed back to back with it switched off and on, three turns each: 1.109 to 1.113 seconds off, 1.116 to 1.132 on. Over these timings the five runs read 0.037 to 0.040, 0.133 to 0.152, 0.263 to 0.276, 1.10 to 1.19 and 0.227 to 0.240 seconds, best of three each. The daily replay read 1.06 to 1.09 before this part, and 1.11 now with the settling switched off, so that difference is the machine's and not the rule's.

**What it means for a strategy.** With whole refusal, an order for all the cash must leave room for the price to move, or be stated as a sum of money, which buys the most units it pays at the price it trades at. How a weight is sized is the strategy's part, and the owner's open decision.

## Sessions, a market's

Set against the same five runs as they were after a purchase the cash does not pay for (2026-12-11).

**What a session is for.** A market's sessions say, for each moment, whether it is open and how: the pre-market, the regular session, after-hours, or closed. A broker profile says which order types fill in each. A market that never closes now states its sessions as "always open", one session type at every moment, which the profile names like the others: a profile that fills orders at the market there and no limits lets a limit to buy at 99.50 wait through an hour that goes down to 99, and an order at the market buy at the hour's first price.

**Before,** a dataset that stated no sessions was taken as open at every moment, and every order type filled in each of its bars, whatever the profile said. That one absence meant two things: a market that never closes, and a dataset that is no market at all, such as a series of economic figures. They are now told apart. A market states its sessions, the table of its days or always open; a dataset that is no market states none, has no session types, and a run that would fill orders on it is refused.

**How it is built.** The core takes a market's sessions, its days or always open, and no longer takes none. The clock and the broker kept the same four columns of each day, from the pre-market's start to the after-hours' end, under two names; they now share one table. Where a dataset has no trading days, one always open or one that states no sessions, what needs a day is refused as before: a day as a limit on a read, ageing members in sessions, a value known at the end of a day's hours. A declaration whose table serves the session type of its rows, in a dataset that states no sessions, is refused as it is made.

**What moved.** Nothing: the five runs give the very same fills, valuings and endings, row for row. Their dataset, the S&P 500 set, states its table of days.

**Broken on purpose, each break alone, and each caught:** a market always open taken as the regular session; a closed market filling orders; a profile's always open read as its regular session; any word taken for always open; an order until the end of its day taken where the market has no days; a dataset that states no sessions taken to have them; a run filling orders on such a dataset; a table serving the session type of its rows in such a dataset; such a dataset answering the session type of now; a day taken as a moment for it; it read only in the files of the days a read spans; a universe of a market always open waiting for a session to begin; and a market always open aged in sessions.

## Closing orders stated again

Set against the same five runs as they were after sessions became a market's (2026-12-11).

**What it is for.** A purchase can carry a stop-loss and a take-profit, the closing orders of the lot it opens. A split cancels them, since their prices are of the shares as they were. Until now a strategy could not put them back: the lots could take closing orders stated again, and nothing carried such a statement from a decision down to them.

**What it does.** 10 units are bought at ten at 100, with a stop-loss at 95. At 10:30, inside the hour from ten, the strategy states a stop-loss at 98 in its place. The hour from ten keeps the stop-loss at 95. The hour from eleven goes down to 97: the units are sold at 98, where 95 was never reached. Stated for 4 of the 10 units, those 4 are split off as a lot of their own with the stop-loss at 98, and the other 6 keep what they had. Stated as none, the lot's closing orders are removed.

**How it is built.** The statement reaches the broker as an order does, and takes its place among its security's prices as a cancel does: after the bar under way and after an official close made by then. So it needed no rule of its own for which prices the new closing orders meet: they are put on the lot at that place, and meet whatever is handed over after it. A first version also told them which bar to start from; no test could tell it apart from the place alone, and it went. The lots already split and restated; the clock already held places.

**What moved.** Nothing: the five runs give the very same fills, valuings and endings, row for row. None of them states closing orders again.

**Broken on purpose, each break alone, and each caught:** the closing orders stated not handed on by the strategy's runner; stated where the dataset states no highs and lows; not put on the lot; those the lot had not listed as ended; a removal listed as stated again; units split off under another id than their statement's; closing orders put on a lot that is not held; those stated before a change of units standing after it; those that never stand not listed as the data ends; standing as they reach the broker, before the bar under way is over; a statement taking the id of an order decided with it; a statement for no units taken; and a take-profit stated again needing no tick sizes.

**The times:** 0.037, 0.144, 0.254, 1.080 and 0.227 seconds for the five runs, best of three, twice over.

**On the real set.** NVIDIA's shares split ten for one on 2024-06-10. Ten bought on 2024-06-03 with a stop-loss at 1,000 and a take-profit at 1,300 are 100 shares with no closing orders that morning. Stated again at 100 and 130, the take-profit sells the 100 at 130 on 2024-06-14: the daily highs before it are 123.10, 122.87, 126.88 and 129.80, and that day opens at 129.96 and goes up to 132.84.

## The cost of a run

As first written on one clock, a run took 3 to 40 times as long as on the product before. Three things were changed for it, each giving the very same tables on all five runs, row for row, and the two pinned results unchanged:
- **The lots are kept by security.** Of each security its units, its lots and its lots with closing orders are kept as its lots change. A price of a security meets only that security's lots with closing orders, and no sum goes through every lot.
- **The broker goes through its waiting orders once for each part of a bar.** Each order finds its own security's price directly. The session types an order's type fills in are worked out once, as it reaches the broker.
- **The account is read by the run's clock, only when asked.** One account for the run, which holds no copy. Its lots and its waiting orders are records, not tables, and market orders for weights reads only the lots of the securities it closes.

Whole runs, in seconds, the best of three, on 2026-12-10:

| Run | The product before | As first written on one clock | Now |
|---|---|---|---|
| SPY above its 200-day average, 1,316 decisions | 0.052 | 1.302 | 0.039 |
| SPY above its 30-minute average, 8,970 decisions | 0.247 | 8.849 | 0.147 |
| Equal parts of 30 securities, 264 decisions | 0.074 | 1.193 | 0.256 |
| Daily brackets on a hundred shares, 1,315 decisions | 1.142 | 3.073 | 1.007 |
| Orders on ten shares by the minute, 252 decisions | 0.151 | 2.741 | 0.235 |

The core's loop alone, in seconds, one warm run each: by the minute 2.237 as first written, 1.631 with the lots by security, 0.190 with one pass over the waiting orders; daily brackets 0.708, 0.597, 0.464; equal parts 0.163, 0.023, 0.024.

Where the time went, as first written:
- **Each decision built two Polars tables,** of the lots and of the waiting orders, whether or not it read them: 0.7 to 1.6 thousandths of a second a decision. Market orders for weights then read them, 0.2 to 2.4 thousandths of a second a decision.
- **Each decision put its moment into words,** for an error never raised: 30 to 38 millionths of a second, about what a whole decision cost on the product before.
- **At each price the broker went through every waiting order once for each security priced,** and through every lot, with or without closing orders. By the minute, with 10 securities priced, about 300 orders waiting and about 1,100 lots, that is about 20,600 looks at an order or a lot for one part of a bar, where about 300 do now.

What is left above the product before:
- **Equal parts takes 3.5 times as long.** Turning weights into orders runs in Python now, where the product before sized a weight inside the engine. It sends 9,908 orders against 7,151. And for each security it trims it reads every lot of that security, 31 on average, 123,101 lot records over the run, though it closes from the oldest one or two. Reading them a few at a time would cut it. How many lots there are rests on how a weight is sized, in units at the price shown or as a sum of money, which is not decided.
- **By the minute, 1.6 times as long.** What is left is the checking itself: one price rule for each waiting order at each price of its security.
