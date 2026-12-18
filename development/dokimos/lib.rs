#[cfg(test)]
#[path = "../tests/dokimos/chance.rs"]
mod chance;

mod information {
    pub mod mapped_file;
    pub mod point_in_time_index;
}

mod broker {
    pub mod account;
    pub mod broker;
    pub mod fills;
    pub mod lots;
    #[cfg(test)]
    #[path = "../../tests/dokimos/broker/made_up.rs"]
    pub mod made_up;
    pub mod orders;
    pub mod thousandths;
    pub mod waiting_orders;
    pub mod models;
}

mod engine {
    pub mod clock;
    pub mod run;
    pub mod time_rule;
}

#[pyo3::pymodule]
mod _core {
    use std::collections::HashMap;
    use std::path::PathBuf;
    use std::sync::Arc;

    use arrow::array::{Array, ArrayRef, AsArray, RecordBatch, new_empty_array};
    use arrow::buffer::ScalarBuffer;
    use arrow::datatypes::{DataType, Field, Float64Type, TimeUnit, TimestampNanosecondType, UInt8Type, UInt16Type, UInt32Type};
    use pyo3::exceptions::{PyOSError, PyValueError};
    use pyo3::prelude::*;
    use pyo3::types::PyDict;
    use pyo3::{Borrowed, IntoPyObjectExt};
    use pyo3_arrow::error::PyArrowResult;
    use pyo3_arrow::{PyArray, PyChunkedArray};

    use crate::broker::fills::{AFTER_HOURS, ALWAYS_OPEN, Expiry, FillsIn, Known, PRE_MARKET, PartOfABar, REGULAR, Sessions, Size};
    use crate::broker::broker::{ClosingOrdersHeld, Ending, FillMade, OrderHeld, RecordedFill};
    use crate::broker::lots::Lot;
    use crate::broker::orders::{
        BY_FINER_BARS, BY_FINER_BARS_THEN_THE_RULE, BY_THE_RULE, CaseThatCannotBeTold, Outcome, ClosingOrderPrices, STOP_LOSS_TYPE, TAKE_PROFIT_TYPE, ClosingOrdersWanted,
    };
    use crate::broker::models::questions::Side;
    use crate::broker::models::{
        BrokerModels, ListedQuestion, ModelInFull, ModelStated, NamedOrderType, Stated, Takes, Value, build_order_type, build_order_type_in_full, data_delays, every_model_asked,
        listed_questions, models_in_full_of, models_in_words, order_type_named, question_of_order_types,
    };
    use crate::broker::fills::{Anchor, BarPrices};
    use crate::engine::clock::{BarsOfOneSecurity, Clock, ClosingAuctions, Days, Deadline, FinerBarsOfOneSecurity, KnownAt, OfficialPricesOfOneSecurity, PricePoint, Slots};
    use crate::engine::run;
    use crate::engine::time_rule::{TimedFill, how_it_breaks_the_time_rule};
    use crate::information::{mapped_file, point_in_time_index};

    #[pyfunction]
    fn rows_known_by(known_times: Vec<i64>, now: i64) -> usize {
        point_in_time_index::rows_known_by(&known_times, now)
    }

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

        fn column(&self, name: &str) -> PyArrowResult<PyArray> {
            let place = self.rows.schema_ref().index_of(name)?;
            Ok(PyArray::new(self.rows.column(place).clone(), self.rows.schema_ref().fields()[place].clone()))
        }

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

        // For each code: (its first row, one past its last row known by `latest`). Assumes the rows sorted by subject,
        // then by known time.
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

