# DOKIMOS: visual ideas

The visuals worth building, checked against `dokimos/PLAN.md`. Each one is either genuinely useful, or striking with real meaning behind it.

## Ideas, best first

### 1. Idea map

**What it is.** Every run or strategy is a point. Position comes from PCA or classical MDS on the correlations of daily returns over a shared period, so nearby points make money at the same times: they are the same bet. Colour shows Sharpe. SPY, risk-matched SPY, cash and noise runs (E22) appear as fixed markers.

**What it shows.**
- A tight cloud: the parameters barely change the bet.
- Separate islands: the variants are truly different bets.
- Distance from SPY: how much of the idea is just the market.
- Across the whole store, it is the plan's expected output drawn literally: "a map of how ideas behave" (§1).

**Three additions.**
- **Walk-forward path:** a line through each year's chosen setting, drawn on the sweep's cloud. A path that stays on one island changed parameter values, not the bet. A step chart of the chosen values cannot show that difference.
- **Effective bets:** one number for the summary card, from the correlation eigenvalues (`(Σλ)² / Σλ²`), for example "1,240 runs, about 14 independent bets" (illustrative). It is information only, not a penalty (D1).
- **Declared kind:** colour points by the kind of idea you named, such as trend or mean reversion. A strategy sitting on another kind's island is either mislabelled or more interesting than it sounds.

**Why not something simpler.** A clustered correlation heatmap is the simpler form and stays useful as a check, but it stops being readable past about 50 series and cannot show a sweep as a cloud beside its baselines.

**Data.** Daily equity curves, already kept for every run (§8.4.3).

**Where.** A report section as a `matplotlib` PNG; clickable in the GUI's results explorer (E15).

**Watch for.**
- A 2D projection loses information: print the variance explained on the chart.
- Avoid UMAP and t-SNE, which can invent clusters and distort distances.
- Correlations need a shared period (§7.8).
- Strategies that rarely trade have correlations resting on few days, so mark them.

### 2. Noise and range fan

**What it is.** The walk-forward equity curve as one bright line, over a faint density of other curves: all of the sweep's settings in one tone, noise runs (E22) in another. All curves start together at the start of the walk-forward record, on a log scale.

**What it shows.**
- Inside the noise fan: for that trading pattern, the result cannot be told from luck.
- Leaving the fan: when it happened. One good year is a different finding from a steady climb away.
- Where the chosen path sits in the range over time, which the range metrics reduce to single numbers.
- Families of settings splitting apart after a crisis.

It also gives one number for the card, for example "beats 96% of noise runs" (illustrative). It is information only, not a verdict (D1).

**Why not something simpler.** A median with a 10 to 90% band suits noise runs, which have no structure, and is the fallback there. For the sweep it hides families splitting apart. Monte Carlo fan charts (§7.8) answer a different question: how the strategy's own P&L might have varied, not whether it beats random trading.

**Data.** Daily equity curves, already kept. The sweep half needs nothing new; the noise half needs E22. Drawing it as a histogram per day copes with thousands of curves.

**Watch for.**
- The top edge of the sweep's cloud is hindsight, so sitting below it is expected.
- The curves are heavily correlated, so the cloud's width is not a confidence interval.
- Noise runs test only against random signals with the same trading pattern.

### 3. Pinned fan

**What it is.** Pick a re-choice date. Every setting's equity curve is rebased to 1 at that date, on a log scale, so all curves pass through one point: the training window runs to the left, and what followed runs to the right. Curves are coloured by their rank in the training window, and the setting actually chosen is the one bright line.

**What it shows.** Whether past winners kept winning.
- Colours stay in order on the right: rank persists, so choosing from the past can work.
- Colours mix at once: the training ranking meant nothing.
- The chosen line sinks into the pack: the choice was luck.

In a report, draw a row of dates, such as before 2008, 2020 and 2022. In the GUI, a slider moves the pin through every re-choice date.

**Why not something simpler.** The rank persistence grid below answers the same question, pooled, but it loses time. This chart shows when the order broke and which curves broke it. The noise and range fan shows a whole record from one start; this one shows before and after one decision.

**Data.** Daily equity curves, already kept, and the walk-forward dates (D72). No new runs.

