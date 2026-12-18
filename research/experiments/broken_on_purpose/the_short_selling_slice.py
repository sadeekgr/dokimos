# Scratch, not the product. Each break of the new code is made alone, the tests are run, and the file is put back.
# Called with the file its lines are added to, then the names of the breaks to make, or none for all of them; with
# "found" in place of the file, it only says of each break whether its line is found once.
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
LOTS, ACCOUNT, BROKER, ORDERS, RUN, DOOR = "broker/lots.rs", "broker/account.rs", "broker/broker.rs", "broker/orders.rs", "engine/run.rs", "lib.rs"
BY_PERCENTAGE = "broker/models/margin/by_percentage.rs"
NEVER_SOLD_SHORT, ALWAYS_SOLD_SHORT = "broker/models/short_selling/never.rs", "broker/models/short_selling/always.rs"
NEVER_TOGETHER, ALWAYS_TOGETHER = "broker/models/held_and_short_together/never.rs", "broker/models/held_and_short_together/always.rs"
FIXED_FEE, NO_FEE = "broker/models/borrow_fee/fixed.rs", "broker/models/borrow_fee/nothing.rs"
POLICY, SHOWN, HELD_BY_PYTHON = CODE / "decision/execution/market_orders_for_weights.py", CODE / "broker/account.py", CODE / "engine/run.py"
US_RULES = ROOT / "development" / "configs" / "brokers" / "us_rules.json"

OTHER_SIDE_REFUSED = "self.ended(id, if details.buying { REFUSED_AS_ITS_SECURITY_IS_SOLD_SHORT } else { REFUSED_AS_ITS_SECURITY_IS_HELD }.to_string(), false);"
NOT_TIED_UP_AS_A_LOT_IS_OPENED = "let not_tied_up = self.cash + held * (1.0 - for_a_purchase) - short * (1.0 + for_a_short_sale);\n            let it_may_trade"
NOT_TIED_UP_AS_SHOWN = "let not_tied_up = self.account.cash + held * (1.0 - for_a_purchase) - short * (1.0 + for_a_short_sale);\n        let it_may_sell_short"
REQUIRED = "let required = margin.part_while_held(&account) * held + margin.part_while_short(&account) * short;"
IT_MAY_SELL_SHORT = "let it_may_sell_short = self.models.short_selling.it_ever_sells_short() && margin.it_may_sell_short(&account);"
TESTED = "if !buying || anything_is_sold_short || !it_pays(self.cash, price + fee) {"
BOUGHT_BACK = "            self.cash -= price + fee;\n            return Ok(Some(Closed"
HANDED_WHAT_IT_CARRIES = "        fn what_it_carries(&self) -> (f64, f64, f64, f64, bool) {\n            self.run.what_it_carries()"

