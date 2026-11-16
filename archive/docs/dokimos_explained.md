<div align="center">

# DOKIMOS

**A research lab for trading ideas.**

Say an idea in plain words. See how it really behaves.

</div>

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "edgeLabelBackground": "#0f172a", "tertiaryTextColor": "#e2e8f0"}}}%%
flowchart LR
    idea["An idea,<br/>in plain words"]
    strategy["A strategy:<br/>parts with settings"]
    sim["The past, replayed<br/>as it was known then"]
    results["Thousands of runs<br/>across every setting"]
    compare["What holds up,<br/>and why"]
    idea --> strategy --> sim --> results --> compare
    compare -. "change anything, run again" .-> idea
```

Testing a trading idea properly is slow. Most of the time goes into plumbing: getting data, writing a one-off script, and guarding against the ways a backtest fools its author. Each idea ends up in its own script, so ideas are hard to compare and every variation costs more code.

DOKIMOS makes the careful way the fast way. This document explains what it is for, how it works, and why it is designed this way.

---

## What makes it different

| Any idea | Whole ranges | Real conditions | One place |
|---|---|---|---|
| State it in a sentence. An AI assistant builds the strategy from existing parts, and writes new parts, with their tests, whenever the idea needs one. Nothing has to be bent to fit. | Every vague word becomes a setting with a range. You judge the idea across all of it, not at the one setting that happened to look best. | Only what was known at the time. Fills only at prices the data shows. Costs on. Every choice made from the past only. | The same data, broker and metrics for every idea, and every run kept. Any two results can be compared. |

---

## From a sentence to a test

> *Buy SPY when it's dropped hard for a couple of days, sell when it bounces.*

Nothing in that sentence is precise, and nothing has to be.

| The phrase | Becomes | Range tried |
|---|---|---|
| "dropped hard" | a two-day RSI below a threshold, or two down closes in a row | threshold 5 to 20; drop 1% to 5% |
| "bounces" | a close above a short average, or a fixed target and stop | 3 to 10 days; target 1% to 5% |
| how to trade it | a market order at the next price, or a limit order just below the last close | 0.1% to 1% below |
| what trading costs | slippage on every order | 0 to 10 basis points |

One short declaration then runs every combination: 1,240 backtests here.

Had the idea needed something that did not exist yet, such as a new kind of stop or a new data source, it would have been written as a new part, tested, and used like any other. Every part is a plug-in, so the trader is never limited to what is already there.

---

## What you see

Results open in a visual interface. Each view answers one question.

```mermaid
%%{init: {"theme": "base", "xyChart": {"width": 760, "height": 340}, "themeVariables": {"xyChart": {"backgroundColor": "#0f172a", "titleColor": "#e2e8f0", "xAxisLabelColor": "#cbd5e1", "xAxisTickColor": "#64748b", "xAxisLineColor": "#64748b", "yAxisLabelColor": "#cbd5e1", "yAxisTickColor": "#64748b", "yAxisLineColor": "#64748b", "yAxisTitleColor": "#cbd5e1", "plotColorPalette": "#22d3ee"}}}}%%
xychart-beta
    title "Where the edge goes: one result, as realism is added (illustrative)"
    x-axis ["best setting", "+ fees", "+ spread", "+ slippage", "+ real fills", "+ doubt", "+ honest"]
    y-axis "Sharpe ratio" 0 --> 1.2
    bar [1.10, 1.02, 0.94, 0.81, 0.72, 0.66, 0.52]