**Watch for.**
- The left side is ordered by construction, because ranks come from it. All the information is on the right.
- Keep it a description. Rejecting settings on what happens after the pin stops that period being out of sample.
- Above a few hundred curves, draw a density with the chosen line on top.
- Use returns over the benchmark, so a market move after the date does not lift everything together.

**Addition: rank persistence grid.** The pooled summary: a 10×10 grid of a setting's rank decile in the training window against its decile in the period that followed, over all re-choice dates, with the average rank correlation beside it. A bright diagonal means ranks persist; a flat grid means a chosen setting is about as good as a random one. Settings are heavily correlated, so use noise runs or a shuffle as the reference. It pairs with one number for the card: the walk-forward result minus the range's median over the same period, which is what choosing added.

### 4. Realism waterfall

**What it is.** A bar chart that starts from the most flattering version of a result and adds realism one layer at a time, each step a real run:

best setting in hindsight, no costs → fees → spread → slippage → limit-fill realism (penetration, fill probability) → worst case for unknowable fills → walk-forward choosing → the card's headline Sharpe

**What it shows.** Where the edge goes, and whether it dies from one assumption or many. The last step is its own finding: how much of the result was hindsight. This answers "which depend on optimistic assumptions" (§1) in one picture.

**Why not something simpler.** Environment curves (§7.11) move one setting at a time, so none shows the whole path from the optimistic number to the realistic one. A table holds the same numbers, but the chart shows the shape at a glance.

**Data.** About seven extra runs per strategy, a small ladder of environment settings. All steps use the walk-forward period, so the last bar matches the card.

**Watch for.** Step sizes depend on the order, because effects interact. Fix one canonical order, print it, and use it everywhere so strategies compare. Show the band on each step.

**Addition: a data step.** For strategies using revised data, start one step earlier, from today's revised figures, then step to the figures as known. That bar is the size of the look-ahead you avoided.

### 5. Period triangle

**What it is.** A triangle with start year across and end year up. Each cell is the strategy's annual return over the benchmark for that exact start and end, in two colours. Every possible test period appears once.

**What it shows.**
- Whether a result depends on when you started. Mostly one colour means it holds in most periods.
- A patch of good cells sharing one start or end: one episode carries the result.
- Every rolling window at once: 1, 3 and 5-year returns are diagonals of the triangle.

**Why not something simpler.** A rolling 3-year line shows one window length. The triangle holds all of them, and it does for test periods what the range view does for settings.

**Data.** Daily equity curves; no new runs.

**Watch for.** Short periods near the edge are mostly noise, so mute cells under about three years, or inside their band. Cells overlap heavily, so a large patch is not many independent results.

### 6. Known-at map

**What it is.** One dataset drawn on two time axes. Horizontal is when something happened (`end`); vertical is when it became known (`known_at`). Each record is a dot. A horizontal line at `now` splits the chart: a strategy sees what lies below it and nothing above.

**What it shows.**
- Height above the diagonal: the publication lag. Form 4 sits close to the diagonal; congressional trades sit up to 45 days above it.
- Vertical stacks: revisions of one fact (§6.2). ALFRED data should show them clearly.
- A dot below the diagonal: for bars, facts and events, a leak.
- A horizontal streak: many records becoming known at one moment, such as a bulk release or a snapshot source's first collection.
- A band that changes height: the source's delay changed over time.

It draws the whole information model in one chart, and lets you check a new dataset's `known_at` rule by eye.

**Why not something simpler.** A histogram of lags is simpler and fine for one number, but it hides revisions, streaks and changes over time.

**Data.** `end` and `known_at`, on every record (§6.1). Use hexagonal bins for large datasets.

**Where.** A dataset report from `dokimos data`, useful from stage 2, then the replay screen (E15), where the `now` line moves with the playhead.

**Watch for.** Use one field per chart, since a bar's open and close are known at different times. When lags run from minutes to months, plot the lag itself on a log axis instead of `known_at`. Predictions and scheduled events legitimately sit below the diagonal.