    fn how_it_was_settled(settled_by: u8) -> &'static str {
        match settled_by {
            BY_FINER_BARS => "finer bars",
            BY_THE_RULE => "the rule",
            BY_FINER_BARS_THEN_THE_RULE => "finer bars, then the rule",
            other => unreachable!("a bar is settled in no way {other}"),
        }
    }

    fn outcome_called(outcome: Outcome) -> &'static str {
        match outcome {
            Outcome::Nothing => "nothing",
            Outcome::Stop => "the stop",
            Outcome::Target => "the target",
        }
    }

    fn fills_by_column<'py, 'f>(py: Python<'py>, fills: impl IntoIterator<Item = &'f RecordedFill>) -> PyResult<Bound<'py, PyDict>> {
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
        table.set_item("order", columns.9)?;
        table.set_item("in_its_bar", columns.10)?;
        Ok(table)
    }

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

    fn it_waits_behind_others(its_type: &NamedOrderType, buying: bool) -> bool {
        match its_type.model.level(&Side { buying }) {
            Some(level) => level.behind_others,
            None => false,
        }
    }

    fn type_of_a_closing_order(what: &str, its_type: &str, price: f64) -> PyResult<Option<NamedOrderType>> {
        if price.is_nan() {
            return Ok(None);
        }
        match build_order_type(its_type, &[("price", Stated::Number(price))]) {
            Ok(built) => Ok(Some(built)),
            Err(refused) => Err(PyValueError::new_err(format!("an order's {what}, an order of the type {its_type}: {refused}"))),
        }
    }

    // A setting's value, as Python states it: a number, a text, a model as (its name, [(setting, value)]), or a list
    // of such models.
    impl<'a, 'py> FromPyObject<'a, 'py> for Stated {
        type Error = PyErr;

        fn extract(stated: Borrowed<'a, 'py, PyAny>) -> PyResult<Stated> {
            if let Ok(number) = stated.extract::<f64>() {
                return Ok(Stated::Number(number));
            }
            if let Ok(text) = stated.extract::<String>() {
                return Ok(Stated::Text(text));
            }
            if let Ok((model, settings)) = stated.extract::<(String, Vec<(String, Stated)>)>() {
                return Ok(Stated::Model(ModelStated { model, settings }));
            }
            match stated.extract::<Vec<(String, Vec<(String, Stated)>)>>() {
                Ok(each) => {
                    let mut models = Vec::with_capacity(each.len());
                    for (model, settings) in each {
                        models.push(ModelStated { model, settings });
                    }
                    Ok(Stated::Models(models))
                }
                Err(_) => Err(PyValueError::new_err("a setting is given a number, a text, a model as (its name, its settings), or a list of such models")),
            }
        }
    }

    impl<'py> IntoPyObject<'py> for Value {
        type Target = PyAny;
        type Output = Bound<'py, PyAny>;
        type Error = PyErr;

        fn into_pyobject(self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
            match self {
                Value::Number(number) => number.into_bound_py_any(py),
                Value::Text(text) => text.into_bound_py_any(py),
                Value::Model(held) => (held.model, held.values).into_bound_py_any(py),
                Value::Models(each) => {
                    let mut models = Vec::with_capacity(each.len());
                    for held in each {
                        models.push((held.model, held.values));
                    }
                    models.into_bound_py_any(py)
                }
            }
        }
    }

    // (question, model, [(setting, value)])
    type ProfileFromPython = Vec<(String, String, Vec<(String, Stated)>)>;

    fn profile_of(stated: ProfileFromPython) -> Vec<(String, ModelStated)> {
        let mut profile = Vec::with_capacity(stated.len());
        for (question, model, settings) in stated {
            profile.push((question, ModelStated { model, settings }));
        }
        profile
    }

    fn type_of(order_type: &str, settings: &[(String, Stated)]) -> PyResult<NamedOrderType> {
        match build_order_type(order_type, settings) {
            Ok(its_type) => Ok(its_type),
            Err(refused) => Err(PyValueError::new_err(refused)),
        }
    }

    fn size_of(units: Option<f64>, money: Option<f64>, every_unit: bool) -> PyResult<Size> {
        match (units, money, every_unit) {
            (Some(units), None, false) => Ok(Size::Units(units)),
            (None, Some(money), false) => Ok(Size::Money(money)),
            (None, None, true) => Ok(Size::EveryUnit),
            _ => Err(PyValueError::new_err("an order states its units, its money, or every unit of its lot: one of them")),
        }
    }

    fn expiry_of(expires: &str, after_bars: Option<i64>, before: Option<i64>) -> PyResult<Expiry> {
        match (expires, after_bars, before) {
            ("when cancelled", None, None) => Ok(Expiry::WhenCancelled),
            ("at the end of the day", None, None) => Ok(Expiry::AtTheEndOfTheDay),
            ("after bars", Some(bars), None) if bars >= 1 => Ok(Expiry::AfterBars(bars as usize)),
            ("after bars", Some(bars), None) => Err(PyValueError::new_err(format!("an order waits for one bar or more, not {bars}"))),
            ("before a moment", None, Some(moment)) => Ok(Expiry::BarsStartingBefore(moment)),
            (other, _, _) => Err(PyValueError::new_err(format!(
                "an order expires \"when cancelled\", \"at the end of the day\", \"after bars\" with after_bars, or \"before a moment\" with before; not {other:?} with after_bars {after_bars:?} and before {before:?}"
            ))),
        }
    }

    fn closing_orders_of(stop_loss: Option<f64>, take_profit: Option<f64>) -> PyResult<Option<Box<ClosingOrdersWanted>>> {
        let (stop, target) = (stop_loss.unwrap_or(f64::NAN), take_profit.unwrap_or(f64::NAN));
        if stop.is_nan() && target.is_nan() {
            return Ok(None);
        }
        let (stop_loss, take_profit) = (type_of_a_closing_order("stop-loss", STOP_LOSS_TYPE, stop)?, type_of_a_closing_order("take-profit", TAKE_PROFIT_TYPE, target)?);
        Ok(Some(Box::new(ClosingOrdersWanted { prices: ClosingOrderPrices { stop, target }, stop_loss, take_profit })))
    }

    const LIMITS_LACK_TICKS: &str = "the profile's penetration counts the dataset's ticks, and the dataset states no tick sizes: a limit there needs a penetration by distance";

    // A take-profit is a limit, so it too needs tick sizes where the penetration counts ticks.
    fn a_take_profit_has_its_ticks(limits_lack_ticks: bool, closing_orders: &Option<Box<ClosingOrdersWanted>>) -> PyResult<()> {
        match closing_orders {
            Some(wanted) if limits_lack_ticks && !wanted.prices.target.is_nan() => Err(PyValueError::new_err(LIMITS_LACK_TICKS)),
            _ => Ok(()),
        }
    }

    fn ticks_it_needs(limits_lack_ticks: bool, order_type: &NamedOrderType, size: Size, closing_orders: &Option<Box<ClosingOrdersWanted>>) -> PyResult<()> {
        if limits_lack_ticks && it_waits_behind_others(order_type, size.buys()) {
            return Err(PyValueError::new_err(LIMITS_LACK_TICKS));
        }
        a_take_profit_has_its_ticks(limits_lack_ticks, closing_orders)
    }

    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct ClosingOrdersOfALot {
        lot: u64,
        stop_loss: Option<f64>,
        take_profit: Option<f64>,
        units: Option<f64>,
    }

    // It names a security, where it opens a lot, or the lot it closes: one of them.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct OrderStated {
        security: Option<usize>,
        lot: Option<u64>,
        units: Option<f64>,
        money: Option<f64>,
        every_unit: bool,
        order_type: String,
        settings: Vec<(String, Stated)>,
        expires: String,
        after_bars: Option<i64>,
        before: Option<i64>,
        stop_loss: Option<f64>,
        take_profit: Option<f64>,
        fractions: bool,
    }

    fn order_of(stated: OrderStated, limits_lack_ticks: bool) -> PyResult<run::Order> {
        let trades = match (stated.security, stated.lot) {
            (Some(security), None) => run::Trades::Security(security),
            (None, Some(lot)) => run::Trades::Lot(lot),
            _ => return Err(PyValueError::new_err("an order names the security it opens a lot in, or the lot it closes: one of them")),
        };
        let order_type = type_of(&stated.order_type, &stated.settings)?;
        let size = size_of(stated.units, stated.money, stated.every_unit)?;
        let closing_orders = closing_orders_of(stated.stop_loss, stated.take_profit)?;
        ticks_it_needs(limits_lack_ticks, &order_type, size, &closing_orders)?;
        let expiry = expiry_of(&stated.expires, stated.after_bars, stated.before)?;
        Ok(run::Order { trades, order_type, size, in_fractions: stated.fractions, expiry, closing_orders })
    }

    fn valuings_by_column<'py>(py: Python<'py>, moments: &[i64], cash: &[f64], worth: &[f64]) -> PyResult<Bound<'py, PyDict>> {
        let table = PyDict::new(py);
        table.set_item("moment", moments)?;
        table.set_item("cash", cash)?;
        table.set_item("worth", worth)?;
        Ok(table)
    }

    fn units_held_by_column<'py>(py: Python<'py>, held: &[(i64, usize, f64)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new());
        for (moment, security, units) in held {
            columns.0.push(*moment);
            columns.1.push(*security);
            columns.2.push(*units);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("units", columns.2)?;
        Ok(table)
    }

    fn cases_by_column<'py>(py: Python<'py>, cases: &[CaseThatCannotBeTold]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for case in cases {
            columns.0.push(case.moment);
            columns.1.push(case.security);
            columns.2.push(case.possible[0]);
            columns.3.push(case.possible[1]);
            columns.4.push(case.possible[2]);
            columns.5.push(outcome_called(case.taken));
            columns.6.push(how_it_was_settled(case.settled_by));
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("nothing", columns.2)?;
        table.set_item("stop", columns.3)?;
        table.set_item("target", columns.4)?;
        table.set_item("taken", columns.5)?;
        table.set_item("settled_by", columns.6)?;
        Ok(table)
    }

    fn time_rule_broken_by_column<'py>(py: Python<'py>, broken: &[(i64, usize, u64, &'static str)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (moment, security, number, why) in broken {
            columns.0.push(*moment);
            columns.1.push(*security);
            columns.2.push(*number);
            columns.3.push(*why);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("order", columns.2)?;
        table.set_item("why", columns.3)?;
        Ok(table)
    }

    fn changes_by_events_by_column<'py>(py: Python<'py>, changed: &[(i64, usize, f64, f64)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (moment, security, units, cash) in changed {
            columns.0.push(*moment);
            columns.1.push(*security);
            columns.2.push(*units);
            columns.3.push(*cash);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("units", columns.2)?;
        table.set_item("cash", columns.3)?;
        Ok(table)
    }

    fn borrow_fees_paid_by_column<'py>(py: Python<'py>, paid: &[(i64, usize, f64)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new());
        for (moment, security, cash) in paid {
            columns.0.push(*moment);
            columns.1.push(*security);
            columns.2.push(*cash);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("cash", columns.2)?;
        Ok(table)
    }

    fn interest_paid_by_column<'py>(py: Python<'py>, paid: &[(i64, f64)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new());
        for (moment, cash) in paid {
            columns.0.push(*moment);
            columns.1.push(*cash);
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("cash", columns.1)?;
        Ok(table)
    }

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

    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct DaysFromPython {
        pre_market_start: Vec<i64>,
        session_start: Vec<i64>,
        session_end: Vec<i64>,
        after_hours_end: Vec<i64>,
    }

    #[derive(FromPyObject)]
    enum SessionsFromPython {
        OnDays(DaysFromPython),
        Named(String),
    }

    fn sessions_of(stated: SessionsFromPython) -> PyResult<Sessions> {
        match stated {
            SessionsFromPython::OnDays(days) => {
                Ok(Sessions::OnDays(Days { hours_start: days.pre_market_start, session_start: days.session_start, session_end: days.session_end, hours_end: days.after_hours_end }))
            }
            SessionsFromPython::Named(named) if named == "always open" => Ok(Sessions::AlwaysOpen),
            SessionsFromPython::Named(named) => Err(PyValueError::new_err(format!("a market's sessions are its days or \"always open\", not {named:?}"))),
        }
    }

    fn broker_models_of(profile: &[(String, ModelStated)], ticks: Vec<(f64, f64)>) -> PyResult<BrokerModels> {
        let mut lowest_so_far = f64::NEG_INFINITY;
        for (lowest, tick) in &ticks {
            if !(lowest.is_finite() && *lowest > lowest_so_far && tick.is_finite() && *tick > 0.0) {
                return Err(PyValueError::new_err(format!(
                    "the tick sizes are (the lowest price of a band, its tick), the bands rising and each tick above nought: not {ticks:?}"
                )));
            }
            lowest_so_far = *lowest;
        }
        BrokerModels::from_profile(profile, ticks).map_err(PyValueError::new_err)
    }

    fn which_order_types_fill_where(fills_in: &HashMap<String, Vec<String>>) -> PyResult<Vec<(&'static str, FillsIn)>> {
        let mut types_that_fill: Vec<(&'static str, FillsIn)> = Vec::new();
        for (session_type, named) in fills_in {
            let session = match session_type.as_str() {
                "pre-market" => PRE_MARKET,
                "regular" => REGULAR,
                "after-hours" => AFTER_HOURS,
                "always open" => ALWAYS_OPEN,
                other => return Err(PyValueError::new_err(format!("orders fill in the session types pre-market, regular, after-hours and always open, not {other:?}"))),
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
                        types_that_fill.push((name, [false; 4]));
                        types_that_fill.len() - 1
                    }
                };
                types_that_fill[place].1[session] = true;
            }
        }
        Ok(types_that_fill)
    }

    // What a setting takes, as Python reads it: `takes` says which of the six it is, and the rest what comes with it.
    fn takes_for_python<'py>(py: Python<'py>, takes: &Takes) -> PyResult<Bound<'py, PyDict>> {
        let stated = PyDict::new(py);
        match takes {
            Takes::Number { default, low, high, whole, unit, .. } => {
                stated.set_item("takes", if *whole { "a whole number" } else { "a number" })?;
                stated.set_item("default", default)?;
                stated.set_item("lowest", low)?;
                stated.set_item("highest", high)?;
                stated.set_item("unit", unit)?;
            }
            Takes::Text { default, .. } => {
                stated.set_item("takes", "a text")?;
                stated.set_item("default", default)?;
            }
            Takes::OneOf { default, among } => {
                stated.set_item("takes", "one of")?;
                stated.set_item("default", default)?;
                stated.set_item("among", among.to_vec())?;
            }
            Takes::Model { of } => {
                stated.set_item("takes", "a model")?;
                stated.set_item("of", of().name)?;
            }
            Takes::Models { of } => {
                stated.set_item("takes", "a list of models")?;
                stated.set_item("of", of().name)?;
            }
        }
        Ok(stated)
    }

    // Each model of a question with its settings, each (name, what it takes), the default model first.
    type ModelsForPython<'py> = Vec<(&'static str, Vec<(&'static str, Bound<'py, PyDict>)>)>;

    fn models_for_python<'py>(py: Python<'py>, question: &ListedQuestion) -> PyResult<ModelsForPython<'py>> {
        let mut models = Vec::with_capacity(question.models.len());
        for (model, settings) in &question.models {
            let mut listed = Vec::with_capacity(settings.len());
            for setting in *settings {
                listed.push((setting.name, takes_for_python(py, &setting.takes)?));
            }
            models.push((*model, listed));
        }
        Ok(models)
    }

    #[pyfunction]
    fn order_types(py: Python<'_>) -> PyResult<ModelsForPython<'_>> {
        models_for_python(py, &question_of_order_types())
    }

    // The bool says whether the type waits for a level, which needs bars with a high and a low.
    #[pyfunction]
    fn order_type_in_full(order_type: String, settings: Vec<(String, Stated)>) -> PyResult<(&'static str, Vec<(&'static str, Value)>, bool)> {
        match build_order_type_in_full(&order_type, &settings) {
            Ok((its_type, in_full)) => Ok((in_full.model, in_full.values, its_type.model.level(&Side { buying: true }).is_some())),
            Err(refused) => Err(PyValueError::new_err(refused)),
        }
    }

    // For the tests.
    #[pyfunction]
    #[pyo3(signature = (*, moment, decided_at, received_at, where_in_its_bar, start, end, known_at, a_closing_order, price_shown, bar, comes_down))]
    #[allow(clippy::too_many_arguments)]
    fn how_a_fill_breaks_the_time_rule(
        moment: i64, decided_at: i64, received_at: i64, where_in_its_bar: &str, start: i64, end: i64, known_at: i64, a_closing_order: bool, price_shown: f64, bar: (f64, f64, f64, f64),
        comes_down: bool,
    ) -> PyResult<Option<&'static str>> {
        let anchor = match where_in_its_bar {
            "open" => Anchor::Open,
            "level" => Anchor::Level(f64::NAN),
            "close" | "official close" => Anchor::Close,
            other => return Err(PyValueError::new_err(format!("a fill comes at its bar's open, at a level, at its close or at an official close, not {other:?}"))),
        };
        let (open, high, low, close) = bar;
        let prices = BarPrices { open, high, low, close };
        let at_the_official_close = where_in_its_bar == "official close";
        let fill = TimedFill {
            moment, decided_at, received_at, at_the_open: anchor == Anchor::Open, at_the_official_close, anchor, start, end, known_at, a_closing_order, price_shown, prices, comes_down,
        };
        Ok(how_it_breaks_the_time_rule(&fill))
    }

    #[pyfunction]
    fn broker_models(py: Python<'_>) -> PyResult<Vec<(&'static str, ModelsForPython<'_>)>> {
        let questions = listed_questions();
        let mut every = Vec::with_capacity(questions.len());
        for question in &questions {
            every.push((question.name, models_for_python(py, question)?));
        }
        Ok(every)
    }

    #[pyfunction]
    fn contracts_of_the_models() -> Vec<(String, String, usize, Vec<String>)> {
        let mut told = Vec::new();
        for asked in every_model_asked() {
            told.push((asked.question.to_string(), asked.model.to_string(), asked.asked, asked.problems));
        }
        told
    }

    #[pyfunction]
    fn data_delays_of(profile: ProfileFromPython, datasets: Vec<String>) -> PyResult<Vec<i64>> {
        data_delays(&profile_of(profile), &datasets).map_err(PyValueError::new_err)
    }

    // (question, model, [(setting, value)]), every question and every setting.
    #[pyfunction]
    fn models_in_full(profile: ProfileFromPython) -> PyResult<Vec<(&'static str, &'static str, Vec<(&'static str, Value)>)>> {
        let in_full = models_in_full_of(&profile_of(profile)).map_err(PyValueError::new_err)?;
        let mut every = Vec::with_capacity(in_full.len());
        for (question, chosen) in in_full {
            every.push((question, chosen.model, chosen.values));
        }
        Ok(every)
    }

    #[pyfunction(name = "models_in_words")]
    fn models_in_words_for_python(profile: ProfileFromPython) -> PyResult<Vec<String>> {
        models_in_words(&profile_of(profile)).map_err(PyValueError::new_err)
    }

    // For the tests: no model of the broker takes a text, a model or a list of models yet.
    #[pyfunction]
    fn a_value_as_the_core_reads_it(stated: Stated) -> String {
        format!("{stated:?}")
    }

    // For the tests: a model in full made up to hold a value of each kind, as it goes back to Python.
    #[pyfunction]
    fn a_model_in_full_with_a_value_of_each_kind() -> (&'static str, Vec<(&'static str, Value)>) {
        let by_value = ModelInFull { model: "by_value", values: vec![("percentage_of_value", Value::Number(0.1))] };
        let flat = ModelInFull { model: "flat", values: Vec::new() };
        ("capped", vec![("most", Value::Number(5.0)), ("named", Value::Text("the cap".to_string())), ("of", Value::Model(by_value.clone())), ("each", Value::Models(vec![by_value, flat]))])
    }

    // Exactly one is given.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct KnownFromPython {
        after_its_start: Option<i64>,
        after_its_end: Option<i64>,
        at_each: Option<PyChunkedArray>,
    }

    // Rows sorted by security, then by time; `of_each_security` counts each security's rows, in the run's order.
    // `length` is nought where `end` is given.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct BarsForTheClock {
        start: PyChunkedArray,
        end: Option<PyChunkedArray>,
        length: i64,
        open: PyChunkedArray,
        high: Option<PyChunkedArray>,
        low: Option<PyChunkedArray>,
        close: PyChunkedArray,
        first_price_known: KnownFromPython,
        other_prices_known: KnownFromPython,
        of_each_security: Vec<usize>,
    }

    // `known` counts from the moment each price is made.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct OfficialPricesForTheClock {
        made_at: PyChunkedArray,
        known: KnownFromPython,
        price: PyChunkedArray,
        of_each_security: Vec<usize>,
    }

    // The official closes closing auctions made, and by when a session's official close is known at the latest.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct ClosingAuctionsForTheClock {
        prices: OfficialPricesForTheClock,
        known_by: DeadlineFromPython,
    }

    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct FinerBarsForTheClock {
        start: PyChunkedArray,
        length: i64,
        open: PyChunkedArray,
        high: PyChunkedArray,
        low: PyChunkedArray,
        close: PyChunkedArray,
        of_each_security: Vec<usize>,
    }

    // Exactly one is given.
    #[derive(FromPyObject)]
    #[pyo3(from_item_all)]
    struct DeadlineFromPython {
        after_its_end: Option<i64>,
        at_the_end_of_its_days_hours: bool,
    }

    fn deadline_of(stated: &DeadlineFromPython) -> PyResult<Deadline> {
        match (stated.after_its_end, stated.at_the_end_of_its_days_hours) {
            (Some(step), false) => Ok(Deadline::AfterItsEnd(step)),
            (None, true) => Ok(Deadline::AtTheEndOfItsDaysHours),
            _ => Err(PyValueError::new_err("a slot's deadline is after its end, or at the end of its day's hours: one of them")),
        }
    }

    fn moments_held(column: &PyChunkedArray, name: &str) -> PyResult<ScalarBuffer<i64>> {
        let whole = in_one_piece(column)?;
        moments_of(&whole, name)?;
        Ok(whole.as_primitive::<TimestampNanosecondType>().values().clone())
    }

    fn prices_held(column: &PyChunkedArray, name: &str) -> PyResult<ScalarBuffer<f64>> {
        let whole = in_one_piece(column)?;
        prices_of(&whole, name)?;
        Ok(whole.as_primitive::<Float64Type>().values().clone())
    }

    fn known_from(known: &KnownFromPython, name: &str) -> PyResult<KnownAt> {
        match (known.after_its_start, known.after_its_end, &known.at_each) {
            (Some(step), None, None) => Ok(KnownAt::AfterItsStart(step)),
            (None, Some(step), None) => Ok(KnownAt::AfterItsEnd(step)),
            (None, None, Some(moments)) => Ok(KnownAt::AtEach(moments_held(moments, name)?)),
            _ => Err(PyValueError::new_err(format!("{name} are known after a bar's start, after its end, or at a moment each: one of them"))),
        }
    }

    // (first row, rows) of each security. Every column has as many rows as `rows_handed_over`.
    fn rows_of_each(of_each_security: &[usize], rows_handed_over: usize, lengths: &[(&str, usize)], what: &str) -> PyResult<Vec<(usize, usize)>> {
        for (column, length) in lengths {
            if *length != rows_handed_over {
                return Err(PyValueError::new_err(format!("the {what} handed over are {rows_handed_over}, and their {column} {length}")));
            }
        }
        let (mut each, mut first) = (Vec::with_capacity(of_each_security.len()), 0);
        for rows in of_each_security {
            if first + rows > rows_handed_over {
                return Err(PyValueError::new_err(format!("the {what} handed over are {rows_handed_over}, and their numbers by security make more")));
            }
            each.push((first, *rows));
            first += rows;
        }
        Ok(each)
    }

    fn known_of_these(known: &KnownAt, first: usize, rows: usize) -> KnownAt {
        match known {
            KnownAt::AfterItsStart(step) => KnownAt::AfterItsStart(*step),
            KnownAt::AfterItsEnd(step) => KnownAt::AfterItsEnd(*step),
            KnownAt::AtEach(moments) => KnownAt::AtEach(moments.slice(first, rows)),
        }
    }

    fn length_of_each_moment(known: &KnownAt, rows: usize) -> usize {
        match known {
            KnownAt::AtEach(moments) => moments.len(),
            _ => rows,
        }
    }

    fn bars_for_the_clock(table: &BarsForTheClock) -> PyResult<Vec<BarsOfOneSecurity>> {
        let (starts, opens, closes) = (moments_held(&table.start, "the bars' start")?, prices_held(&table.open, "the bars' open")?, prices_held(&table.close, "the bars' close")?);
        let ends = match &table.end {
            Some(ends) => Some(moments_held(ends, "the bars' end")?),
            None => None,
        };
        let (highs, lows) = match (&table.high, &table.low) {
            (Some(highs), Some(lows)) => (Some(prices_held(highs, "the bars' high")?), Some(prices_held(lows, "the bars' low")?)),
            (None, None) => (None, None),
            _ => return Err(PyValueError::new_err("the bars state their high and their low, or neither")),
        };
        let first_known = known_from(&table.first_price_known, "the bars' first prices")?;
        let other_known = known_from(&table.other_prices_known, "the bars' other prices")?;
        let rows = starts.len();
        let mut lengths = vec![("opens", opens.len()), ("closes", closes.len()), ("first price moments", length_of_each_moment(&first_known, rows))];
        lengths.push(("other price moments", length_of_each_moment(&other_known, rows)));
        if let Some(ends) = &ends {
            lengths.push(("ends", ends.len()));
        }
        if let (Some(highs), Some(lows)) = (&highs, &lows) {
            lengths.push(("highs", highs.len()));
            lengths.push(("lows", lows.len()));
        }
        let mut each = Vec::with_capacity(table.of_each_security.len());
        for (first, rows) in rows_of_each(&table.of_each_security, rows, &lengths, "bars")? {
            let ends_of_these = match &ends {
                Some(ends) => Some(ends.slice(first, rows)),
                None => None,
            };
            let (highs_of_these, lows_of_these) = match (&highs, &lows) {
                (Some(highs), Some(lows)) => (Some(highs.slice(first, rows)), Some(lows.slice(first, rows))),
                _ => (None, None),
            };
            each.push(BarsOfOneSecurity {
                starts: starts.slice(first, rows),
                ends: ends_of_these,
                length: table.length,
                opens: opens.slice(first, rows),
                highs: highs_of_these,
                lows: lows_of_these,
                closes: closes.slice(first, rows),
                first_price_known: known_of_these(&first_known, first, rows),
                other_prices_known: known_of_these(&other_known, first, rows),
            });
        }
        Ok(each)
    }

    fn official_prices_for_the_clock(table: &OfficialPricesForTheClock) -> PyResult<Vec<OfficialPricesOfOneSecurity>> {
        let (made_at, prices) = (moments_held(&table.made_at, "the official prices' moments")?, prices_held(&table.price, "the official prices")?);
        let known = known_from(&table.known, "the official prices")?;
        let lengths = [("prices", prices.len()), ("moments known", length_of_each_moment(&known, made_at.len()))];
        let mut each = Vec::with_capacity(table.of_each_security.len());
        for (first, rows) in rows_of_each(&table.of_each_security, made_at.len(), &lengths, "official prices")? {
            each.push(OfficialPricesOfOneSecurity { made_at: made_at.slice(first, rows), known: known_of_these(&known, first, rows), prices: prices.slice(first, rows) });
        }
        Ok(each)
    }

    fn finer_bars_for_the_clock(table: &FinerBarsForTheClock) -> PyResult<Vec<FinerBarsOfOneSecurity>> {
        let starts = moments_held(&table.start, "the finer bars' start")?;
        let (opens, highs) = (prices_held(&table.open, "the finer bars' open")?, prices_held(&table.high, "the finer bars' high")?);
        let (lows, closes) = (prices_held(&table.low, "the finer bars' low")?, prices_held(&table.close, "the finer bars' close")?);
        let lengths = [("opens", opens.len()), ("highs", highs.len()), ("lows", lows.len()), ("closes", closes.len())];
        let mut each = Vec::with_capacity(table.of_each_security.len());
        for (first, rows) in rows_of_each(&table.of_each_security, starts.len(), &lengths, "finer bars")? {
            each.push(FinerBarsOfOneSecurity {
                starts: starts.slice(first, rows),
                length: table.length,
                opens: opens.slice(first, rows),
                highs: highs.slice(first, rows),
                lows: lows.slice(first, rows),
                closes: closes.slice(first, rows),
            });
        }
        Ok(each)
    }

    fn stopped_as_an_error(stopped: run::Stopped) -> PyErr {
        match stopped {
            run::Stopped::GaveWhatTheAccountCannotTake { security, moment } => PyValueError::new_err(("given what the account cannot take", security, moment)),
            run::Stopped::FilledBeforeTheBrokerHadIt { security, moment } => PyValueError::new_err(("filled before the broker had it", security, moment)),
            run::Stopped::NotBuilt { what, security, moment } => PyValueError::new_err((what, security, moment)),
        }
    }

    fn recorded_of(fills: &[FillMade]) -> Vec<&RecordedFill> {
        let mut recorded = Vec::with_capacity(fills.len());
        for fill in fills {
            recorded.push(&fill.recorded);
        }
        recorded
    }

    fn number_or_none(value: f64) -> Option<f64> {
        if value.is_nan() { None } else { Some(value) }
    }

    // A lot's `step` is what it trades in, with or without what an event left over whole steps; a closing order it does
    // not have is none.
    fn lots_by_column<'py, 'l>(py: Python<'py>, lots: impl IntoIterator<Item = &'l Lot<ClosingOrdersHeld>>) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for lot in lots {
            let closing = match &lot.closing_orders {
                Some(closing) => closing.prices(),
                None => ClosingOrderPrices { stop: f64::NAN, target: f64::NAN },
            };
            columns.0.push(lot.id);
            columns.1.push(lot.security);
            columns.2.push(lot.units.as_units());
            columns.3.push(lot.step.as_units());
            columns.4.push(lot.size().over_whole_steps(lot.step).as_units());
            columns.5.push(number_or_none(closing.stop));
            columns.6.push(number_or_none(closing.target));
        }
        let table = PyDict::new(py);
        table.set_item("lot", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("units", columns.2)?;
        table.set_item("step", columns.3)?;
        table.set_item("over_whole_steps", columns.4)?;
        table.set_item("stop_loss", columns.5)?;
        table.set_item("take_profit", columns.6)?;
        Ok(table)
    }

    // A value an order does not state is none; `lot` is none where it opens one.
    fn orders_held_by_column<'py>(py: Python<'py>, at_the_broker: &[&OrderHeld], on_their_way: &[&OrderHeld]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (orders, it_is_at_the_broker) in [(at_the_broker, true), (on_their_way, false)] {
            for held in orders {
                let details = held.details;
                let (money, units, every_unit) = match details.size {
                    Size::Money(sum) => (Some(sum), None, false),
                    Size::Units(units) => (None, Some(units), false),
                    Size::EveryUnit => (None, None, true),
                };
                columns.0.push(details.number);
                columns.1.push(details.decided_at);
                columns.2.push(details.security);
                columns.3.push(details.what);
                columns.4.push(number_or_none(details.price));
                columns.5.push(money);
                columns.6.push(units);
                columns.7.push(every_unit);
                columns.8.push(held.lot);
                columns.9.push(it_is_at_the_broker);
            }
        }
        let table = PyDict::new(py);
        table.set_item("order", columns.0)?;
        table.set_item("decided_at", columns.1)?;
        table.set_item("security", columns.2)?;
        table.set_item("kind", columns.3)?;
        table.set_item("price", columns.4)?;
        table.set_item("money", columns.5)?;
        table.set_item("units", columns.6)?;
        table.set_item("every_unit", columns.7)?;
        table.set_item("lot", columns.8)?;
        table.set_item("at_the_broker", columns.9)?;
        Ok(table)
    }

    fn endings_by_column<'py>(py: Python<'py>, endings: &[Ending]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for ending in endings {
            columns.0.push(ending.id);
            columns.1.push(ending.security);
            columns.2.push(ending.decided_at);
            columns.3.push(ending.ending.as_str());
            columns.4.push(ending.traded);
        }
        let table = PyDict::new(py);
        table.set_item("order", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("decided_at", columns.2)?;
        table.set_item("ending", columns.3)?;
        table.set_item("traded", columns.4)?;
        Ok(table)
    }

    fn late_by_column<'py>(py: Python<'py>, late: &[(i64, PricePoint)]) -> PyResult<Bound<'py, PyDict>> {
        let mut columns = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (moment, point) in late {
            columns.0.push(*moment);
            columns.1.push(point.security);
            columns.2.push(point.made_at);
            columns.3.push(match point.known {
                Known::PartOfABar(_, PartOfABar::FirstPrice) => "first price",
                Known::PartOfABar(_, PartOfABar::OtherPrices) => "other prices",
                Known::OfficialClose { .. } => "official close",
            });
        }
        let table = PyDict::new(py);
        table.set_item("moment", columns.0)?;
        table.set_item("security", columns.1)?;
        table.set_item("made_at", columns.2)?;
        table.set_item("part", columns.3)?;
        Ok(table)
    }

    // A run Python holds and moves forward from one decision of its strategy to the next. A security is told by its
    // place in the run.
    #[pyclass(unsendable)]
    struct Run {
        run: run::Run,
        limits_lack_ticks: bool,
    }

    #[pymethods]
    impl Run {
        #[new]
        #[pyo3(signature = (*, bars, official_prices, finer, slot_length, deadline, events, moments_of_decision, sessions, starting_cash, fills_in, ticks, models, cash_rate=Vec::new(), closing_auctions=None))]
        #[allow(clippy::too_many_arguments)]
        fn new(
            bars: BarsForTheClock,
            official_prices: OfficialPricesForTheClock,
            finer: Option<FinerBarsForTheClock>,
            slot_length: i64,
            deadline: DeadlineFromPython,
            events: Vec<EventFromPython>,
            moments_of_decision: Vec<i64>,
            sessions: SessionsFromPython,
            starting_cash: f64,
            fills_in: HashMap<String, Vec<String>>,
            ticks: Vec<(f64, f64)>,
            models: ProfileFromPython,
            cash_rate: Vec<(i64, f64)>,
            closing_auctions: Option<ClosingAuctionsForTheClock>,
        ) -> PyResult<Run> {
            let broker_models = broker_models_of(&profile_of(models), ticks)?;
            let limits_lack_ticks = broker_models.lacks_the_ticks_it_needs();
            let deadline = deadline_of(&deadline)?;
            let closing_auctions = match &closing_auctions {
                Some(stated) => Some(ClosingAuctions { of_each_security: official_prices_for_the_clock(&stated.prices)?, known_by: deadline_of(&stated.known_by)? }),
                None => None,
            };
            let finer_bars = match &finer {
                Some(finer) => finer_bars_for_the_clock(finer)?,
                None => Vec::new(),
            };
            let sessions = sessions_of(sessions)?;
            let days = sessions.days().cloned();
            let slots = Slots { length: slot_length, days };
            let clock = Clock::new(bars_for_the_clock(&bars)?, official_prices_for_the_clock(&official_prices)?, finer_bars, slots, deadline, closing_auctions).map_err(PyValueError::new_err)?;
            let settings = run::Settings { starting_cash, sessions, types_that_fill: which_order_types_fill_where(&fills_in)?, cash_rate };
            let mut given = Vec::with_capacity(events.len());
            for event in events {
                given.push(run::GivenByAnEvent {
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
            let run = run::Run::new(clock, settings, given, moments_of_decision, broker_models).map_err(PyValueError::new_err)?;
            Ok(Run { run, limits_lack_ticks })
        }

        fn forward_to_the_next_decision(&mut self) -> PyResult<Option<i64>> {
            match self.run.forward_to_the_next_decision() {
                Ok(moment) => Ok(moment),
                Err(stopped) => Err(stopped_as_an_error(stopped)),
            }
        }

        // What follows is the account as it stands, by the run's clock. Each is read on its own, and only when asked.

        // Rises each time the run moves on or takes a decision.
        fn times_moved_on(&self) -> u64 {
            self.run.times_moved_on()
        }

        fn now(&self) -> i64 {
            self.run.now()
        }

        fn cash(&self) -> f64 {
            self.run.cash()
        }

        // Cash owed to the account, known by now and not yet paid.
        fn receivable(&self) -> f64 {
            self.run.receivable()
        }

        fn what_it_carries(&self) -> (f64, f64, f64, f64, bool) {
            self.run.what_it_carries()
        }

        fn loans_have_cost(&self) -> f64 {
            self.run.loans_have_cost()
        }

        fn shorts_have_cost(&self) -> f64 {
            self.run.shorts_have_cost()
        }

        // Of each security, to value a holding at: none where no price of it is known yet.
        fn prices(&self) -> Vec<Option<f64>> {
            let mut prices = Vec::with_capacity(self.run.securities());
            for security in 0..self.run.securities() {
                prices.push(number_or_none(self.run.price_shown_of(security)));
            }
            prices
        }

        // Each security held: (its place, its units, its price or none).
        fn holdings(&self) -> Vec<(usize, f64, Option<f64>)> {
            let mut held = Vec::new();
            for security in 0..self.run.securities() {
                let units = self.run.units_of(security);
                if units.0 != 0 {
                    held.push((security, units.as_units(), number_or_none(self.run.price_shown_of(security))));
                }
            }
            held
        }

        // Every lot, oldest first.
        fn lots<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
            lots_by_column(py, self.run.lots().every())
        }

        // The lots of one security, oldest first.
        fn lots_of<'py>(&self, py: Python<'py>, security: usize) -> PyResult<Bound<'py, PyDict>> {
            let lots = self.run.lots();
            let mut of_the_security = Vec::new();
            for id in lots.lots_of(security) {
                if let Some(lot) = lots.lot(*id) {
                    of_the_security.push(lot);
                }
            }
            lots_by_column(py, of_the_security)
        }

        // The orders the broker has, then those on their way to it, each in the order they were placed.
        fn orders<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
            orders_held_by_column(py, &self.run.orders_at_the_broker(), &self.run.orders_on_their_way())
        }

        // Every fill so far.
        fn fills<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
            fills_by_column(py, recorded_of(self.run.fills()))
        }

        // Returned: the ids given to the orders, then to the statements of closing orders, each in their order.
        #[pyo3(signature = (*, orders, cancelled, closing_orders=Vec::new()))]
        fn decided(&mut self, orders: Vec<OrderStated>, cancelled: Vec<u64>, closing_orders: Vec<ClosingOrdersOfALot>) -> PyResult<Vec<u64>> {
            let mut each = Vec::with_capacity(orders.len());
            for order in orders {
                each.push(order_of(order, self.limits_lack_ticks)?);
            }
            let mut stated = Vec::with_capacity(closing_orders.len());
            for of_a_lot in closing_orders {
                let closing_orders = closing_orders_of(of_a_lot.stop_loss, of_a_lot.take_profit)?;
                a_take_profit_has_its_ticks(self.limits_lack_ticks, &closing_orders)?;
                stated.push(run::ClosingOrdersDecided { lot: of_a_lot.lot, closing_orders, units: of_a_lot.units });
            }
            self.run.decided(run::Decided { orders: each, cancelled, closing_orders: stated }).map_err(PyValueError::new_err)
        }

        fn replayed<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
            let tables = self.run.replayed();
            let gives = PyDict::new(py);
            gives.set_item("fills", fills_by_column(py, recorded_of(self.run.fills()))?)?;
            gives.set_item("at_each_close", valuings_by_column(py, &tables.valued_at, &tables.cash, &tables.worth)?)?;
            gives.set_item("units_held", units_held_by_column(py, &tables.units_held)?)?;
            gives.set_item("endings", endings_by_column(py, self.run.endings())?)?;
            gives.set_item("cases_that_cannot_be_told", cases_by_column(py, self.run.cases_that_cannot_be_told())?)?;
            gives.set_item("handed_out_with_no_price", moments_and_securities(py, &tables.handed_out_with_no_price, "moment")?)?;
            gives.set_item("cash_paid_with_no_pay_date", moments_and_securities(py, &tables.cash_paid_with_no_pay_date, "moment")?)?;
            gives.set_item("time_rule_broken", time_rule_broken_by_column(py, &tables.time_rule_broken)?)?;
            gives.set_item("changes_by_events", changes_by_events_by_column(py, &tables.changes_by_events)?)?;
            gives.set_item("interest_paid", interest_paid_by_column(py, &tables.interest_paid)?)?;
            gives.set_item("borrow_fees_paid", borrow_fees_paid_by_column(py, &tables.borrow_fees_paid)?)?;
            gives.set_item("late", late_by_column(py, &tables.late)?)?;
            gives.set_item("fills_made_after_the_valuing_of_their_instant", &tables.fills_made_after_the_valuing_of_their_instant)?;
            Ok(gives)
        }
    }
}
