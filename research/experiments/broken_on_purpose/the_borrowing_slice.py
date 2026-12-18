# Scratch, not the product. Each break of the new code is made alone, the tests are run, and the file is put back.
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("C:/Users/sadee/Documents/Project Vxlka/projects/dokimos")
CODE = ROOT / "development" / "dokimos"
INFRASTRUCTURE = ROOT / "archive" / "infrastructure"
PYTHON = str(INFRASTRUCTURE / ".venv" / "Scripts" / "python.exe")
MATURIN = str(INFRASTRUCTURE / ".venv" / "Scripts" / "maturin.exe")
ENVIRONMENT = {**os.environ, "VIRTUAL_ENV": str(INFRASTRUCTURE / ".venv"), "PYO3_PYTHON": PYTHON}
ACCOUNT, RUN = "broker/account.rs", "engine/run.rs"
BY_PERCENTAGE, AT_THE_RATE, NOTHING = "broker/models/margin/by_percentage.rs", "broker/models/loan_interest/at_the_rate.rs", "broker/models/loan_interest/nothing.rs"
POLICY, SHOWN = "decision/execution/market_orders_for_weights.py", "broker/account.py"

IN_RUST = [
    ("what is held ties up nothing", ACCOUNT, "let free = self.cash + held * (1.0 - part);", "let free = self.cash + held;"),
    ("only a part of the fee from its own money", ACCOUNT, "if !it_pays(free, part * price + fee) {", "if !it_pays(free, part * (price + fee)) {"),
    ("the security traded valued at its valuing price", ACCOUNT, "let held = self.worth_held(Some((trade.order.security, trade.price)), true);\n            let part", "let held = self.worth_held(None, true);\n            let part"),
    ("a purchase asks the part while held", ACCOUNT, "let part = models.margin.part_for_a_purchase(&OwnMoney { own_money: self.cash + held });", "let part = models.margin.part_while_held(&OwnMoney { own_money: self.cash + held });"),
    ("the least own money measured on the cash alone", ACCOUNT, "let part = models.margin.part_for_a_purchase(&OwnMoney { own_money: self.cash + held });", "let part = models.margin.part_for_a_purchase(&OwnMoney { own_money: self.cash });"),
    ("it may borrow whatever the part", ACCOUNT, "it_may_borrow = part < 1.0;", "it_may_borrow = true;"),
    ("a loan is never written down", ACCOUNT, "self.cash = if it_may_borrow { self.cash - (price + fee) } else { (self.cash - (price + fee)).max(0.0) };", "self.cash = (self.cash - (price + fee)).max(0.0);"),
    ("not carried said as nothing", ACCOUNT, "return if it_may_borrow { Purchased::NotCarried } else { Purchased::Nothing };", "return Purchased::Nothing;"),
    ("the most steps carried forgets the fee", ACCOUNT, "        if it_pays(free, part * price + fee) {\n            carried = middle;", "        if it_pays(free, part * price) {\n            carried = middle;"),
    ("one step fewer than the most", ACCOUNT, "    Thousandths(carried * step.0)\n}", "    Thousandths((carried - 1).max(0) * step.0)\n}"),
    ("trimmed to what the cash pays though it may borrow", ACCOUNT, "let can_carry = if it_may_borrow { most_steps_carried(free, part, trade, step, wanted_units, models) } else { most_steps_paid_by(self.cash, trade, step, models) };", "let can_carry = most_steps_paid_by(self.cash, trade, step, models);"),
    ("a close counts all that is held as lent", ACCOUNT, "if part >= 1.0 || self.cash + (price - fee) + held_after * (1.0 - part) < 0.0 {", "if part >= 1.0 || self.cash + (price - fee) + held_after < 0.0 {"),
    ("a close asks the part for a purchase", ACCOUNT, "let part = models.margin.part_while_held(&OwnMoney { own_money: self.cash + held_after + price });", "let part = models.margin.part_for_a_purchase(&OwnMoney { own_money: self.cash + held_after + price });"),
    ("a close that brings in money is tested too", ACCOUNT, "if price - fee < 0.0 && self.cash + (price - fee) < 0.0 {", "if self.cash + (price - fee) < 0.0 {"),
    ("a close counts what it sells as still held", ACCOUNT, "let held_after = self.worth_held(Some((trade.order.security, trade.price)), true) - price;", "let held_after = self.worth_held(Some((trade.order.security, trade.price)), true);"),
    ("at the least own money nothing is lent", BY_PERCENTAGE, "if account.own_money < self.least_own_money_to_borrow { 1.0 }", "if account.own_money <= self.least_own_money_to_borrow { 1.0 }"),
    ("a percentage taken as a part", BY_PERCENTAGE, "{ 1.0 } else { percentage / 100.0 }", "{ 1.0 } else { percentage }"),
    ("while held asks the percentage for a purchase", BY_PERCENTAGE, "self.part_of(self.percentage_while_held, account)", "self.part_of(self.percentage_for_a_purchase, account)"),
    ("the model says it lends nothing", BY_PERCENTAGE, "self.percentage_for_a_purchase < 100.0 || self.percentage_while_held < 100.0", "false"),
    ("the least own money is not asked", BY_PERCENTAGE, "if account.own_money < self.least_own_money_to_borrow { 1.0 }", "if false { 1.0 }"),
    ("what the broker adds is left out", AT_THE_RATE, "(costing.rate + self.added_percentage_a_year / 100.0).max(0.0)", "costing.rate.max(0.0)"),
    ("what the broker adds taken as a part", AT_THE_RATE, "(costing.rate + self.added_percentage_a_year / 100.0).max(0.0)", "(costing.rate + self.added_percentage_a_year).max(0.0)"),
    ("at the rate says it needs no rate", AT_THE_RATE, "fn counts_from_the_run_s_rate(&self) -> bool {\n        true", "fn counts_from_the_run_s_rate(&self) -> bool {\n        false"),
    ("nothing charges the rate", NOTHING, "_costing: &LoanCosting) -> f64 {\n        0.0", "_costing: &LoanCosting) -> f64 {\n        _costing.rate"),
    ("nothing says it needs a rate", NOTHING, "fn counts_from_the_run_s_rate(&self) -> bool {\n        false", "fn counts_from_the_run_s_rate(&self) -> bool {\n        true"),
    ("a loan costs nothing", RUN, "    if cash == 0.0 {\n        return 0.0;", "    if cash <= 0.0 {\n        return 0.0;"),
    ("a loan costs what cash earns", RUN, "models.loan_interest.rate_charged(&LoanCosting { moment: begins, loan: -cash, rate: *rate })", "models.cash_interest.rate_paid(&CashEarning { moment: begins, cash, rate: *rate })"),
    ("what loans have cost counted below nought", RUN, "                if interest < 0.0 {\n                    self.loans_have_cost -= interest;", "                if interest < 0.0 {\n                    self.loans_have_cost += interest;"),
    ("what cash earned taken off what loans have cost", RUN, "                if interest < 0.0 {\n                    self.loans_have_cost -= interest;", "                if interest != 0.0 {\n                    self.loans_have_cost -= interest;"),
    ("a run with no rate is not refused", RUN, "if settings.cash_rate.is_empty() && models.margin.lends() && models.loan_interest.counts_from_the_run_s_rate() {", "if false {"),
    ("what is required takes the part for a purchase", RUN, "(self.models.margin.part_while_held(&account) * held, room)", "(part * held, room)"),
    ("the room is the own money not tied up", RUN, "            free / part\n", "            free\n"),
    ("the room may be below nought", RUN, "        let room = if free <= 0.0 {\n            0.0", "        let room = if false {\n            0.0"),
    ("the room is the cash", RUN, "        let free = self.account.cash + held * (1.0 - part);\n        let room", "        let free = self.account.cash;\n        let room"),
    ("not carried said as the cash not paying", "broker/broker.rs", "self.ended(id, REFUSED_AS_NOT_CARRIED.to_string(), false);", "self.ended(id, REFUSED_FOR_CASH.to_string(), false);"),
    ("what is required and the room handed over in the other order", "lib.rs", "        fn required_and_room(&self) -> (f64, f64) {\n            self.run.required_and_room()", "        fn required_and_room(&self) -> (f64, f64) {\n            let (required, room) = self.run.required_and_room();\n            (room, required)"),
]
REQUIRED_READ = '    def required(self):\n        read = self.read_as_it_stands()\n        if "required and room" not in read:\n            read["required and room"] = self.run.required_and_room()\n        return read["required and room"]'
IN_PYTHON = [
    ("what is borrowed is the cash turned round", CODE / SHOWN, "return max(-self.cash, 0.0)", "return -self.cash"),
    ("what is required says the room", CODE / SHOWN, REQUIRED_READ + "[0]", REQUIRED_READ + "[1]"),
    ("a weight sized by the cash", CODE / POLICY, "room = account.room + cash_of_orders_waiting(waiting, account)", "room = account.cash + cash_of_orders_waiting(waiting, account)"),
    ("a weight above one refused", CODE / POLICY, "if not 0.0 <= weight < math.inf:", "if not 0.0 <= weight <= 1.0:"),
    ("a weight that is no number let through", CODE / POLICY, "if not 0.0 <= weight < math.inf:", "if weight < 0.0:"),
    ("closes add nothing to the room", CODE / POLICY, "                room += closed / 1_000 * price\n", ""),
    ("purchases take nothing from the room", CODE / POLICY, "                room -= thousandths / 1_000 * price\n", ""),
    ("the US rules lend to any account", ROOT / "development" / "configs" / "brokers" / "us_rules.json", '"least_own_money_to_borrow": 2000', '"least_own_money_to_borrow": 0'),
    ("the US rules require 30% while held", ROOT / "development" / "configs" / "brokers" / "us_rules.json", '"percentage_while_held": 25', '"percentage_while_held": 30'),
]