**Addition: coverage timeline.** One row per instrument or series, with a bar across the time its data exists, coloured by quality flags (§6.3). It shows when a universe really starts, because a backtest from 2000 may hold few funds until later listings arrive, and where gaps and flags fall. It backs the pre-run check that declared data exists (§7.9) and the report's data limitations (§7.11). Use day cells for short intraday data and month cells for 25-year histories.

### 7. Knowability map

**What it is.** A heatmap with stop distance across and target distance up. Each cell is the share of brackets whose result the bars cannot settle, because both levels were reached in the same bar. There is one panel per instrument and resolution, such as SPY daily and SPY hourly.

**What it shows.** Which questions the data can answer, before you run anything. The plan says a 1% stop with a 1% target on daily SPY is often unknowable and a 5% stop with a 10% target rarely; this draws that boundary. Comparing resolutions shows what finer data would buy (E9). On a bracket sweep's surface, it can hatch the cells that rest on the worst-case rule.

**Why not something simpler.** The unknowable count per run arrives after the sweep, one setting at a time.

**Data.** Bars only, with an entry tried at every bar. No strategy and no runs.

**Watch for.** Entries at every bar are a stand-in. Real entries often cluster after sharp moves, when bars are wider, so the true share can be higher. A strategy's own entries give the exact figure after a run.

### 8. Plateau profile

**What it is.** One small chart per numeric parameter, with the parameter's values across and the metric up, scored over a training window. It marks the single best value, the plateau around the best region, and the plateau's centre, which walk-forward choosing picks (D72). A row of these covers every parameter in a sweep. In the GUI, a slider steps through the re-choice dates, so the curve, the plateau and the choice move with the training window.

**What it shows.**
- Whether each choice sits on a plateau or on a lone spike, which points to luck.
- How far the plateau centre sits from the single best value, so every choice explains itself.
- Which parameters matter: a flat curve means one barely changes the result.
- With the slider: whether the plateau stays in place over the years or wanders. A wandering plateau means choosing from the past is weak for that parameter.

**Why not something simpler.** It is the simple form. The choice strip shows only the values chosen, not why. The corner plot below extends it to pairs of parameters, but its diagonal curves are small and unmarked.

**Data.** The daily curves already kept for every run, cut to each training window; no new runs.

**Where.** A row in the report for the last re-choice date and for the whole period; the GUI's results explorer (E15), with the date slider.

**Watch for.**
- With several parameters, each curve is a slice: hold the others at the chosen setting and say so on the chart. A plateau in one parameter can be a ridge in another, which the corner plot shows.
- Variants without an order, such as entry rules, have no neighbours and no plateau, so show them as bars.
- The width the rule uses to find the plateau is a setting of the rule, so draw it.
- Draw it within one environment setting.

### 9. Parameter corner plot

**What it is.** A triangular grid of heatmaps, one for each pair of a variant's numeric parameters, with a one-parameter curve on the diagonal. In a report, each heatmap shows the median metric over all the other parameters. In the GUI it becomes a slice viewer, as with a medical scan: a crosshair sits on one setting, and every heatmap cuts through that point.

**What it shows.**
- Whether a plateau holds in every direction. A setting can look safe in two parameters and sit on a ridge in a third.
- Which parameters trade off (diagonal stripes in a panel) and which do nothing (flat panels).
- Where the walk-forward choices landed, as marks on each panel.
- The region the plateau-centre rule picks (D72), past two parameters.

**Why not something simpler.** One heatmap of the two parameters that matter most is the simple form, and enough for a two-parameter idea, but it hides the rest. Parallel coordinates hold more parameters but turn into a hairball as a PNG.

**Data.** The runs and metrics tables; each panel is one grouped query (§8.4.3).

**Watch for.**
- Parameters conditional on a variant need one plot per variant.
- Medians can hide a sharp ridge, so compare them with slices through the chosen setting.
- Past about five parameters the panels get too small, so keep the ones that explain the most.
- Draw it within one environment setting.

### 10. Range curve

**What it is.** All of a sweep's settings sorted from worst to best: horizontal is the percentile of settings, vertical is the metric. A band around the curve comes from resampling days jointly across all settings (stationary block bootstrap), graded from strong at the core to faint at the edges. Noise runs (E22) form a second sorted curve, and the benchmark is a horizontal line.

