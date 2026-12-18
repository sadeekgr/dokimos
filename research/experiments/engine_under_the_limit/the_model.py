# An experiment, not the product. What the scripts of this folder share: how the model is built and loaded.
#
# The model is a copy of the core (this folder's development/dokimos/, built with this folder's archive/infrastructure/)
# with the engine changed: the market is replayed in its own order, as the product's core replays it, but never further
# than what is known. One file holds the bars, engine/tape.rs, and nothing else in the engine can read them. It is asked
# with a date and a moment of knowledge, and hands out only the bars that had ended by the date and whose prices are
# known by the moment. Before a decision is asked, the engine replays what the market did before it as far as its prices
# are known by then; what is not known yet waits, and everything dated after it waits behind it.
#
# The model is built beside the product and never installed. To build it, from this folder's archive/infrastructure/,
# with CARGO_TARGET_DIR set to a folder outside the project and PYO3_PYTHON to the project's Python:
#   cargo build --release --offline
# and the file it writes, <CARGO_TARGET_DIR>/release/_core.dll, is the model. Its path is given to each script.
#   cargo test --release --offline
# runs its tests in Rust, the gate's own among them (this folder's development/tests/dokimos/engine/tape.rs).
#
# When a bar's prices are known is its dataset's to state, a bar's first price and its other prices each. The model is
# told by its own engine/run.py (this folder's development/dokimos/engine/run.py), which is the product's file with one
# argument more, read from the dataset's description. The product's own engine/run.py tells the core nothing of it.
# Then a bar's other prices count as known as the bar ends, and its first price as one switch says, read from the
# environment as a run starts: unset, as the bar ends; with DOKIMOS_MODEL_FIRST_PRICE_KNOWN=as_its_bar_starts, as the
# bar starts, which is what the product's core takes for granted of every bar.
#
# The scripts of this folder, each set against the product's core:
#   on_the_two_pinned_runs.py                    the two fixed runs on the real set, three ways, and the time each takes
#   on_replays_drawn_by_chance.py                1,200 replays, in three groups
#   one_replay_side_by_side.py                   one of those replays, with everything that differs
#   on_two_worlds_alike_in_what_is_known.py      pairs of worlds that differ only in what is not yet known
#   on_two_histories.py                          two histories that differ in one bar, and what a decision is shown in each
#   on_a_test_that_contradicts_its_dataset.py    one line of the product's tests, looked at closely
#   the_model_in_the_tests.py                    the product's own tests, run against the model
#   when_a_day_s_prices_are_known.py             what the refined set states of a day's first and last price
#   how_long_until_a_day_s_prices_are_all_known.py   the same, for the last of many securities
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))
sys.path.insert(0, str(ROOT / "development" / "tests" / "dokimos" / "broker"))
sys.path.insert(0, str(ROOT / "development" / "tests" / "dokimos" / "engine"))


# The built model, loaded as a module of its own beside the product's core. A core is loaded from a file whose name
# ends in .pyd, so the built file is copied beside itself under that name first.
def model_loaded_from(built):
    built = Path(built)
    as_a_module = built.with_name("_core.pyd")
    if not as_a_module.exists() or as_a_module.stat().st_mtime < built.stat().st_mtime:
        as_a_module.write_bytes(built.read_bytes())
    spec = importlib.util.spec_from_file_location("_core", as_a_module)
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    return model


# The model's own engine/run.py, loaded under a name. It is the product's file but for one thing: it tells the core when
# the prices of the bars are known, as the dataset's description states it. Under the name of the product's module it
# takes that module's place for whatever is imported after. Under another name it stands beside the product's, and then
# takes the product's classes for its own, so that a decision made with the product's classes is known to it.
def the_model_s_run(name, beside=None):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "development" / "dokimos" / "engine" / "run.py")
    told = importlib.util.module_from_spec(spec)
    sys.modules[name] = told
    spec.loader.exec_module(told)
    if beside is not None:
        told.Order, told.Decided, told.DecidedInTheRun, told.CashRate = beside.Order, beside.Decided, beside.DecidedInTheRun, beside.CashRate
    return told


# Runs something with the model in the place of the product's core, in the modules that call the core, and puts the
# product's core back.
class TheModelInPlaceOfTheCore:
    def __init__(self, model, *modules):
        self.model, self.modules, self.cores = model, modules, []

    def __enter__(self):
        self.cores = [module._core for module in self.modules]
        for module in self.modules:
            module._core = self.model

    def __exit__(self, *raised):
        for module, core in zip(self.modules, self.cores):
            module._core = core
