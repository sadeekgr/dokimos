use crate::broker::ways::questions::{TradedUnits, SumToSpend, Trade, ShortOfCash, UnitsTraded, UnitsWanted};
use crate::broker::ways::BrokerWays;

// One account: its cash, and the units it holds of each security of a run. The units a trade makes are the broker's
// ways' to say, and so are the fee and the units a sum buys. Each trade pays its fee from the cash.
pub struct Account {
    pub cash: f64,
    pub units: Vec<f64>,
}

impl Account {
    pub fn new(cash: f64, number_of_securities: usize) -> Account {
        Account { cash, units: vec![0.0; number_of_securities] }
    }

    fn units_traded(&self, trade: &Trade, wanted: f64, ways: &BrokerWays) -> UnitsTraded {
        ways.units.units_traded(&UnitsWanted { trade: *trade, wanted, held: self.units[trade.order.security], cash: self.cash })
    }

    // A purchase spends the sum asked, its fee included; where the cash cannot pay it, what the broker's ways say (not
    // enough cash). Where the units are those the sum buys, as they are, it spends that sum to the cent: the cash is
    // lowered by the sum, not by units times the price and the fee, which can differ from it in the last digit. The
    // units bought and the fee are returned.
    pub fn buy_for(&mut self, trade: &Trade, sum: f64, ways: &BrokerWays) -> (f64, f64) {
        let spent = if sum > self.cash { ways.not_enough_cash.trades(&ShortOfCash { trade: *trade, wanted: sum, cash_pays: self.cash }) } else { sum };
        if spent <= 0.0 {
            return (0.0, 0.0);
        }
        let traded = self.units_traded(trade, ways.fees.units_a_sum_buys(&SumToSpend { trade: *trade, sum: spent }), ways);
        let units = traded.units;
        if units <= 0.0 {
            return (0.0, 0.0);
        }
        let fee = ways.fees.fee(&TradedUnits { trade: *trade, units });
        self.cash -= if traded.as_wanted { spent } else { units * trade.price + fee };
        self.units[trade.order.security] += units;
        (units, fee)
    }

    // A purchase of a number of units buys them; where the cash cannot pay them with their fee, what the broker's ways
    // say (not enough cash). The units the whole cash buys, as they are, spend the cash to the cent, as a sum does.
    pub fn buy_units(&mut self, trade: &Trade, wanted: f64, ways: &BrokerWays) -> (f64, f64) {
        let cash_buys = ways.fees.units_a_sum_buys(&SumToSpend { trade: *trade, sum: self.cash });
        let to_buy = if wanted > cash_buys { ways.not_enough_cash.trades(&ShortOfCash { trade: *trade, wanted, cash_pays: cash_buys }) } else { wanted };
        let traded = self.units_traded(trade, to_buy, ways);
        let units = traded.units;
        if units <= 0.0 {
            return (0.0, 0.0);
        }
        let fee = ways.fees.fee(&TradedUnits { trade: *trade, units });
        self.cash -= if to_buy == cash_buys && traded.as_wanted { self.cash } else { units * trade.price + fee };
        self.units[trade.order.security] += units;
        (units, fee)
    }

    // A sale sells the units the sum asked buys at the price, or the units held where that is fewer.
    pub fn sell_for(&mut self, trade: &Trade, sum: f64, ways: &BrokerWays) -> (f64, f64) {
        let units = self.units_traded(trade, sum / trade.price, ways).units.min(self.units[trade.order.security]);
        self.sold(trade, units, ways)
    }

    // A sale of a number of units sells them, or the units held where that is fewer.
    pub fn sell_units(&mut self, trade: &Trade, wanted: f64, ways: &BrokerWays) -> (f64, f64) {
        let units = self.units_traded(trade, wanted.min(self.units[trade.order.security]), ways).units;
        self.sold(trade, units, ways)
    }

    pub fn sell_every_unit(&mut self, trade: &Trade, ways: &BrokerWays) -> (f64, f64) {
        let units = self.units[trade.order.security];
        self.sold(trade, units, ways)
    }

    // No fill leaves the cash below nought: a sale whose fee is more than what it brings in and the cash together is not
    // made.
    fn sold(&mut self, trade: &Trade, units: f64, ways: &BrokerWays) -> (f64, f64) {
        if units <= 0.0 {
            return (0.0, 0.0);
        }
        let fee = ways.fees.fee(&TradedUnits { trade: *trade, units });
        let cash_after = self.cash + (units * trade.price - fee);
        if cash_after < 0.0 {
            return (0.0, 0.0);
        }
        self.cash = cash_after;
        self.units[trade.order.security] -= units;
        (units, fee)
    }

    // Units of a security handed to the account, with nothing paid for them.
    pub fn be_handed(&mut self, security: usize, units: f64) {
        self.units[security] += units;
    }

    pub fn be_paid(&mut self, cash: f64) {
        self.cash += cash;
    }

    // Each unit held becomes the units an event states: two in a split of two for one, none where it is given up.
    pub fn each_unit_becomes(&mut self, security: usize, units_for_each_held: f64) {
        self.units[security] *= units_for_each_held;
    }

    // The account's worth: its cash, and each holding at the price given for it.
    pub fn worth_at(&self, price_of_each_security: &[f64]) -> f64 {
        let mut worth = self.cash;
        for (units, price) in self.units.iter().zip(price_of_each_security) {
            worth += units * price;
        }
        worth
    }
}