**What it shows.**
- Every range metric is a point on this curve: the median at 50, the worst 10% at 10, and the share beating the benchmark where the curve crosses it.
- A flat curve: the parameters hardly matter.
- A hockey stick: only a small tail does well, which is a warning sign.
- Above the noise curve everywhere: the whole range has an edge.
- Above it only at the top: the best settings look like the luckiest of many tries.

One curve per slippage setting, or per strategy, compares whole ranges in a single chart.

**Why not something simpler.** A histogram of Sharpe is simpler, but it reads quantiles badly and several do not overlay well. The range metrics alone give three points on this curve and lose its shape.

**Data.** Metrics per run; the band uses the daily returns of every run, already kept. About 200 resamples should do.

**Watch for.**
- Sorting flatters the right tail, because the top is picked from the same data it is judged on. The noise curve is the correction.
- The band belongs to the curve at each percentile, not to any single setting.

### 11. Payoff smile

**What it is.** A scatter of the strategy's monthly returns against SPY's, with a smooth curve through the points.

**What it shows.** The strategy's shape against the market, which Sharpe hides.
- A smile: gains in big up and big down months, as trend following often shows. It acts as a hedge.
- A frown: steady gains that turn into losses in crashes, as mean reversion and selling volatility often show. This is the hidden risk in strategies like the plan's worked example.
- A straight line: mostly the market, whatever its slope.

**Why not something simpler.** Up and down capture give two slopes and miss the curve.

**Data.** Monthly returns; no new runs.

**Watch for.** The left edge rests on a few crash months, so label them as points, such as 2008-10 and 2020-03, and do not trust the fitted curve there.

### 12. Layered trade chart

**What it is.** Price bars for one instrument and period, with everything else drawn as layers you switch on and off: signals, orders, fills, stops and targets, unknowable cases, trades not taken, and news or macro releases at their `known_at`. Clicking any mark opens its record in a side panel: the decision, its inputs with their `known_at`, the fill rule that applied, and the costs.

**What it shows.** Whether the strategy does what your note meant. The automatic checks catch look-ahead and accounting errors, but not a rule that runs correctly and means the wrong thing. No chart in the report list (§7.11) shows a trade on price.

**Layers only DOKIMOS can draw.**
- **Two ghost exits** on an unknowable bar: the worst and best cases side by side (§7.6).
- **Ghost trades** for setups not taken, taken from the refusal book's runs, so the recording need not change.
- **Only what was known:** with the event scrubber, slower information appears only once known (§7.2).

**Why not something simpler.** A table of trades gives the numbers but none of the context around each one.

**Where.** In reports, a small gallery of best, worst and typical trades as PNGs. In the GUI, the single-run deep dive and replay (E15), with arrow keys stepping from trade to trade. Layers come from the plugin registry, so a new feature or event kind adds a layer with no chart code (§7.12).

**Data.** Bars and stored trades; the full recording on demand (§8.4.3).

**Watch for.**
- Draw raw prices, or fills will not line up with the bars (§6.6).
- Start decluttered; all layers at once are a mess.
- A gallery of best trades alone flatters, so pick the typical ones at random with a fixed seed.

**Addition: trade chain lines.** One plain line per trade, listing the conditions that fired in order, with their values, then the entry, exit and result, for example `2024-03-12 SPY long: rsi2 7.3 < 10 → fill 512.40 at open → close above sma5 → exit 518.10, +1.1%` (illustrative). It is the text form of the inspector: it diffs in git, reads in Obsidian, and Claude can read it directly. It comes from the lineage log (§7.6), so it can reach reports well before any GUI.

### 13. Concept card

**What it is.** One short page for each new feature, trigger or term Claude builds:
- the definition in plain language;
- a real example drawn on price, with its parts labelled and the bar where it becomes known marked, shown bar by bar in the GUI;
- the exact rule in one line, for both directions, then the few lines of code;
- how often it occurs in the data;
- how many of your own hand-picked examples it finds, such as "12 of 12".

**What it shows.** Whether Claude's version of a term matches yours, before any backtest rests on it. "Dropped hard" can be coded many ways, and a wrong definition passes every automatic check.