IN_RUST = [
    ("a lot sold short is taken for a lot held", LOTS, "    pub fn is_sold_short(&self) -> bool {\n        self.units.0 < 0", "    pub fn is_sold_short(&self) -> bool {\n        false"),
    ("the size of a lot sold short is below nought", LOTS, "Thousandths(self.units.0.abs())", "Thousandths(self.units.0)"),
    ("what is sold short is not counted as its lot opens", LOTS, "        if units.0 < 0 {\n            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);\n        }\n        put_among(&mut of_its_security.lots, id);", "        put_among(&mut of_its_security.lots, id);"),
    ("a lot sold short is not counted among those sold short", LOTS, "        self.lots_sold_short += (units.0 < 0) as usize;\n", ""),
    ("a short bought back in part grows", LOTS, "(lot.security, units == lot.size(), lot.is_sold_short(), lot.with_its_sign(units))", "(lot.security, units == lot.size(), lot.is_sold_short(), units)"),
    ("what is bought back stays counted as sold short", LOTS, "        if sold_short {\n            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);\n        }\n        if !all_of_it {", "        if !all_of_it {"),
    ("a lot bought back whole stays counted among those sold short", LOTS, "        self.lots_sold_short -= sold_short as usize;\n        Ok(self.held.remove(&id))", "        Ok(self.held.remove(&id))"),
    ("units split off a lot sold short are held", LOTS, "let split_off = lot.with_its_sign(units);", "let split_off = units;"),
    ("what is split off a short is counted twice as sold short", LOTS, "        if split_off.0 < 0 {\n            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);\n        }\n        Ok(())", "        Ok(())"),
    ("a split turns a lot sold short into a lot held", LOTS, "lot.units = lot.with_its_sign(lot.size().times(units));", "lot.units = lot.size().times(units);"),
    ("after a split nothing is counted as sold short", LOTS, "still_sold_short += if sold_short { lot.size().0 } else { 0 };", "still_sold_short += 0;"),
    ("a lot sold short that an event ends stays counted", LOTS, "            self.lots_sold_short -= sold_short as usize;\n            taken_from(&mut self.of_each_security[security].lots, id);", "            taken_from(&mut self.of_each_security[security].lots, id);"),
    ("the units held leave out those sold short beside them", LOTS, "Thousandths(self.units_of(security).0 + self.units_sold_short_of(security).0)", "self.units_of(security)"),
    ("a lot sold short is said to hold its units", LOTS, 'let holds = if self.is_sold_short() { "is short of" } else { "holds" };', 'let holds = "holds";'),
    ("a short sale for a sum counts a fee in the sum", ACCOUNT, "ToOpen::Money(sum) => Thousandths::at_most(sum / trade.price, step),", "ToOpen::Money(sum) => most_steps_paid_by(sum, trade, step, models),"),
    ("a short sale beside a holding is let through", ACCOUNT, "        let on_the_other_side = if !buying {\n            self.lots.units_held_of(security)\n", "        let on_the_other_side = if !buying {\n            Thousandths(0)\n"),
    ("a purchase beside a short is let through", ACCOUNT, "        } else if anything_is_sold_short {\n            self.lots.units_sold_short_of(security)\n", "        } else if anything_is_sold_short {\n            Thousandths(0)\n"),
    ("the other side is refused though the broker lets both stand", ACCOUNT, "if on_the_other_side.0 > 0 && !models.held_and_short_together.it_is_allowed(&BothSides { security, moment: trade.moment }) {", "if on_the_other_side.0 > 0 {"),
    ("a purchase the cash pays is carried though something is sold short", ACCOUNT, TESTED, "if !buying || !it_pays(self.cash, price + fee) {"),
    ("a short sale is not tested", ACCOUNT, TESTED, "if buying && (anything_is_sold_short || !it_pays(self.cash, price + fee)) {"),
    ("what it is short of is no part of the own money a lot is opened by", ACCOUNT, "let account = OwnMoney { own_money: self.cash + held - short };\n            let (for_a_purchase, for_a_short_sale)", "let account = OwnMoney { own_money: self.cash + held };\n            let (for_a_purchase, for_a_short_sale)"),
    ("the security traded counts at its valuing price as a lot is opened", ACCOUNT, "let (held, short) = self.held_and_short(Some((security, trade.price)), true);\n            let account = OwnMoney { own_money: self.cash + held - short };\n            let (for_a_purchase", "let (held, short) = self.held_and_short(None, true);\n            let account = OwnMoney { own_money: self.cash + held - short };\n            let (for_a_purchase"),
    ("a short sale asks the part for a purchase", ACCOUNT, "let part = if buying { for_a_purchase } else { for_a_short_sale };", "let part = for_a_purchase;"),
    ("what is short ties up only its own sum", ACCOUNT, NOT_TIED_UP_AS_A_LOT_IS_OPENED, "let not_tied_up = self.cash + held * (1.0 - for_a_purchase) - short;\n            let it_may_trade"),
    ("what is short ties up nothing", ACCOUNT, NOT_TIED_UP_AS_A_LOT_IS_OPENED, "let not_tied_up = self.cash + held * (1.0 - for_a_purchase);\n            let it_may_trade"),
    ("the least own money to sell short is not asked", ACCOUNT, "let it_may_trade = buying || models.margin.it_may_sell_short(&account);", "let it_may_trade = true;"),
    ("a short sale not carried is trimmed to what the cash pays", ACCOUNT, "} else if its_own_money_is_what_carries {", "} else if it_may_borrow {"),
    ("a short sale not carried is said as nothing", ACCOUNT, "return if its_own_money_is_what_carries { Opened::NotCarried } else { Opened::Nothing };", "return if it_may_borrow { Opened::NotCarried } else { Opened::Nothing };"),
    ("a short sale's fee is added to what it brings in", ACCOUNT, "            self.cash += price - fee;\n            self.lots.open(id, security, Thousandths(-units.0), step, None)", "            self.cash += price + fee;\n            self.lots.open(id, security, Thousandths(-units.0), step, None)"),
    ("a short sale takes its sum from the cash", ACCOUNT, "            self.cash += price - fee;\n            self.lots.open(id, security, Thousandths(-units.0), step, None)", "            self.cash -= price + fee;\n            self.lots.open(id, security, Thousandths(-units.0), step, None)"),
    ("a short sale opens a lot held", ACCOUNT, "self.lots.open(id, security, Thousandths(-units.0), step, None)", "self.lots.open(id, security, units, step, None)"),
    ("a short bought back adds to the cash", ACCOUNT, BOUGHT_BACK, "            self.cash += price - fee;\n            return Ok(Some(Closed"),
    ("a short bought back pays no fee", ACCOUNT, BOUGHT_BACK, "            self.cash -= price;\n            return Ok(Some(Closed"),
    ("a short the cash does not pay to buy back is not bought back", ACCOUNT, "        if sold_short {\n            let whole_lot = self.lots.close(lot, units)?;", "        if sold_short {\n            if self.cash < price + fee {\n                return Ok(None);\n            }\n            let whole_lot = self.lots.close(lot, units)?;"),
    ("a sale's fee owed forgets what the account is short of", ACCOUNT, "(held_before - price) * (1.0 - while_held) - short * (1.0 + while_short) < 0.0 {", "(held_before - price) * (1.0 - while_held) < 0.0 {"),
    ("a sale's fee owed asks the part for a short sale", ACCOUNT, "models.margin.part_while_short(&account));", "models.margin.part_for_a_short_sale(&account));"),
    ("a lot sold short counts in what is held", ACCOUNT, "            if lot.is_sold_short() {\n                short += lot.size().as_units() * price;", "            if false {\n                short += lot.size().as_units() * price;"),
    ("the percentage for a short sale is taken as a part", BY_PERCENTAGE, "self.percentage_for_a_short_sale / 100.0", "self.percentage_for_a_short_sale"),
    ("while short asks the percentage for a short sale", BY_PERCENTAGE, "self.percentage_while_short / 100.0", "self.percentage_for_a_short_sale / 100.0"),
    ("at the least own money nothing is sold short", BY_PERCENTAGE, "account.own_money >= self.least_own_money_to_sell_short", "account.own_money > self.least_own_money_to_sell_short"),
    ("the least own money to sell short is that to borrow", BY_PERCENTAGE, "account.own_money >= self.least_own_money_to_sell_short", "account.own_money >= self.least_own_money_to_borrow"),
    ("never lets a security be sold short", NEVER_SOLD_SHORT, "_sale: &ShortSale) -> bool {\n        false", "_sale: &ShortSale) -> bool {\n        true"),
    ("never says it sells short", NEVER_SOLD_SHORT, "fn it_ever_sells_short(&self) -> bool {\n        false", "fn it_ever_sells_short(&self) -> bool {\n        true"),
    ("always lets nothing be sold short", ALWAYS_SOLD_SHORT, "_sale: &ShortSale) -> bool {\n        true", "_sale: &ShortSale) -> bool {\n        false"),
    ("always says it never sells short", ALWAYS_SOLD_SHORT, "fn it_ever_sells_short(&self) -> bool {\n        true", "fn it_ever_sells_short(&self) -> bool {\n        false"),
    ("never lets both sides stand", NEVER_TOGETHER, "_of: &BothSides) -> bool {\n        false", "_of: &BothSides) -> bool {\n        true"),
    ("always refuses the other side", ALWAYS_TOGETHER, "_of: &BothSides) -> bool {\n        true", "_of: &BothSides) -> bool {\n        false"),
    ("the borrow fee's percentage is taken as a part", FIXED_FEE, "self.percentage_a_year / 100.0", "self.percentage_a_year"),
    ("a fixed borrow fee says it never charges", FIXED_FEE, "self.percentage_a_year > 0.0", "false"),
    ("a borrow fee of nothing charges a hundredth a year", NO_FEE, "_short: &ShortHeld) -> f64 {\n        0.0", "_short: &ShortHeld) -> f64 {\n        0.01"),
    ("a sale that names no lot is taken where nothing is sold short", BROKER, "if !details.buying && !models.short_selling.it_may_be_sold_short(&ShortSale { security: details.security, moment: details.decided_at }) {", "if false {"),
    ("a lot sold short is closed by selling", BROKER, "Size::Units(units) if (units > 0.0) == held.lot_is_sold_short =>", "Size::Units(units) if units < 0.0 =>"),
    ("the orders that open a lot go before the closes", BROKER, "for opens in [false, true] {", "for opens in [true, false] {"),
    ("a refusal for the other side names the wrong side", BROKER, OTHER_SIDE_REFUSED, "self.ended(id, if details.buying { REFUSED_AS_ITS_SECURITY_IS_HELD } else { REFUSED_AS_ITS_SECURITY_IS_SOLD_SHORT }.to_string(), false);"),
    ("a refusal for the other side is said as not carried", BROKER, OTHER_SIDE_REFUSED, "self.ended(id, REFUSED_AS_NOT_CARRIED.to_string(), false);"),
    ("units handed out to an account that is short open a lot held", BROKER, "let with_their_sign = if units < 0.0 { Thousandths(-how_many.0) } else { how_many };", "let with_their_sign = how_many;"),
    ("the closing orders of a short sale sell", BROKER, "closing_orders_held(*closing_orders, where_taken, !details.buying, &self.types_that_fill)", "closing_orders_held(*closing_orders, where_taken, false, &self.types_that_fill)"),
    ("closing orders stated again for a lot sold short sell", BROKER, "closing_orders_held(*closing_orders, where_taken, sold_short, &self.types_that_fill)", "closing_orders_held(*closing_orders, where_taken, false, &self.types_that_fill)"),
    ("every closing order's level is asked as a purchase's", BROKER, "its_type.model.level(&Side { buying }), types_fill_in(types_that_fill, its_type.name)", "its_type.model.level(&Side { buying: true }), types_fill_in(types_that_fill, its_type.name)"),
    ("a closing order's fill is written as a sale", BROKER, "units: if details.buying { units } else { -units },", "units: -units,"),
    ("a closing order never buys", ORDERS, "buying: entry.units < 0.0,", "buying: false,"),
    ("a closing order always buys", ORDERS, "buying: entry.units < 0.0,", "buying: true,"),
    ("a closing order of a short is for units below nought", ORDERS, "size: Size::Units(-entry.units),", "size: Size::Units(-entry.units.abs()),"),
    ("the fee of a short's closing order is asked for units below nought", ORDERS, "price_shown: shown }, units: units.abs() });", "price_shown: shown }, units });"),
    ("still short at the close is worth what it would be held", ORDERS, "worth[0] = units * bar.prices.close;", "worth[0] = units.abs() * bar.prices.close;"),
    ("an outcome of a short is worth what a sale brings in", ORDERS, "worth[place] = units * traded - models", "worth[place] = units.abs() * traded - models"),
    ("closing orders stated for a lot sold short are told as a sale", RUN, "let (buying, closing_orders) = (sold_short, stated.closing_orders);", "let (buying, closing_orders) = (false, stated.closing_orders);"),
    ("closing orders stated for some units are told with the other sign", RUN, "Some(of_its_units) => Size::Units(if buying { of_its_units } else { -of_its_units }),", "Some(of_its_units) => Size::Units(if buying { -of_its_units } else { of_its_units }),"),
    ("an order for every unit of a lot sold short sells", RUN, "Size::EveryUnit => lot_is_sold_short,", "Size::EveryUnit => false,"),
    ("the lot a short sale still waiting opens is taken for a lot held", RUN, "Some(opens_it) if opens_it.lot.is_none() => Some((opens_it.details.security, !opens_it.details.buying)),", "Some(opens_it) if opens_it.lot.is_none() => Some((opens_it.details.security, false)),"),
    ("a lot named is always taken for a lot held", RUN, "return Some((held.security, held.is_sold_short()));", "return Some((held.security, false));"),
    ("a broker that sells short needs no rate", RUN, "let it_may_come_to_owe_cash = models.margin.lends() || models.short_selling.it_ever_sells_short();", "let it_may_come_to_owe_cash = models.margin.lends();"),
    ("the borrow fee is never charged", RUN, "            if self.account.lots.anything_is_sold_short() {\n                self.shorts_charged_for(last_charged_at, instant);", "            if false {\n                self.shorts_charged_for(last_charged_at, instant);"),
    ("the borrow fee counts from the first decision each day", RUN, "self.shorts_charged_for(last_charged_at, instant);", "self.shorts_charged_for(self.first_decision, instant);"),
    ("the borrow fee is paid to the account", RUN, "                self.account.cash -= fee;\n                self.shorts_have_cost += fee;", "                self.account.cash += fee;\n                self.shorts_have_cost += fee;"),
    ("what shorts have cost is not counted", RUN, "                self.shorts_have_cost += fee;\n", ""),
    ("the borrow fee is listed above nought", RUN, "self.replayed.borrow_fees_paid.push((instant, security, -fee));", "self.replayed.borrow_fees_paid.push((instant, security, fee));"),
    ("the borrow fee over a year of 365 days", RUN, "(instant - last_charged_at) as f64 / YEAR_OF_360_DAYS;", "(instant - last_charged_at) as f64 / (YEAR_OF_360_DAYS * 365.0 / 360.0);"),
    ("the borrow fee is of the units and not of their worth", RUN, "let fee = worth * self.models.borrow_fee.rate_charged(", "let fee = sold_short.as_units() * self.models.borrow_fee.rate_charged("),
    ("with no rate named a short is never charged for", RUN, "if self.cash_rate.is_empty() && !self.models.borrow_fee.it_ever_charges() {", "if self.cash_rate.is_empty() {"),
    ("what is required leaves out what is short", RUN, REQUIRED, "let required = margin.part_while_held(&account) * held;"),
    ("what is required of a short asks the part for a short sale", RUN, REQUIRED, "let required = margin.part_while_held(&account) * held + margin.part_for_a_short_sale(&account) * short;"),
    ("what is shown as not tied up leaves out what is short", RUN, NOT_TIED_UP_AS_SHOWN, "let not_tied_up = self.account.cash + held * (1.0 - for_a_purchase);\n        let it_may_sell_short"),
    ("what is shown as not tied up counts a short at its own sum", RUN, NOT_TIED_UP_AS_SHOWN, "let not_tied_up = self.account.cash + held * (1.0 - for_a_purchase) - short;\n        let it_may_sell_short"),
    ("it is shown that it may sell short at any broker", RUN, IT_MAY_SELL_SHORT, "let it_may_sell_short = margin.it_may_sell_short(&account);"),
    ("it is shown that it may sell short whatever its own money", RUN, IT_MAY_SELL_SHORT, "let it_may_sell_short = self.models.short_selling.it_ever_sells_short();"),
    ("the own money shown counts what is short as held", RUN, "OwnMoney { own_money: self.account.cash + held - short }, &self.models.margin)", "OwnMoney { own_money: self.account.cash + held + short }, &self.models.margin)"),
    ("an account short of a security is paid its dividend", RUN, "let cash = held.as_units() * event.cash_for_each_held;", "let cash = held.as_units().abs() * event.cash_for_each_held;"),
    ("an account short of a security is handed what a holder is", RUN, "self.broker.handed_out(self.last_id, other, held.as_units() * event.units_of_another,", "self.broker.handed_out(self.last_id, other, held.as_units().abs() * event.units_of_another,"),
    ("an account short of a security is owed the worth of what is handed out", RUN, "let worth = held.as_units() * event.units_of_another * event.price_of_one_of_them;", "let worth = held.as_units().abs() * event.units_of_another * event.price_of_one_of_them;"),
    ("the parts for a purchase and for a short sale are handed over in the other order", DOOR, HANDED_WHAT_IT_CARRIES, "        fn what_it_carries(&self) -> (f64, f64, f64, f64, bool) {\n            let (required, not_tied_up, for_a_purchase, for_a_short_sale, it_may_sell_short) = self.run.what_it_carries();\n            (required, not_tied_up, for_a_short_sale, for_a_purchase, it_may_sell_short)"),
    ("what shorts have cost says what loans have cost", DOOR, "        fn shorts_have_cost(&self) -> f64 {\n            self.run.shorts_have_cost()", "        fn shorts_have_cost(&self) -> f64 {\n            self.run.loans_have_cost()"),
]
IN_PYTHON = [
    ("the room to sell short asks the part for a purchase", SHOWN, "most_it_opens(carried.not_tied_up, carried.part_for_a_short_sale) if carried.it_may_sell_short else 0.0", "most_it_opens(carried.not_tied_up, carried.part_for_a_purchase) if carried.it_may_sell_short else 0.0"),
    ("the room to sell short whether or not it may", SHOWN, "most_it_opens(carried.not_tied_up, carried.part_for_a_short_sale) if carried.it_may_sell_short else 0.0", "most_it_opens(carried.not_tied_up, carried.part_for_a_short_sale)"),
    ("the borrow fees are left out of the balance", SHOWN, '        borrow_fees_paid.select((pl.col("moment") + 1).alias("moment"), pl.lit(None, dtype=pl.UInt32).alias("security"), pl.lit(0.0).alias("units"), "cash"),\n', ""),
    ("a short sale's closing orders are checked as a purchase's", HELD_BY_PYTHON, "sells = (self.units or self.money or 0) < 0", "sells = False"),
    ("a short sale with its stop-loss at its take-profit is let through", HELD_BY_PYTHON, "if self.stop_loss <= self.take_profit if sells else self.stop_loss >= self.take_profit:", "if self.stop_loss < self.take_profit if sells else self.stop_loss >= self.take_profit:"),
    ("a weight below nought is refused", POLICY, "if not -math.inf < weight < math.inf:", "if not 0.0 <= weight < math.inf:"),
    ("a short sale is sized by the part for a purchase", POLICY, "part = for_a_purchase if buying else for_a_short_sale", "part = for_a_purchase"),
    ("a short sale is sized where the account may sell nothing short", POLICY, "most = most_it_opens(not_tied_up, part) if buying or carried.it_may_sell_short else 0.0", "most = most_it_opens(not_tied_up, part)"),
    ("a short sale is ordered as a purchase", POLICY, "units=(thousandths if buying else -thousandths) / 1_000", "units=thousandths / 1_000"),
    ("a lot is opened while the other side stands", POLICY, "if left > 0.0 and none_is_left_on_the_other_side:", "if left > 0.0:"),
    ("more units wanted never buy back a short", POLICY, "if wanted < 0.0 or units < 0.0:", "if wanted < 0.0:"),
    ("closes take the lots of either side", POLICY, "        if (lot.units < 0.0) != sold_short:\n            continue\n", ""),
    ("a part of a short is closed by selling", POLICY, "units=(amount if sold_short else -amount) / 1_000", "units=-amount / 1_000"),
    ("buying a short back frees the part for a purchase", POLICY, "not_tied_up += (for_a_short_sale if wanted > 0.0 else for_a_purchase) * (closed / 1_000 * price)", "not_tied_up += for_a_purchase * (closed / 1_000 * price)"),
    ("a short sale on its way ties up nothing", POLICY, "total += (carried.part_for_a_short_sale if opens else -carried.part_for_a_purchase) * bought", "total += (0.0 if opens else -carried.part_for_a_purchase) * bought"),
    ("a close of a short on its way frees nothing", POLICY, "total += (-carried.part_for_a_purchase if opens else carried.part_for_a_short_sale) * bought", "total += (-carried.part_for_a_purchase if opens else 0.0) * bought"),
    ("every unit of a short on its way counts as sold", POLICY, "total -= units_of_the_lot_it_closes(order, account)", "total -= abs(units_of_the_lot_it_closes(order, account))"),
    ("the US rules ask 30% for a short sale", US_RULES, '"percentage_for_a_short_sale": 50', '"percentage_for_a_short_sale": 30'),
    ("the US rules ask 25% while short", US_RULES, '"percentage_while_short": 30', '"percentage_while_short": 25'),
    ("the US rules let any account sell short", US_RULES, '"least_own_money_to_sell_short": 2000', '"least_own_money_to_sell_short": 0'),
    ("the US rules sell nothing short", US_RULES, '"short_selling": "always"', '"short_selling": "never"'),
]


