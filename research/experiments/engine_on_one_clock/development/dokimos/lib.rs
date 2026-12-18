mod information {
    pub mod mapped_file;
    pub mod point_in_time_index;
}

mod broker {
    pub mod account;
    pub mod fills;
    pub mod orders;
    pub mod ways;
}

mod engine {
    pub mod run;
    pub mod tape;
    pub mod time_rule;
}

#[pyo3::pymodule]
mod _core {
    use std::collections::HashMap;
    use std::path::PathBuf;
    use std::sync::Arc;

    use arrow::array::{Array, ArrayRef, AsArray, RecordBatch, new_empty_array};
    use arrow::datatypes::{DataType, Field, Float64Type, TimeUnit, TimestampNanosecondType, UInt8Type, UInt16Type, UInt32Type};
    use pyo3::exceptions::{PyOSError, PyValueError};
    use pyo3::prelude::*;
    use pyo3::types::PyDict;
    use pyo3_arrow::error::PyArrowResult;
    use pyo3_arrow::{PyArray, PyChunkedArray};

    use crate::broker::fills::{AFTER_HOURS, Bars, Expiry, PRE_MARKET, REGULAR, Sessions, Size};
    use crate::broker::orders::{BY_FINER_BARS, BY_FINER_BARS_THEN_THE_RULE, BY_THE_RULE, Exit, ExitPrices, FinerBars, HoldsFinerBars, STOP_LOSS_TYPE, TAKE_PROFIT_TYPE, OrderExits};
    use crate::broker::ways::questions::Side;
    use crate::broker::ways::{
        NamedOrderType, BrokerWays, EveryWay, ProfileWays, build_order_type, build_order_type_in_full, data_delays, every_way, every_way_asked, order_types, order_type_named, ways_in_full_of,
    };
    use crate::broker::fills::{Anchor, BarPrices};
    use crate::engine::run;
    use crate::engine::tape::{KnownFrom, Tape};
    use crate::engine::time_rule::{TimedFill, how_it_breaks_the_time_rule};
    use crate::information::{mapped_file, point_in_time_index};

    #[pyfunction]
    fn rows_known_by(known_times: Vec<i64>, now: i64) -> usize {
        point_in_time_index::rows_known_by(&known_times, now)
    }

    // One Arrow file of a working copy, mapped: its rows are used where the file lies.
    #[pyclass(frozen)]
    struct MappedFile {
        rows: RecordBatch,
    }

    impl MappedFile {
        fn column_named(&self, name: &str) -> PyArrowResult<&ArrayRef> {
            Ok(self.rows.column(self.rows.schema_ref().index_of(name)?))
        }
    }

    #[pymethods]
    impl MappedFile {
        #[new]
        fn new(path: PathBuf) -> PyResult<Self> {
            match mapped_file::rows_of_a_mapped_file(&path) {
                Ok(rows) => Ok(MappedFile { rows }),
                Err(error) => Err(PyOSError::new_err(format!("{}: {error}", path.display()))),
            }
        }

        fn number_of_rows(&self) -> usize {
            self.rows.num_rows()
        }

        // The whole column, handed to Python as Arrow: the bytes stay the file's.
        fn column(&self, name: &str) -> PyArrowResult<PyArray> {
            let place = self.rows.schema_ref().index_of(name)?;
            Ok(PyArray::new(self.rows.column(place).clone(), self.rows.schema_ref().fields()[place].clone()))
        }

        // The codes of a column that holds names as codes, without the names, under the column's name.
        fn codes(&self, name: &str) -> PyArrowResult<PyArray> {
            match self.column_named(name)?.as_any_dictionary_opt() {
                Some(names_as_codes) => {
                    let codes = names_as_codes.keys().slice(0, names_as_codes.len());
                    let described = Field::new(name, codes.data_type().clone(), false);
                    Ok(PyArray::new(codes, Arc::new(described)))
                }
                None => Err(PyValueError::new_err(format!("{name} does not hold names as codes")).into()),
            }
        }

        // For each subject asked for by its code: its first row, and the row after the last of its rows whose known
        // time is at or before `latest`. The rows must lie by subject, and by known time within a subject.
        fn rows_known(&self, subject_column: &str, codes: Vec<u32>, known_time_column: &str, latest: i64) -> PyArrowResult<Vec<(usize, usize)>> {
            let known_times = self.column_named(known_time_column)?;
            let known_times = match known_times.data_type() {
                DataType::Timestamp(TimeUnit::Nanosecond, _) => known_times.as_primitive::<TimestampNanosecondType>().values(),
                other => return Err(PyValueError::new_err(format!("{known_time_column} holds {other}, not moments to the nanosecond")).into()),
            };
            let subjects = self.column_named(subject_column)?;
            let kind_of_code = match subjects.data_type() {
                DataType::Dictionary(kind_of_code, _) => kind_of_code.as_ref(),
                other => return Err(PyValueError::new_err(format!("{subject_column} holds {other}, not names as codes")).into()),
            };
            match kind_of_code {
                DataType::UInt8 => Ok(point_in_time_index::known_rows_of_each_subject(subjects.as_dictionary::<UInt8Type>().keys().values(), known_times, &codes, latest)),
                DataType::UInt16 => Ok(point_in_time_index::known_rows_of_each_subject(subjects.as_dictionary::<UInt16Type>().keys().values(), known_times, &codes, latest)),
                DataType::UInt32 => Ok(point_in_time_index::known_rows_of_each_subject(subjects.as_dictionary::<UInt32Type>().keys().values(), known_times, &codes, latest)),
                other => Err(PyValueError::new_err(format!("{subject_column} holds its names as {other} codes, which the index does not read")).into()),
            }
        }
    }