**Why not something simpler.** Claude's restatement in chat covers the words, but not how the rule behaves on real data. Your own examples are the strongest part: a rule that misses a case you know is wrong, whatever its statistics say.

**Data.** The node's code and outputs, plus a short list of dates you supply, kept with the plugin as tests.

**Where.** A Markdown page with a PNG, written when a part is registered (§7.12). Your answer comes as a chat reply, since the viewer never writes. A card's status is a note, not a gate: an unconfirmed term can still run (D1).

**Watch for.**
- Finding your examples does not rule out false alarms, so also show a random sample of what it finds.
- The statistics describe the term, not an edge: how often a pattern resolves says nothing about costs.
- A term is often drawn earlier than it is known: a swing high sits at its peak but is confirmed only bars later. A picture showing just the peak teaches the wrong timing.

**Addition: event profile.** The average path after each occurrence, with its band, beside the same path from random dates. It is a standard event study, and it shows whether anything follows the event before a strategy, broker or cost enters. The plan has the `event_window` operator (§7.3), but no such chart in its report list.

### 14. Signal ladder

**What it is.** A grid for one signal. Rows are deciles of the signal; columns are forward horizons, such as 1, 5, 20 and 60 days. Each cell is the mean forward return, in two colours, built from targets (§7.4).

**What it shows.**
- A smooth change from top to bottom: the signal really orders outcomes.
- Only the extreme rows lit: it is a tail effect.
- Which horizon the effect lives at, so which holding period fits, and how fast it fades.

**Why not something simpler.** An information coefficient (§7.8) gives one number per horizon and hides whether the effect covers the whole range or one tail. A backtest mixes the signal with sizing, exits and costs.

**Data.** A feature and a target; no broker and no runs.

**Where.** The concept card, and the report of any model-driven strategy. It is the event profile's counterpart for continuous signals.

**Watch for.** Overlapping horizons make samples dependent, so bands must allow for that. A dozen sector funds cannot fill ten deciles, so use terciles or rank each fund against its own history.

### 15. Instrument map

**What it is.** The idea map's method applied to instruments. Every instrument in a universe is a point, placed by how its returns correlate with the others. A minimum spanning tree can link each one to its nearest neighbours, which gives a real constellation. Colour shows asset class, so the map checks itself against the labels. A row of years shows the structure changing; in the GUI, a slider does.

**What it shows.**
- How many real bets a universe holds, for example "300 ETFs, about 20 independent bets" (illustrative), using the idea map's effective-bets number.
- Near-duplicate funds, and funds that sit far from their label.
- Diversification failing: clusters collapse towards one another in a crash, which should show the 2008 and 2022 contrast (§5) directly.
- Candidates for pairs trading (§7.13).

**What it can feed, later.** Clusters computed from past data can be a grouping (§7.12), for cross-sectional operators, correlation caps or risk parity (§7.5). Average correlation can be a regime label.

**Why not something simpler.** Below about 30 instruments, a clustered correlation heatmap is more exact and is the better view. Past that it stops being readable, though it stays useful as a check.

**Data.** Bars and the total-return index (§6.6). No backtests, so it works from stage 2.

**Watch for.**
- A strategy must use clusters computed from the past only, as a node with its own `known_at`. Clustering over the whole history is look-ahead.
- Correlations are noisy: one year of daily data across 300 funds is mostly noise, so use several years.
- The market dominates, so everything sorts by beta unless you use returns over the market.
- Funds holding foreign shares price at different times from their underlying markets, so use weekly returns.
- Clusters drift, so treat them as a view of a period, not a fixed label.

**Known work.** Mantegna (1999) on spanning trees of stocks; López de Prado (2016) on hierarchical risk parity.

### 16. Strategy ledger

**What it is.** One page with one row per strategy, in a fixed layout of tiny charts and numbers:
- the idea in a few words;
- range median Sharpe and the share beating risk-matched SPY;
- a strip of the named regime episodes (§7.8), coloured by return against the benchmark;
- a strip of the assumption matrix's stress tests;
- a small stacked bar of cost drag by part;
- the noise percentile and the effective bets;
- a mark for any failed check.