```

The first bar is the result most backtests report: the best setting, picked with hindsight, at no cost. Each bar after it adds one layer of realism. The last bar is the honest one. The numbers are illustrative.

| View | The question it answers |
|---|---|
| Realism waterfall | Which assumption does this result rest on? |
| Range view | Does the idea work across its settings, or only at a lucky one? |
| Idea map | Are these variations different bets, or the same bet twice? |
| Period triangle | Does it depend on when you started? |
| Replay | Step through a run seeing only what the strategy could see. Does it do what you meant? |

---

## Why the results can be trusted

**One rule holds everywhere: nothing is used before it was known.** Every piece of information carries when it happened and when it became known, and they are often far apart.

| Information | It happened | It was known |
|---|---|---|
| A bar's open, a bar's close | at one moment | at that moment |
| A bar's high and low | somewhere inside the bar | only when the bar ended |
| A dividend | on its ex-date | when it was declared, weeks earlier |
| An inflation figure | in the month it describes | at its release, weeks later; revised after that |

> **fill time > decision time ≥ the time everything it used was known**

```mermaid
%%{init: {"theme": "base", "themeVariables": {"actorBkg": "#0f172a", "actorBorder": "#22d3ee", "actorTextColor": "#e2e8f0", "actorLineColor": "#64748b", "signalColor": "#64748b", "signalTextColor": "#64748b", "noteBkgColor": "#f59e0b", "noteBorderColor": "#b45309", "noteTextColor": "#0f172a"}}}%%
sequenceDiagram
    participant M as Market
    participant S as Strategy
    participant B as Broker
    M->>S: 9:30 · the open is known
    Note over M: The high and the low happen at<br/>moments a daily bar does not record.
    M->>S: 16:00 · high, low and close are known
    S->>B: 16:00 · a decision, from what is known so far
    Note over B: The close has passed.<br/>The next price is tomorrow's open.
    B->>S: next day, 9:30 · filled at that open
```

A strategy has one way to read data, and that way hands out nothing known later than now. The author cannot forget the rule, because there is no way around it.

**We run a whole suite of tests and checks for every strategy, to ensure the validity of the results provided.**

| When | Check | What it catches |
|---|---|---|
| Every run | The time rule, on every fill | an order filled at or before the moment it was decided |
| Every run | One way in to data | a strategy reading data around the gate |
| Every run | Accounting | cash and positions that do not add up |
| Every run | Doubtful fills counted | a result resting on what a price bar cannot tell |
| Every part | Look-ahead test | a feature whose past values change when later data is removed |
| The platform | Planted bugs | strategies that cheat on purpose; every one must be caught |
| The platform | Known answers | holding SPY must reproduce its published return |
| The platform | Reruns | a stored run must give identical results again |

---

## How it is built

Ten layers, three jobs. Each layer stands only on the ones before it.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#0f172a", "primaryTextColor": "#e2e8f0", "primaryBorderColor": "#22d3ee", "lineColor": "#64748b", "clusterBkg": "#1e293b", "clusterBorder": "#334155", "titleColor": "#f59e0b"}}}%%
flowchart LR
    subgraph know["1 · What was known"]
        direction TB
        data["<b>Data</b><br/>raw downloads, cleaned<br/>into one trusted set"]
        info["<b>Information layer</b><br/>serves data as it was<br/>known at each moment"]
        data --> info
    end
    subgraph act["2 · What was done"]
        direction TB
        feat["<b>Features and learning</b><br/>the numbers and models<br/>a strategy asks for"]
        strat["<b>Strategy</b><br/>a formula: what to read,<br/>learn, hold and order"]
        broker["<b>Broker</b><br/>fills, costs, accounts"]
        engine["<b>Engine</b><br/>one backtest, on a clock"]
        feat --> strat --> broker --> engine
    end
    subgraph judge["3 · What is learned"]
        direction TB
        metrics["<b>Metrics</b><br/>return, risk, uncertainty"]
        stores["<b>Stores</b><br/>every strategy and run, kept"]
        bt["<b>Backtester</b><br/>many runs, choices<br/>from the past only"]
        ui["<b>Interface</b><br/>chat, visuals, reports"]
        metrics --> stores --> bt --> ui
    end
    know --> act --> judge
```

The strategy is the centre. It is a short file, a formula, that names everything it uses: the data it reads, the features to compute, whether it learns and how, what to hold and how to order. The other layers carry that formula out.

| Layer | What it promises |
|---|---|
| Data | nothing is dropped, filled or fixed without a record |
| Information layer | never returns a record known later than "now" |
| Features and learning | a value at time t uses only inputs known at t |
| Strategy | every vague part of the idea is a visible setting |
| Broker | fills only where the data supports it, after the decision |
| Engine | the same inputs give the same result, every time |
| Metrics | every number comes with its uncertainty |
| Stores | any run can be rerun from its record |
| Backtester | every choice uses the past only |
| Interface | plain language in; pictures, numbers and plain language out |

The parts that run millions of times, the engine and the broker, are written in Rust. Everything else is Python.

---

## The layers, one by one

The rest of this document goes through the layers from the bottom up, starting with the data. A chapter usually covers what the layer does, why it is needed, how it works, and how it is checked.