def output_of(command, folder):
    done = subprocess.run(command, cwd=folder, env=ENVIRONMENT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.stdout + done.stderr


def failing(output, marker):
    return [line.strip()[:150] for line in output.splitlines() if marker in line][:3]


def python_tests():
    output = output_of([PYTHON, "-m", "pytest", "development/tests/dokimos", "-x", "-q", "-p", "no:cacheprovider"], ROOT)
    return failing(output, "FAILED"), output.strip().splitlines()[-1][:120]


def broken_in_rust(name, path, old, new):
    file = CODE / path
    text = file.read_text(encoding="utf-8")
    if text.count(old) != 1:
        return f"NOT MADE: its line is found {text.count(old)} times"
    file.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    try:
        output = output_of(["cargo", "test", "--release", "--offline"], INFRASTRUCTURE)
        if "could not compile" in output:
            return "DOES NOT COMPILE: " + " | ".join(failing(output, "error"))
        if "test result: FAILED" in output:
            return "caught in Rust: " + " | ".join(failing(output, "... FAILED"))
        built = output_of([MATURIN, "develop", "--release"], INFRASTRUCTURE)
        if "Installed dokimos" not in built:
            return "THE CORE WAS NOT BUILT: " + built[-200:]
        failed, last = python_tests()
        return ("caught in Python: " + " | ".join(failed)) if failed else f"NOT CAUGHT ({last})"
    finally:
        file.write_text(text, encoding="utf-8", newline="\n")


def broken_in_python(name, file, old, new):
    text = file.read_text(encoding="utf-8")
    if text.count(old) != 1:
        return f"NOT MADE: its line is found {text.count(old)} times"
    file.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    try:
        failed, last = python_tests()
        return ("caught in Python: " + " | ".join(failed)) if failed else f"NOT CAUGHT ({last})"
    finally:
        file.write_text(text, encoding="utf-8", newline="\n")


def main():
    wanted = set(sys.argv[2:])
    with open(sys.argv[1], "a", encoding="utf-8") as log:
        for name, path, old, new in IN_RUST:
            if wanted and name not in wanted:
                continue
            line = f"{name}: {broken_in_rust(name, path, old, new)}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()
        built = output_of([MATURIN, "develop", "--release"], INFRASTRUCTURE)
        print("the core as it is written, built again:", "Installed dokimos" in built, flush=True)
        for name, file, old, new in IN_PYTHON:
            if wanted and name not in wanted:
                continue
            line = f"{name}: {broken_in_python(name, file, old, new)}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()


main()