**What it shows.** The §2 research success criterion on one page: how each idea behaves, which assumptions it depends on, and how it compares with the others. Reading down a regime column shows which ideas fail together. Reading across shows one idea's whole character.

**Why not something simpler.** A plain table of numbers is enough below about ten strategies. Past that, coloured strips scan far faster than digits. Reports cover one strategy and `dokimos compare` covers chosen runs, so nothing in the plan shows the whole store at once.

**Data.** The metrics tables, plus the stress set for each strategy.

**Where.** A store-level report, then the GUI's library (E15), with the ledger as a list on the left and the chosen strategy's detail on the right.

**Watch for.**
- Every row must use the same period and environment, stated in the header, or the columns mislead.
- Regime cells a strategy never lived through stay blank.
- Every cell in a strip needs one fixed meaning.

**Addition: base-rate row.** A row of counts above the ledger: ideas tried, ideas beating risk-matched SPY out of sample, and ideas that still do at 10 bps of slippage. Beside each count sits the same count for the strategies' noise runs (E22), which is roughly how many would pass by chance. It is a description you read afterwards, not a sieve, so nothing is blocked (D1).

### 17. Assumption matrix

**What it is.** Rows are strategies; columns are fixed stress tests (slippage +5 bps, one point of latency, penetration on, fill probability on, double fees, capital 5,000, a later start date, settings moved ±20%, and a sibling instrument such as QQQ). Each cell is the change in Sharpe from the default, amber for loss and blue for gain. Cells inside the uncertainty band are muted.

**What it shows.** Which assumption each idea rests on, for every idea, in one view. That is the research success criterion in §2. For a single strategy, rows can be metrics instead.

**Why not something simpler.** A tornado chart is better for one strategy and one metric, but it cannot compare twenty strategies side by side.

**Data.** About a dozen runs per strategy, using a stress set defined once in a config.

**Watch for.** It moves one setting at a time, so it misses interactions; the waterfall covers the combined effect. Stress sizes must be the same for every strategy, or the columns stop being comparable.

### 18. Refusal book

**What it is.** One row for each condition in a strategy's entry rule, such as the yield-curve filter inside `all_of` (§7.5). Each row shows how many trades the condition refused, and the difference between what the refused trades earned and what the kept trades earned, with its band around a zero line.

**What it shows.** Whether each filter earns its place.
- Refused trades do worse than kept ones: the filter works.
- They do about the same: it only shrinks the sample.
- They do better: it is throwing away the edge.

**Why not something simpler.** Comparing Sharpe with and without the filter is simpler and gives the overall effect, but a filter can change Sharpe just by holding less often. That comparison also says nothing about how the refused trades behaved.

**Data.** About one extra run per condition, with that condition removed; the trades found only in that run are the ones it refused. Stored trade lists are enough, so the recording need not change, which helps because it keeps only decisions that change something (§8.4.5).

**Watch for.** Removing a condition changes capital and later trades, so the two trade lists are not a clean subset. Conditions overlap, so one trade can be refused by several and the rows do not add up. Few refused trades mean wide bands.

### 19. Comparison sheet

**What it is.** The one-page output of `dokimos compare`, in three parts:
1. every spec field that differs, at the top (§7.8);
2. a forest plot: one row per metric, showing the difference and its band around a zero line;
3. paired panels on shared scales, for what cannot be overlaid: monthly heatmaps, parameter surfaces, drawdown distributions.

**What it shows.** What changed, and which differences are real. A band crossing zero is noise, so "it reads noise as a difference" (§2) is answered at a glance.

**Why not something simpler.** A table of differences holds the same numbers, but among twenty rows it is hard to see which bands cross zero. Overlaid lines stay better for equity curves, so those are overlaid on the sheet, not paired.

**Data.** Metrics and paired bands, from stage 5.

**Watch for.** Paired statistics use the shared period (§7.8), so state it. Rows have different units, so show each difference in units of its own standard error, or give each row its own scale.

### 20. Edge map

**What it is.** A scatter with win rate across and payoff ratio (average win over average loss) up. A curve marks break-even: payoff = (1 − win rate) / win rate. Nested curves mark equal expectancy. Each point is a setting or strategy, net of costs, sized by its trade count.

