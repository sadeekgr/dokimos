# DOKIMOS

A research lab for trading ideas: an idea in plain words becomes a strategy, backtests on information as it was known at each moment, and comparisons. This file holds the standing instructions for Claude, not a plan.

## The plan

- The plan, complete and official, is only `archive/PLAN.md`. Read the section a task touches before working on it, and the lessons for its stage (§28).
- Say so at once when a request, a proposal or a finding goes against the plan, the owner's or Claude's own: name the decision before anything is done about it.
- The plan states only what is wanted now. When a decision changes it is rewritten to say the new thing, with no history and no "amended" notes; a warning worth keeping is written as part of the plan as it stands.
- Build order: stages 0 to 7 (§25).

## Where things live

- `research/`: what is undecided or being researched. Prototypes and experiments go in `research/experiments/`.
- `development/`: the product only, once its design is settled, organised by concept: each folder one part that means something, never a folder that only wraps another. Its tests are in `development/tests/`, laid out as the product (D86). No placeholder code, no empty folders, but for the folders of `development/pipeline/` (§22). A file is created only when it is written.
- `archive/infrastructure/`: setup and build files, and the one environment: `.venv/`, `requirements.txt` (exact versions), `.env` (keys, git-ignored, never read), `.env.example` (names only).
- `archive/data/` (git-ignored), data files only: `raw/` as downloaded, with the hand-made files in `raw/manual/` and `raw/sp500_membership.csv`; `refined/sp500/` and `refined/macro/` (§23, §24); `gold/`, for a later set; `working_copy/`, the copies of the runs under way (§10). Raw files and hand-entered records change only at the owner's word; the build replaces its own set (D103).
- `archive/docs/dokimos_explained.md`: what DOKIMOS is and how and why it works, for readers outside the project. It stands on its own: no reference to the plan, no build status. A layer gets its chapter when it is built.

## Current work

PLAN §25 is the one place that says what is built. In short:
- **Built:** the refined dataset and its pipeline (stage 1); the part of the information layer the engine reads (stage 2); the engine and the broker (stage 3), in `development/dokimos/`.
- **Under way:** the groundwork before stage 4 (§25.6). Its first step, 0.1, the engine on one clock, is built: each price counts from the moment its table states it known; an order gets the first price made after it, the closing auction's among them (§13.3); a cancel or an expiry ends an order once every price made before it is known; a purchase the cash does not pay is refused whole (§13.4); orders fill only on a market that states its sessions, one that never closes as always open (§8.2); and a decision states a lot's closing orders again (§13.5). A run costs what it cost before the step, but for one run (§14.12, §26.10). Its second, 0.2, the names, is built too: a weight; a model of the broker, its question and its settings; closing orders; and each rate or cost written as a percentage, named so. Step 1 is built as well: a file of a set is known by a fingerprint of its rows, not of its bytes (§9.4). So is step 2: a model's setting takes a number with its unit, a text, a name among a few, a model or a list of models, and a profile says itself back in words (§13.11). Of step 3, the account, slices 3.0 and 3.1 are built: every security states its currency, and a run in another is refused (§14.3); and a broker may lend: one test holds the account, an order it cannot carry is refused whole, a loan costs interest as each day starts, a run that borrows at the run's rate names one, and the strategy is shown what it has borrowed, what is required and the room left, by which a weight's purchases are sized (§14.3, §14.4). Slice 3.2, short selling, is under way: a lot sold short, the one test on both sides, the borrow fee, events while short and a weight below nought are built; closing orders for a short, the replays drawn by chance, the plain loop on the real set, the breaks and the write-up are left (§25.6).
- **The owner's to decide:** how a weight is sized, in units or in money (§26.10). Sized in units for all the cash at the price shown, a purchase is refused whenever its price comes higher, and sized for all the broker lends, whenever it comes lower (§12.5, §25.6).
- **Where the work is written up:** `research/handover_to_a_new_conversation.md` says where slice 3.2 stands, what is left in order, the decisions that stand and how the owner works: read it first, and delete it once the slice is built. `research/experiments/engine_on_one_clock/the_runs_against_the_product_before.md` holds the runs set against the product before the step, each difference traced; `research/plan_of_changes.md` the research behind each step.

## Commands

- Python: `archive/infrastructure/.venv/Scripts/python.exe`. A library is added only when code uses it, pinned in `requirements.txt` with its exact version; nothing is installed or downloaded without the owner's word.
- From `archive/infrastructure`, the Rust tests: `VIRTUAL_ENV="$(pwd)/.venv" PYO3_PYTHON="$(pwd)/.venv/Scripts/python.exe" cargo test --release --offline`; the core rebuilt: `.venv/Scripts/maturin.exe develop --release`.
- From the root, the Python tests, about two minutes: `archive/infrastructure/.venv/Scripts/python.exe -m pytest development/tests -q -p no:cacheprovider`.

## Working with the owner

- **Explain as to a stranger** who is hearing of the work for the first time. Start from what the thing is and what it is for, in everyday words. Say each thing in full before using its name. A label made up during the work is explained or not used. Every number comes with its unit and what it counts. An example with real numbers comes before the rule it shows.
- **Design from the roots.** The owner leaves the design choices to Claude: test the options, measure, and take the cleanest. Be ready to change a design fundamentally where that leaves fewer special cases; no patchwork unless it is clean and there is good reason for it.
- **Part by part.** Each part is shown with a case worked out by hand, its tests, deliberate breaks of the new code, and every test run.
- **Tests** that state a wrong assumption change to the current reality, worked out by hand. An assertion is never loosened to make it pass. A test that shows a fault in the core: the core is fixed at its root.
- **Answer questions** fully and plainly, how it works now and why, before acting.

## Conventions

- Rust for what runs millions of times and whose meaning is settled; Python for downloads, a strategy's side, metrics and reports (§21).
- Polars, not pandas. Sort explicitly before anything depends on row order.
- Time is integer nanoseconds in UTC; a day is stored as a date. Every value has a known time, and nothing reads a value before it was known (§8).
- Data is corrected in place; nothing doubtful is silently fixed or dropped.
- No linters or type checkers (D57). Checks inform, they never gate.
- No nested functions, lambdas or closures, in Python or Rust, scratch included.
- Docs in plain words, short sentences; numbers with their source.
- Names say what the thing is or gives, with no article in front (D112).
- A comment only where it is really needed: to state an assumption a reader could not see, or what would confuse from the code alone. It stands on its own and never points to the plan, a decision, research or a conversation.

## Working rules (PLAN §19)

1. Implement the note literally. Turn every ambiguity into a parameter or variant with a default and a range; ask only when that is not possible. Store the note with the strategy.
2. Record where every parameter value came from.
3. Build from existing parts; add missing capabilities as plugins with their tests; never edit the core to make a strategy work.
4. Written code uses only what it is handed: it opens no file and reads no data by itself.
5. Record every run in the backtest store.
6. Report results plainly, with the baselines, uncertainty bands and the counts of bars that cannot tell.

## Git

Never commit, push or switch branches; stage files only when asked.
