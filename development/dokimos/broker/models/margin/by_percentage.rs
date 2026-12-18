use super::Margin;
use crate::broker::models::questions::OwnMoney;
use crate::broker::models::{Setting, Values, Model};

pub struct ByPercentage {
    percentage_for_a_purchase: f64,
    percentage_while_held: f64,
    least_own_money_to_borrow: f64,
    percentage_for_a_short_sale: f64,
    percentage_while_short: f64,
    least_own_money_to_sell_short: f64,
}

const MOST_FOR_A_SHORT: f64 = 1_000.0;

impl Model for ByPercentage {
    const NAME: &'static str = "by_percentage";
    const SETTINGS: &'static [Setting] = &[
        Setting::percentage("percentage_for_a_purchase", 100.0, "% of what is held from its own money as a purchase is made"),
        Setting::percentage("percentage_while_held", 100.0, "% of what is held from its own money while it is held"),
        Setting::nought_or_more("least_own_money_to_borrow", 0.0, "of its own money at the least to borrow"),
        Setting::number("percentage_for_a_short_sale", 100.0, 0.0, MOST_FOR_A_SHORT, "% of what is short from its own money as a short sale is made"),
        Setting::number("percentage_while_short", 100.0, 0.0, MOST_FOR_A_SHORT, "% of what is short from its own money while it is short"),
        Setting::nought_or_more("least_own_money_to_sell_short", 0.0, "of its own money at the least to sell short"),
    ];

    fn built(values: &Values) -> ByPercentage {
        ByPercentage {
            percentage_for_a_purchase: values.number("percentage_for_a_purchase"),
            percentage_while_held: values.number("percentage_while_held"),
            least_own_money_to_borrow: values.number("least_own_money_to_borrow"),
            percentage_for_a_short_sale: values.number("percentage_for_a_short_sale"),
            percentage_while_short: values.number("percentage_while_short"),
            least_own_money_to_sell_short: values.number("least_own_money_to_sell_short"),
        }
    }
}

impl ByPercentage {
    fn part_of_what_is_held(&self, percentage: f64, account: &OwnMoney) -> f64 {
        if account.own_money < self.least_own_money_to_borrow { 1.0 } else { percentage / 100.0 }
    }
}

impl Margin for ByPercentage {
    fn part_for_a_purchase(&self, account: &OwnMoney) -> f64 {
        self.part_of_what_is_held(self.percentage_for_a_purchase, account)
    }

    fn part_while_held(&self, account: &OwnMoney) -> f64 {
        self.part_of_what_is_held(self.percentage_while_held, account)
    }

    fn part_for_a_short_sale(&self, _account: &OwnMoney) -> f64 {
        self.percentage_for_a_short_sale / 100.0
    }

    fn part_while_short(&self, _account: &OwnMoney) -> f64 {
        self.percentage_while_short / 100.0
    }

    fn it_may_sell_short(&self, account: &OwnMoney) -> bool {
        account.own_money >= self.least_own_money_to_sell_short
    }

    fn lends(&self) -> bool {
        self.percentage_for_a_purchase < 100.0 || self.percentage_while_held < 100.0
    }
}