    // A column handed over by Python, in one piece. A column that comes in one piece is used where it lies; one that
    // comes in several is copied into one.
    fn in_one_piece(column: &PyChunkedArray) -> PyArrowResult<ArrayRef> {
        let pieces = column.chunks();
        if pieces.is_empty() {
            return Ok(new_empty_array(column.data_type()));
        }
        if pieces.len() == 1 {
            return Ok(pieces[0].clone());
        }
        let mut each_piece: Vec<&dyn Array> = Vec::with_capacity(pieces.len());
        for piece in pieces {
            each_piece.push(piece.as_ref());
        }
        Ok(arrow::compute::concat(&each_piece)?)
    }

    fn moments_of<'a>(column: &'a ArrayRef, name: &str) -> PyResult<&'a [i64]> {
        if column.null_count() > 0 {
            return Err(PyValueError::new_err(format!("{name} holds an empty value")));
        }
        match column.data_type() {
            DataType::Timestamp(TimeUnit::Nanosecond, _) => {
                let moments: &[i64] = column.as_primitive::<TimestampNanosecondType>().values();
                Ok(moments)
            }
            other => Err(PyValueError::new_err(format!("{name} holds {other}, not moments to the nanosecond"))),
        }
    }

    fn prices_of<'a>(column: &'a ArrayRef, name: &str) -> PyResult<&'a [f64]> {
        if column.null_count() > 0 {
            return Err(PyValueError::new_err(format!("{name} holds an empty value")));
        }
        match column.data_type() {
            DataType::Float64 => {
                let prices: &[f64] = column.as_primitive::<Float64Type>().values();
                Ok(prices)
            }
            other => Err(PyValueError::new_err(format!("{name} holds {other}, not prices"))),
        }
    }

    // The words of how a bar that could not tell was settled and of what it took.
    fn how_it_was_settled(settled_by: u8) -> &'static str {
        match settled_by {
            BY_FINER_BARS => "finer bars",
            BY_THE_RULE => "the rule",
            BY_FINER_BARS_THEN_THE_RULE => "finer bars, then the rule",
            other => unreachable!("a bar is settled in no way {other}"),
        }
    }

    fn outcome_called(exit: Exit) -> &'static str {
        match exit {
            Exit::Nothing => "nothing",
            Exit::Stop => "the stop",
            Exit::Target => "the target",
        }
    }

    // Fills as Python is given them, a column for each value: units bought above nought and sold below; the price paid
    // or received for a unit; what the order is, its type's name or what an exit does; its fee; the price the bars show;
    // and the order's number.
    fn fills_by_column<'py>(py: Python<'py>, fills: &[run::RecordedFill]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for fill in fills {
            columns.0.push(fill.moment);
            columns.1.push(fill.security);
            columns.2.push(fill.units);
            columns.3.push(fill.price);
            columns.4.push(fill.decided_at);
            columns.5.push(fill.received_at);
            columns.6.push(fill.what);
            columns.7.push(fill.fee);
            columns.8.push(fill.price_shown);
            columns.9.push(fill.number);
            columns.10.push(fill.in_its_bar);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("units", columns.2)?;
        table.set_item("price", columns.3)?;
        table.set_item("decided_at", columns.4)?;
        table.set_item("received_at", columns.5)?;
        table.set_item("kind", columns.6)?;
        table.set_item("fee", columns.7)?;
        table.set_item("price_shown", columns.8)?;
        table.set_item("number", columns.9)?;
        table.set_item("in_its_bar", columns.10)?;
        Ok(table)
    }

    // The orders made and not yet filled, a column for each value; a price, money or units the order does not state is no
    // number.
    fn orders_by_column<'py>(py: Python<'py>, orders: &[run::UnfilledOrder]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (number, decided_at, security, what, price, money, units, every_unit) in orders {
            columns.0.push(*number);
            columns.1.push(*decided_at);
            columns.2.push(*security);
            columns.3.push(*what);
            columns.4.push(*price);
            columns.5.push(*money);
            columns.6.push(*units);
            columns.7.push(*every_unit);
        }
        let table = PyDict::new(py);
        table.set_item("number", columns.0)?;
        table.set_item("decided_at", columns.1)?;
        table.set_item("security", columns.2)?;
        table.set_item("kind", columns.3)?;
        table.set_item("price", columns.4)?;
        table.set_item("money", columns.5)?;
        table.set_item("units", columns.6)?;
        table.set_item("sells_every_unit", columns.7)?;
        Ok(table)
    }

    // A table of moments and securities, under the names given.
    fn moments_and_securities<'py>(py: Python<'py>, rows: &[(i64, usize)], moment_named: &str) -> PyResult<Bound<'py, PyDict>> {
        let (mut moments, mut securities) = (Vec::with_capacity(rows.len()), Vec::with_capacity(rows.len()));
        for (moment, security) in rows {
            moments.push(*moment);
            securities.push(*security);
        }
        let table = PyDict::new(py);
        table.set_item(moment_named, moments)?;
        table.set_item("security", securities)?;
        Ok(table)
    }

    // An order as Python states it, by name: its security, by its place in the run; the units it trades or the money, above
    // nought where it buys and below where it sells, or whether it sells every unit held, one of the three; its type, by
    // the name of its way, and the values of the type's parameters, each (name, value): "limit" with ("price", 98.0); how
    // long it waits, in words ("when cancelled", "at the end of the day", "after bars" with `after_bars`, "before a
    // moment" with `before`); the stop-loss and the take-profit of its exits; and its number. What it does not state is
    // None.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct OrderFromPython {
        security: usize,
        units: Option<f64>,
        money: Option<f64>,
        sells_every_unit: bool,
        order_type: String,
        parameters: Vec<(String, f64)>,
        expires: String,
        after_bars: Option<i64>,
        before: Option<i64>,
        stop_loss: Option<f64>,
        take_profit: Option<f64>,
        number: u64,
    }

    // Whether an order of a type waits behind the orders already at its level, as a limit does.
    fn it_waits_behind_others(its_type: &NamedOrderType, buying: bool) -> bool {
        match its_type.way.level(&Side { buying }) {
            Some(level) => level.behind_others,
            None => false,
        }
    }

    // The type of an order's exit at the price the order sets, refused in plain words where the price lies outside the
    // range of the type's price; none where the order sets none.
    fn type_of_an_exit(what: &str, its_type: &str, price: f64) -> PyResult<Option<NamedOrderType>> {
        if price.is_nan() {
            return Ok(None);
        }
        match build_order_type(its_type, &[("price", price)]) {
            Ok(built) => Ok(Some(built)),
            Err(refused) => Err(PyValueError::new_err(format!("an order's {what}, an order of the type {its_type}: {refused}"))),
        }
    }

    // An order's type, refused in plain words where its way or a parameter does not exist, a value lies outside its range
    // or one that must be given is not.
    fn type_of(order_type: &str, parameters: &[(String, f64)]) -> PyResult<NamedOrderType> {
        let mut given = Vec::with_capacity(parameters.len());
        for (name, value) in parameters {
            given.push((name.as_str(), *value));
        }
        match build_order_type(order_type, &given) {
            Ok(its_type) => Ok(its_type),
            Err(refused) => Err(PyValueError::new_err(refused)),
        }
    }

    // An order until the end of its day needs the dataset's sessions, which say when a day's session ends.
    // An order that waits behind others, a limit, or a purchase with a take-profit, needs the dataset's tick sizes where
    // the profile's penetration counts ticks: `limits_lack_ticks` says the dataset states none. The exits' types are
    // built here, their prices checked as their types' prices are.
    fn order_from(stated: OrderFromPython, sessions_are_stated: bool, limits_lack_ticks: bool) -> PyResult<run::PlacedOrder> {
        let order_type = type_of(&stated.order_type, &stated.parameters)?;
        let size = match (stated.units, stated.money, stated.sells_every_unit) {
            (Some(units), None, false) => Size::Units(units),
            (None, Some(money), false) => Size::Money(money),
            (None, None, true) => Size::EveryUnit,
            _ => return Err(PyValueError::new_err("an order states the units it trades, the money, or that it sells every unit held: one of them")),
        };
        let expiry = match (stated.expires.as_str(), stated.after_bars, stated.before) {
            ("when cancelled", None, None) => Expiry::WhenCancelled,
            ("at the end of the day", None, None) if sessions_are_stated => Expiry::AtTheEndOfTheDay,
            ("at the end of the day", None, None) => return Err(PyValueError::new_err("an order waits until the end of the day only where the dataset states its sessions")),
            ("after bars", Some(bars), None) if bars >= 1 => Expiry::AfterBars(bars as usize),
            ("after bars", Some(bars), None) => return Err(PyValueError::new_err(format!("an order waits for one bar or more, not {bars}"))),
            ("before a moment", None, Some(moment)) => Expiry::BarsStartingBefore(moment),
            (other, _, _) => {
                return Err(PyValueError::new_err(format!(
                    "an order expires \"when cancelled\", \"at the end of the day\", \"after bars\" with after_bars, or \"before a moment\" with before; not {other:?} with after_bars {:?} and before {:?}",
                    stated.after_bars, stated.before
                )));
            }
        };
        let (stop, target) = (stated.stop_loss.unwrap_or(f64::NAN), stated.take_profit.unwrap_or(f64::NAN));
        let it_has_exits = !(stop.is_nan() && target.is_nan());
        if it_has_exits && !size.buys() {
            return Err(PyValueError::new_err("an order that sells has no exits: selling short is not built"));
        }
        let exits = if it_has_exits {
            let (stop_loss, take_profit) = (type_of_an_exit("stop-loss", STOP_LOSS_TYPE, stop)?, type_of_an_exit("take-profit", TAKE_PROFIT_TYPE, target)?);
            Some(Box::new(OrderExits { prices: ExitPrices { stop, target }, stop_loss, take_profit }))
        } else {
            None
        };
        if limits_lack_ticks && (it_waits_behind_others(&order_type, size.buys()) || !target.is_nan()) {
            return Err(PyValueError::new_err(
                "the profile's penetration counts the dataset's ticks, and the dataset states no tick sizes: a limit there needs a penetration by distance",
            ));
        }
        Ok(run::PlacedOrder { security: stated.security, order_type, size, expiry, exits, number: stated.number })
    }

    // What a Python callable decides at a moment: the share of the account's worth wanted in each security it names, by
    // its place in the run, as a mapping in the order the shares are to be placed; the orders it places; and the numbers
    // of those it cancels.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct WhatPythonDecided<'py> {
        shares: Bound<'py, PyDict>,
        orders: Vec<OrderFromPython>,
        cancelled: Vec<u64>,
    }

    // Decisions made as the run goes, by a Python callable: it is called with the account as known then, by name (the
    // moment, the cash, the receivable, the units of each security and the worth of each holding by its place, the fills
    // since the decision before and the orders not yet filled), and answers what it decided.
    struct DecidedInPython<'py> {
        decide: Bound<'py, PyAny>,
        sessions_are_stated: bool,
        limits_lack_ticks: bool,
    }

    impl run::Decides for DecidedInPython<'_> {
        type Failure = PyErr;

        fn decided(&mut self, moment: i64, account: &run::AccountAsKnown) -> Result<run::Decided, PyErr> {
            let py = self.decide.py();
            let as_known = PyDict::new(py);
            as_known.set_item("moment", moment)?;
            as_known.set_item("cash", account.cash)?;
            as_known.set_item("receivable", account.receivable)?;
            as_known.set_item("units", account.units)?;
            as_known.set_item("worth_of_each_holding", account.worth_of_each_holding)?;
            as_known.set_item("fills_since_the_decision_before", fills_by_column(py, account.fills_since_the_decision_before)?)?;
            as_known.set_item("orders_not_yet_filled", orders_by_column(py, &account.orders_not_yet_filled)?)?;
            let answer = self.decide.call((), Some(&as_known))?;
            let decided: WhatPythonDecided = answer.extract()?;
            let mut shares = Vec::with_capacity(decided.shares.len());
            for (security, share) in decided.shares.iter() {
                shares.push((security.extract::<usize>()?, share.extract::<f64>()?));
            }
            let mut orders = Vec::with_capacity(decided.orders.len());
            for order in decided.orders {
                orders.push(order_from(order, self.sessions_are_stated, self.limits_lack_ticks)?);
            }
            Ok(run::Decided { shares, orders, cancelled: decided.cancelled })
        }
    }

    // Finer bars as a Python callable hands them over, by name: their starts, their length, and their opens, highs, lows
    // and closes.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct FinerBarsFromPython {
        start: Vec<i64>,
        length: i64,
        open: Vec<f64>,
        high: Vec<f64>,
        low: Vec<f64>,
        close: Vec<f64>,
    }

    // Finer bars asked of a Python callable, for a security and the time of one bar, by name (security, start, end): it
    // answers them, or None. A failure is kept, and raised once the run ends.
    struct FinerBarsAskedOfPython<'py> {
        finer: Option<Bound<'py, PyAny>>,
        failed: Option<PyErr>,
    }

    impl FinerBarsAskedOfPython<'_> {
        fn asked(&self, security: usize, start: i64, end: i64) -> PyResult<Option<FinerBarsFromPython>> {
            let Some(finer) = self.finer.as_ref() else {
                return Ok(None);
            };
            let asked = PyDict::new(finer.py());
            asked.set_item("security", security)?;
            asked.set_item("start", start)?;
            asked.set_item("end", end)?;
            finer.call((), Some(&asked))?.extract()
        }
    }

    impl HoldsFinerBars for FinerBarsAskedOfPython<'_> {
        fn finer_bars(&mut self, security: usize, start: i64, end: i64) -> Option<FinerBars> {
            if self.failed.is_some() {
                return None;
            }
            match self.asked(security, start, end) {
                Ok(Some(given)) => Some(FinerBars { starts: given.start, length: given.length, opens: given.open, highs: given.high, lows: given.low, closes: given.close }),
                Ok(None) => None,
                Err(failure) => {
                    self.failed = Some(failure);
                    None
                }
            }
        }
    }

    // What a replay gives, as named tables, each a column for each value: the fills; the account at each moment it was
    // valued, with its cash and its worth (no number where it held something no price is stated for); the units it held of
    // each security then; the orders that traded nothing; what was handed out with no price stated; each bar that could
    // not tell, with the outcomes it allowed, the one taken and how it was settled; and each payment of an event's cash
    // whose record states no pay date.
    fn what_a_replay_gives<'py, Failure: Into<PyErr>>(py: Python<'py>, replayed: Result<run::Replayed, run::Stopped<Failure>>, finer: FinerBarsAskedOfPython) -> PyResult<Bound<'py, PyDict>> {
        if let Some(failure) = finer.failed {
            return Err(failure);
        }
        let replayed = match replayed {
            Ok(replayed) => replayed,
            Err(run::Stopped::GaveWhatTheAccountCannotTake { security, moment }) => return Err(PyValueError::new_err(("given what the account cannot take", security, moment))),
            Err(run::Stopped::FilledBeforeTheBrokerHadIt { security, moment }) => return Err(PyValueError::new_err(("filled before the broker had it", security, moment))),
            Err(run::Stopped::NotBuilt { what, security, moment }) => return Err(PyValueError::new_err((what, security, moment))),
            Err(run::Stopped::DecisionFailed(failure)) => return Err(failure.into()),
        };
        let at_each_close = PyDict::new(py);
        at_each_close.set_item("moment", &replayed.valued_at)?;
        at_each_close.set_item("cash", &replayed.cash)?;
        at_each_close.set_item("worth", &replayed.worth)?;
        let mut held = (Vec::new(), Vec::new(), Vec::new());
        for (moment, security, units) in &replayed.units_held {
            held.0.push(*moment);
            held.1.push(*security);
            held.2.push(*units);
        }
        let units_held = PyDict::new(py);
        units_held.set_item("moment", held.0)?;
        units_held.set_item("security", held.1)?;
        units_held.set_item("units", held.2)?;
        let mut told = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for case in &replayed.cases_that_cannot_be_told {
            told.0.push(case.moment);
            told.1.push(case.security);
            told.2.push(case.possible[0]);
            told.3.push(case.possible[1]);
            told.4.push(case.possible[2]);
            told.5.push(outcome_called(case.taken));
            told.6.push(how_it_was_settled(case.settled_by));
        }
        let cases = PyDict::new(py);
        cases.set_item("moment", told.0)?;
        cases.set_item("security", told.1)?;
        cases.set_item("nothing", told.2)?;
        cases.set_item("stop", told.3)?;
        cases.set_item("target", told.4)?;
        cases.set_item("taken", told.5)?;
        cases.set_item("settled_by", told.6)?;
        let gives = PyDict::new(py);
        gives.set_item("fills", fills_by_column(py, &replayed.fills)?)?;
        gives.set_item("at_each_close", at_each_close)?;
        gives.set_item("units_held", units_held)?;
        gives.set_item("orders_that_traded_nothing", moments_and_securities(py, &replayed.orders_that_traded_nothing, "decided_at")?)?;
        gives.set_item("handed_out_with_no_price", moments_and_securities(py, &replayed.handed_out_with_no_price, "moment")?)?;
        gives.set_item("cases_that_cannot_be_told", cases)?;
        gives.set_item("cash_paid_with_no_pay_date", moments_and_securities(py, &replayed.cash_paid_with_no_pay_date, "moment")?)?;
        let mut broken = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (moment, security, number, why) in &replayed.time_rule_broken {
            broken.0.push(*moment);
            broken.1.push(*security);
            broken.2.push(*number);
            broken.3.push(*why);
        }
        let time_rule_broken = PyDict::new(py);
        time_rule_broken.set_item("moment", broken.0)?;
        time_rule_broken.set_item("security", broken.1)?;
        time_rule_broken.set_item("number", broken.2)?;
        time_rule_broken.set_item("why", broken.3)?;
        gives.set_item("time_rule_broken", time_rule_broken)?;
        let mut changed = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (moment, security, units, cash) in &replayed.changes_by_events {
            changed.0.push(*moment);
            changed.1.push(*security);
            changed.2.push(*units);
            changed.3.push(*cash);
        }
        let changes_by_events = PyDict::new(py);
        changes_by_events.set_item("moment", changed.0)?;
        changes_by_events.set_item("security", changed.1)?;
        changes_by_events.set_item("units", changed.2)?;
        changes_by_events.set_item("cash", changed.3)?;
        gives.set_item("changes_by_events", changes_by_events)?;
        let mut paid = (Vec::new(), Vec::new());
        for (moment, cash) in &replayed.interest_paid {
            paid.0.push(*moment);
            paid.1.push(*cash);
        }
        let interest_paid = PyDict::new(py);
        interest_paid.set_item("moment", paid.0)?;
        interest_paid.set_item("cash", paid.1)?;
        gives.set_item("interest_paid", interest_paid)?;
        Ok(gives)
    }

    fn in_one_piece_if_given(column: &Option<PyChunkedArray>) -> PyArrowResult<Option<ArrayRef>> {
        match column {
            Some(column) => Ok(Some(in_one_piece(column)?)),
            None => Ok(None),
        }
    }

    // The bars an account's orders fill on, by name: a column for each value, by security and then by time; the length of
    // a bar, nought where its end is a column; and the number of rows of each security, the securities in the run's order.
    // A high and a low are None where the dataset states none, and so is the end where a length is given.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct BarsFromPython {
        start: PyChunkedArray,
        end: Option<PyChunkedArray>,
        length: i64,
        open: PyChunkedArray,
        high: Option<PyChunkedArray>,
        low: Option<PyChunkedArray>,
        close: PyChunkedArray,
        of_each_security: Vec<usize>,
    }

    // When the prices of the bars are known, by name, as their dataset states it: for a bar's first price and for its
    // other prices, the moment each bar's is known from, a column by security and then by time as the bars are, or None
    // where that is the bar's own start; a step added to it; and whether a value with no moment of its own counts from
    // the end of its day's hours, which then also says by when a stretch with no bar is known to have none.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct WhenBarsAreKnownFromPython {
        first_price_from: Option<PyChunkedArray>,
        first_price_step: i64,
        first_price_absent_by_the_end_of_the_day_s_hours: bool,
        other_prices_from: Option<PyChunkedArray>,
        other_prices_step: i64,
        other_prices_absent_by_the_end_of_the_day_s_hours: bool,
    }

    // The moments of a column, each with a step added, where the column is given.
    fn moments_with_a_step(column: &Option<PyChunkedArray>, step: i64, name: &str) -> PyResult<Option<Vec<i64>>> {
        let Some(column) = column else {
            return Ok(None);
        };
        let in_one = in_one_piece(column)?;
        let mut later = Vec::with_capacity(in_one.len());
        for moment in moments_of(&in_one, name)? {
            later.push(moment + step);
        }
        Ok(Some(later))
    }

    // When one value of a security's bars is known: at the moments stated, those of the security's own bars; where none
    // are stated, a step after each bar's start.
    fn known_as_stated<'a>(moments: &'a Option<Vec<i64>>, first: usize, after_last: usize, step: i64, absent_by_the_end_of_the_day_s_hours: bool) -> KnownFrom<'a> {
        match moments {
            Some(moments) => KnownFrom::At { moments: &moments[first..after_last], absent_by_the_end_of_the_day_s_hours },
            None => KnownFrom::AfterItsStart(step),
        }
    }

    // The official prices an account is valued at, by name: the moment each bar ends, the moment its price is known from
    // (its known time is that plus `known_step`), the price, and the number of rows of each security.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct OfficialPricesFromPython {
        end: PyChunkedArray,
        known_from: PyChunkedArray,
        known_step: i64,
        price: PyChunkedArray,
        of_each_security: Vec<usize>,
    }

    // What an event gives the holder of one unit, by name, as engine/run.rs's GivenByAnEvent says it.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct EventFromPython {
        moment: i64,
        security: usize,
        units_for_each_held: f64,
        cash_for_each_held: f64,
        cash_known_from: i64,
        unit_is_given_up: bool,
        units_of_another: f64,
        other: Option<usize>,
        price_of_one_of_them: f64,
        price_known_from: i64,
        account_cannot_take_it: bool,
        cash_paid_on: Option<i64>,
    }

    // A decision made beforehand, by name: at a moment, the share of the account's worth wanted in a security.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct DecisionFromPython {
        moment: i64,
        security: usize,
        share: f64,
    }

    // The dataset's sessions, by name: the four moments of each day.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct SessionsFromPython {
        pre_market_start: Vec<i64>,
        session_start: Vec<i64>,
        session_end: Vec<i64>,
        after_hours_end: Vec<i64>,
    }

    // For each order type the profile names, by the name of its way, the session types it fills in, from the profile's
    // `fills_in`: for each session type, the order types that fill in it.
    fn which_order_types_fill_where(fills_in: &HashMap<String, Vec<String>>) -> PyResult<Vec<(&'static str, [bool; 3])>> {
        let mut types_that_fill: Vec<(&'static str, [bool; 3])> = Vec::new();
        for (session_type, named) in fills_in {
            let session = match session_type.as_str() {
                "pre-market" => PRE_MARKET,
                "regular" => REGULAR,
                "after-hours" => AFTER_HOURS,
                other => return Err(PyValueError::new_err(format!("orders fill in the session types pre-market, regular and after-hours, not {other:?}"))),
            };
            for order_type in named {
                let name = order_type_named(order_type).map_err(PyValueError::new_err)?;
                let mut found = None;
                for (place, (each, _)) in types_that_fill.iter().enumerate() {
                    if *each == name {
                        found = Some(place);
                    }
                }
                let place = match found {
                    Some(place) => place,
                    None => {
                        types_that_fill.push((name, [false; 3]));
                        types_that_fill.len() - 1
                    }
                };
                types_that_fill[place].1[session] = true;
            }
        }
        Ok(types_that_fill)
    }

    // Every order type an order may name, each a way of order type, with its parameters: its name, its default (no number
    // where it must be given), the lowest and the highest value that make sense (both taken), and whether it is a whole
    // number. The first is the type of an order that names none.
    #[pyfunction(name = "order_types")]
    fn order_types_for_python() -> Vec<(String, Vec<(String, f64, f64, f64, bool)>)> {
        order_types()
    }

    // An order's type checked as an order names it, by its way's name and the values of its parameters: the name, the
    // value of each parameter, and whether it waits for a level, which needs bars that state their high and low.
    #[pyfunction]
    fn order_type_in_full(order_type: String, parameters: Vec<(String, f64)>) -> PyResult<(String, Vec<(String, f64)>, bool)> {
        let mut given = Vec::with_capacity(parameters.len());
        for (name, value) in &parameters {
            given.push((name.as_str(), *value));
        }
        match build_order_type_in_full(&order_type, &given) {
            Ok((its_type, values)) => {
                let mut named = Vec::with_capacity(values.len());
                for (name, value) in values {
                    named.push((name.to_string(), value));
                }
                Ok((its_type.name.to_string(), named, its_type.way.level(&Side { buying: true }).is_some()))
            }
            Err(refused) => Err(PyValueError::new_err(refused)),
        }
    }

    // Every concept the broker's ways answer, each way of it, and each way's parameters: its name, its default, the
    // lowest and the highest value that make sense (both taken), and whether it is a whole number. A concept's first
    // way is its default.
    // How a fill breaks the time rule, or none, asked as the engine asks it of every fill: where in its bar it came is
    // "open", "level" or "close", `bar` is its bar's open, high, low and close, and `comes_down` whether its order waited
    // for the price to come down to its level. The tests give it fills that break the rule in each way it can be broken.
    #[pyfunction]
    #[pyo3(signature = (*, moment, decided_at, received_at, where_in_its_bar, start, end, an_exit, price_shown, bar, comes_down))]
    #[allow(clippy::too_many_arguments)]
    fn how_a_fill_breaks_the_time_rule(
        moment: i64, decided_at: i64, received_at: i64, where_in_its_bar: &str, start: i64, end: i64, an_exit: bool, price_shown: f64, bar: (f64, f64, f64, f64), comes_down: bool,
    ) -> PyResult<Option<&'static str>> {
        let anchor = match where_in_its_bar {
            "open" => Anchor::Open,
            "level" => Anchor::Level(f64::NAN),
            "close" => Anchor::Close,
            other => return Err(PyValueError::new_err(format!("a fill comes at its bar's open, at a level or at its close, not {other:?}"))),
        };
        let (open, high, low, close) = bar;
        let prices = BarPrices { open, high, low, close };
        let fill = TimedFill { moment, decided_at, received_at, at_the_open: anchor == Anchor::Open, anchor, start, end, an_exit, price_shown, prices, comes_down };
        Ok(how_it_breaks_the_time_rule(&fill))
    }

    #[pyfunction]
    fn broker_ways() -> EveryWay {
        every_way()
    }

    // Every way of every concept, asked its concept's contract (broker/ways/contracts.rs): for each, its concept, its
    // name, how many questions it was asked, and each answer outside its concept's limits, in plain words.
    #[pyfunction]
    fn contracts_of_the_ways() -> Vec<(String, String, usize, Vec<String>)> {
        let mut told = Vec::new();
        for asked in every_way_asked() {
            told.push((asked.concept.to_string(), asked.way.to_string(), asked.asked, asked.problems));
        }
        told
    }

    // How late the strategy sees each dataset named, in nanoseconds, from the profile's data delay (D94).
    #[pyfunction]
    fn data_delays_of(profile: ProfileWays, datasets: Vec<String>) -> PyResult<Vec<i64>> {
        data_delays(&profile, &datasets).map_err(PyValueError::new_err)
    }

    // A profile's ways in full, once checked: every concept, with its way and every parameter's value, and the defaults
    // of what it leaves out. Ways that cannot be built are refused, as a replay refuses them.
    #[pyfunction]
    fn ways_in_full(profile: ProfileWays) -> PyResult<ProfileWays> {
        ways_in_full_of(&profile).map_err(PyValueError::new_err)
    }

    // One account replayed over the bars of its securities (engine/run.rs). Everything is handed over by name. A security
    // is told by its place in the run. The decisions are made beforehand (`decisions`), or, where `decide` is given, by
    // it at each of `moments_of_decision`. `finer`, where given, hands over finer bars for a bar that cannot tell. The
    // broker's ways are built from the profile's `ways`, for each concept a way and its parameters' values
    // (broker/ways/), with the dataset's tick sizes, and a profile that cannot be built is refused before anything is
    // replayed. `cash_rate` is each rate in effect from a moment on, a share a year, which cash earns as the profile's way
    // of cash interest pays it; with none, cash earns nothing. It answers the named tables of what_a_replay_gives.
    #[pyfunction]
    #[pyo3(signature = (*, bars, official_prices, events, decisions, moments_of_decision, decide, finer, sessions, starting_cash, fills_in, ticks, ways, cash_rate=Vec::new(), when_bars_are_known=None))]
    #[allow(clippy::too_many_arguments)]
    fn account_replayed<'py>(
        py: Python<'py>,
        bars: BarsFromPython,
        official_prices: OfficialPricesFromPython,
        events: Vec<EventFromPython>,
        decisions: Vec<DecisionFromPython>,
        moments_of_decision: Vec<i64>,
        decide: Option<Bound<'py, PyAny>>,
        finer: Option<Bound<'py, PyAny>>,
        sessions: Option<SessionsFromPython>,
        starting_cash: f64,
        fills_in: HashMap<String, Vec<String>>,
        ticks: Vec<(f64, f64)>,
        ways: ProfileWays,
        cash_rate: Vec<(i64, f64)>,
        when_bars_are_known: Option<WhenBarsAreKnownFromPython>,
    ) -> PyResult<Bound<'py, PyDict>> {
        let mut lowest_so_far = f64::NEG_INFINITY;
        for (lowest, tick) in &ticks {
            if !(lowest.is_finite() && *lowest > lowest_so_far && tick.is_finite() && *tick > 0.0) {
                return Err(PyValueError::new_err(format!(
                    "the tick sizes are (the lowest price of a band, its tick), the bands rising and each tick above nought: not {ticks:?}"
                )));
            }
            lowest_so_far = *lowest;
        }
        let mut broker_ways = BrokerWays::from_profile(&ways, ticks).map_err(PyValueError::new_err)?;
        let types_that_fill = which_order_types_fill_where(&fills_in)?;
        let (starts, opens, closes) = (in_one_piece(&bars.start)?, in_one_piece(&bars.open)?, in_one_piece(&bars.close)?);
        let (ends, highs, lows) = (in_one_piece_if_given(&bars.end)?, in_one_piece_if_given(&bars.high)?, in_one_piece_if_given(&bars.low)?);
        let (official_ends, official_known_from, official_price) =
            (in_one_piece(&official_prices.end)?, in_one_piece(&official_prices.known_from)?, in_one_piece(&official_prices.price)?);
        let (starts, opens, closes) = (moments_of(&starts, "the bars' start")?, prices_of(&opens, "the bars' open")?, prices_of(&closes, "the bars' close")?);
        let ends = match &ends {
            Some(ends) => Some(moments_of(ends, "the bars' end")?),
            None => None,
        };
        let highs = match &highs {
            Some(highs) => Some(prices_of(highs, "the bars' high")?),
            None => None,
        };
        let lows = match &lows {
            Some(lows) => Some(prices_of(lows, "the bars' low")?),
            None => None,
        };
        let official_ends = moments_of(&official_ends, "the official prices' end")?;
        let official_known_from = moments_of(&official_known_from, "the official prices' known time")?;
        let official_price = prices_of(&official_price, "the official prices")?;

        let (mut bars_of_each, mut first) = (Vec::with_capacity(bars.of_each_security.len()), 0);
        for rows in &bars.of_each_security {
            let after_last = first + rows;
            if after_last > starts.len() {
                return Err(PyValueError::new_err(format!("the bars handed over are {}, and their numbers by security make more", starts.len())));
            }
            let ends_of_these = match ends {
                Some(ends) => Some(&ends[first..after_last]),
                None => None,
            };
            let highs_of_these = match highs {
                Some(highs) => Some(&highs[first..after_last]),
                None => None,
            };
            let lows_of_these = match lows {
                Some(lows) => Some(&lows[first..after_last]),
                None => None,
            };
            bars_of_each.push(Bars {
                starts: &starts[first..after_last],
                ends: ends_of_these,
                length: bars.length,
                opens: &opens[first..after_last],
                highs: highs_of_these,
                lows: lows_of_these,
                closes: &closes[first..after_last],
                finer: false,
            });
            first = after_last;
        }
        let (mut official, mut first) = (Vec::with_capacity(official_prices.of_each_security.len()), 0);
        for rows in &official_prices.of_each_security {
            let after_last = first + rows;
            if after_last > official_ends.len() {
                return Err(PyValueError::new_err(format!("the official prices handed over are {}, and their numbers by security make more", official_ends.len())));
            }
            official.push(run::OfficialPrices {
                ends: &official_ends[first..after_last],
                known_from: &official_known_from[first..after_last],
                known_step: official_prices.known_step,
                prices: &official_price[first..after_last],
            });
            first = after_last;
        }
        if official.len() != bars_of_each.len() {
            return Err(PyValueError::new_err(format!("{} securities have bars handed over, and {} have official prices", bars_of_each.len(), official.len())));
        }
        let mut what_events_give = Vec::with_capacity(events.len());
        for event in events {
            what_events_give.push(run::GivenByAnEvent {
                moment: event.moment,
                security: event.security,
                units_for_each_held: event.units_for_each_held,
                cash_for_each_held: event.cash_for_each_held,
                cash_known_from: event.cash_known_from,
                unit_is_given_up: event.unit_is_given_up,
                units_of_another: event.units_of_another,
                other: event.other,
                price_of_one_of_them: event.price_of_one_of_them,
                price_known_from: event.price_known_from,
                account_cannot_take_it: event.account_cannot_take_it,
                cash_paid_on: event.cash_paid_on,
            });
        }
        let mut decisions_made = Vec::with_capacity(decisions.len());
        for decision in decisions {
            decisions_made.push(run::Decision { moment: decision.moment, security: decision.security, share: decision.share });
        }
        let sessions_stated = match &sessions {
            Some(stated) => Some(Sessions {
                pre_market_starts: &stated.pre_market_start,
                session_starts: &stated.session_start,
                session_ends: &stated.session_end,
                after_hours_ends: &stated.after_hours_end,
            }),
            None => None,
        };
        // When the prices of each bar are known: as the run states it. Where it states nothing, a bar's other prices as
        // the bar ends, and its first price as the experiment's one switch says, read from the environment: as the bar
        // starts, which is what the product's core takes for granted of every bar, or as it ends.
        let a_first_price_is_known_as_its_bar_starts = match std::env::var("DOKIMOS_MODEL_FIRST_PRICE_KNOWN") {
            Ok(stated) => stated == "as_its_bar_starts",
            Err(_) => false,
        };
        let (first_price_moments, other_prices_moments) = match &when_bars_are_known {
            Some(stated) => (
                moments_with_a_step(&stated.first_price_from, stated.first_price_step, "the moments the bars' first prices are known from")?,
                moments_with_a_step(&stated.other_prices_from, stated.other_prices_step, "the moments the bars' other prices are known from")?,
            ),
            None => (None, None),
        };
        for moments in [&first_price_moments, &other_prices_moments].into_iter().flatten() {
            if moments.len() != starts.len() {
                return Err(PyValueError::new_err(format!("the bars handed over are {}, and the moments their prices are known from are {}", starts.len(), moments.len())));
            }
        }
        let (mut first_price_known, mut other_prices_known, mut first) = (Vec::with_capacity(bars_of_each.len()), Vec::with_capacity(bars_of_each.len()), 0);
        for rows in &bars.of_each_security {
            let after_last = first + rows;
            match &when_bars_are_known {
                Some(stated) => {
                    first_price_known.push(known_as_stated(&first_price_moments, first, after_last, stated.first_price_step, stated.first_price_absent_by_the_end_of_the_day_s_hours));
                    other_prices_known.push(known_as_stated(&other_prices_moments, first, after_last, stated.other_prices_step, stated.other_prices_absent_by_the_end_of_the_day_s_hours));
                }
                None => {
                    first_price_known.push(if a_first_price_is_known_as_its_bar_starts { KnownFrom::AfterItsStart(0) } else { KnownFrom::AsItEnds });
                    other_prices_known.push(KnownFrom::AsItEnds);
                }
            }
            first = after_last;
        }
        let tape = Tape::new(bars_of_each, first_price_known, other_prices_known, sessions_stated.as_ref()).map_err(PyValueError::new_err)?;
        let settings = run::Settings { starting_cash, types_that_fill, cash_rate };
        let mut finer_bars = FinerBarsAskedOfPython { finer, failed: None };
        match decide {
            Some(decide) => {
                let mut decided_as_the_run_goes = DecidedInPython { decide, sessions_are_stated: sessions_stated.is_some(), limits_lack_ticks: broker_ways.lacks_the_ticks_it_needs() };
                let replayed =
                    run::account_replayed(&tape, &official, &what_events_give, &moments_of_decision, &mut decided_as_the_run_goes, &mut finer_bars, sessions_stated.as_ref(), &settings, &mut broker_ways);
                what_a_replay_gives(py, replayed, finer_bars)
            }
            None => {
                let mut decided_beforehand = run::DecidedBeforehand::new(&decisions_made);
                let moments = decided_beforehand.moments();
                let replayed = run::account_replayed(&tape, &official, &what_events_give, &moments, &mut decided_beforehand, &mut finer_bars, sessions_stated.as_ref(), &settings, &mut broker_ways);
                what_a_replay_gives(py, replayed, finer_bars)
            }
        }
    }
}