def output_of(command, folder):
    done = subprocess.run(command, cwd=folder, env=ENVIRONMENT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.stdout + done.stderr


def failing(output, marker):
    return [line.strip()[:150] for line in output.splitlines() if marker in line][:3]


def python_tests():
    output = output_of([PYTHON, "-m", "pytest", "development/tests/dokimos", "-x", "-q", "-p", "no:cacheprovider"], ROOT)
    return failing(output, "FAILED"), output.strip().splitlines()[-1][:120]


def broken_in_rust(path, old, new):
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


def broken_in_python(file, old, new):
    text = file.read_text(encoding="utf-8")
    if text.count(old) != 1:
        return f"NOT MADE: its line is found {text.count(old)} times"
    file.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    try:
        failed, last = python_tests()
        return ("caught in Python: " + " | ".join(failed)) if failed else f"NOT CAUGHT ({last})"
    finally:
        file.write_text(text, encoding="utf-8", newline="\n")


def found():
    for name, path, old, new in IN_RUST:
        print(f"{name}: found {(CODE / path).read_text(encoding='utf-8').count(old)} times")
    for name, file, old, new in IN_PYTHON:
        print(f"{name}: found {file.read_text(encoding='utf-8').count(old)} times")


def main():
    if sys.argv[1] == "found":
        return found()
    wanted = set(sys.argv[2:])
    with open(sys.argv[1], "a", encoding="utf-8") as log:
        for name, path, old, new in IN_RUST:
            if wanted and name not in wanted:
                continue
            line = f"{name}: {broken_in_rust(path, old, new)}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()
        built = output_of([MATURIN, "develop", "--release"], INFRASTRUCTURE)
        print("the core as it is written, built again:", "Installed dokimos" in built, flush=True)
        for name, file, old, new in IN_PYTHON:
            if wanted and name not in wanted:
                continue
            line = f"{name}: {broken_in_python(file, old, new)}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()


main()