**What it shows.**
- Distance above the curve is the edge.
- Moving a stop or target slides a setting along these curves: a higher win rate for smaller wins. A bracket sweep that only slides changed the trade's shape, not its edge.
- Noise runs (E22) should sit just under the curve, by the amount costs take.
- A high win rate below the curve stands out at once, which is a common way to fool a retail trader.

**Why not something simpler.** An expectancy column gives the distance but not the trade-off behind it, and win rate and payoff in separate columns are hard to read together.

**Data.** Stored trades; these metrics already exist (§7.8).

**Watch for.** It suits strategies with distinct trades, not target-weight portfolios. Few trades make a point unreliable, so add bands.

### 21. Setting stripes

**What it is.** A heatmap with one row per setting, grouped by variant and sorted within it, and one column per year, coloured by return over the benchmark.

**What it shows.** Which settings did well when, the plan's "which settings do best under which conditions" (§7.8).
- A vertical band: a year every setting shared.
- A horizontal band: a setting that stays good.
- Blocks: variants taking turns.

**Why not something simpler.** A yearly table of median and worst 10% loses which setting is which.

**Data.** Yearly returns per run, one query over the stored equity curves.

**Watch for.** Use return, not yearly Sharpe, which is mostly noise over one year.

**Addition: range ridgeline.** The striking form of the same data: one ridge per year, showing the spread of returns across all settings, coloured by variant, with noise runs (E22) in grey. It loses which setting is which, but it shows two-humped years, when variants diverged. Settings are heavily correlated, so ridge width is not statistical uncertainty.

### 22. Knowability gap band

**What it is.** The worst-case and best-case equity curves with the area between them shaded, and a thin strip below showing the gap over time.

**What it shows.** When the unknowable cases happened. A gap that builds up in 2008 and 2020 means the result is least certain on the bars that matter most. The plan reports only the count and the two end results (§7.6), which hide this.

**Why not something simpler.** It is the simple form. It looks plain, and earns its place because it is nearly free.

**Data.** The companion run already produces both curves.

**Addition: sampled histories.** Run the `probability` rule (§7.6) over about 50 seeds and draw each run as a faint line inside the band. Worst and best resolve every case the same way, so with many cases both extremes are unlikely; the sampled lines show where results cluster. An uncalibrated 50/50 rule is a placeholder until E20.

## Smaller touches

- **Paper look for reports:** black ink on cream with one orange accent, as a `matplotlib` style for the PNGs.
- **One even colour map:** `viridis` or `magma` for one-way scales, never rainbow, which invents steps the data does not have.
- **One lit element over faint context:** keep everything dim except what is being asked about. It suits the fans and the replay screen.
- **Dense core, single dots in the tail:** draw crowded regions as colour and thin regions as individual points, so outliers stay visible at large run counts.
- **Regime shading:** named episodes (§7.8) as faint bands behind every time chart, so a drawdown reads against what the market was doing.
- **Tick strips under a time chart:** one tick per trade, red or green, with unknowable cases marked, to show activity in very little space. With many instruments it becomes a holdings timeline: one row per instrument and one dash per holding period, which the plan's report list lacks. Trades already give the data.
- **Choice strip:** one row per parameter and one column per re-choice year, coloured by the chosen value, as the plain form of "settings chosen over time" (§7.7).
- **Metric tile with its distribution:** a large number beside its tiny bootstrap distribution, with baselines as ticks, so the number cannot be read apart from its uncertainty. A planned figure under a realised one, such as payoff 1:2.00 planned and 1:1.82 achieved, shows what execution costs a bracket.
- **Plain caption under each number:** a one-line meaning below each tile, so it reads without a glossary (principle 13).
- **Trace stamp on every chart:** run or sweep id, period, broker, rule and dataset versions in small print, plus what the numbers include, so a PNG in Obsidian can be traced to its record.
- **Annotated note:** your original note with each ambiguous phrase marked and tied to the parameter it became (§3), at the top of every report.
- **Event scrubber for replay:** ticks for decisions, dots for fills, a playhead, and nothing drawn after the playhead, so the screen cannot show the future (§8.4.5).
- **Colour-by toggle:** one chart recoloured by outcome, variant or regime, with a switch that redraws it without costs.
