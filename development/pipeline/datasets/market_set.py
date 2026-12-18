from dataclasses import dataclass
from datetime import date, time, timedelta
from pathlib import Path

import polars as pl

from pipeline.identify.market.securities import securities_and_ticker_history, tickers_reached_through_renames
from pipeline.load.legend import what_a_table_lacks_for_the_legend
from pipeline.load.written_set import WrittenSet
from pipeline.identify.market.ticker_details import securities_with_their_kinds_and_currencies, ticker_details_table, ticker_details_with_securities
from pipeline.identify.market.ticker_lookups import (
    count_rows_without_a_security, lookup_days_after_trading_stops, lookup_for_each_ticker_meaning, periods_with_securities, records_after_trading_stopped_with_no_name_change_or_merger,
    rows_with_securities, rows_without_a_security_of_a_dataset, rows_without_a_security_together,
)
from pipeline.reconcile.choice_among_sources import sources_of_the_same_vendor, times_each_source_stands_apart
from pipeline.reconcile.market.bars_1day import (
    bars_with_later_splits_undone, bars_with_their_shifts_at_spin_offs_undone, bars_with_these_volumes_left_out, daily_bars_checked_against_the_minute_bars,
    daily_bars_with_a_doubt_where_a_volume_was_left_out, daily_bars_with_the_times_their_open_and_close_were_known, daily_values_chosen_among_sources, daily_volumes_below_the_minute_bars,
    session_high_and_low_of_the_minute_bars, session_volume_of_the_minute_bars, shifts_of_a_source_at_spin_offs,
)
from pipeline.reconcile.market.bars_1min import bars_backed_by_other_datasets, bars_chosen_among_sources, bars_without_reports_at_the_closing_price
from pipeline.reconcile.market.corporate_actions import (
    LAST_CLOSE, LAST_DAY_WITH_A_BAR, WORTH, bars_with_a_trade, cash_dividends_chosen_among_sources, cash_dividends_with_the_hand_entered_ones, cash_of_each_day, days_each_security_last_traded,
    dividend_records_filed_under_several_cusips_counted_once, dividends_shown_by_an_adjusted_series, exit_records_filed_more_than_once, exit_records_filed_twice_counted_once,
    exits_chosen_among_sources, records_on_the_ex_date_of_a_spin_off,
    exits_set_against_the_price, exits_with_the_price_of_what_was_received, last_traded_close_of_each_security, lone_dividends_no_witness_shows, records_of_a_security_that_trades_on,
    records_of_a_share_given_up, records_that_state_no_spin_off, session_days_of_minute_bars, spin_offs_chosen_among_sources, spin_offs_set_against_the_price,
    spin_offs_with_the_price_of_what_was_received, splits_chosen_among_sources, splits_set_against_the_price, splits_with_the_hand_entered_ones, stock_dividends_chosen_among_sources,
    stock_dividends_set_against_the_price,
    stock_dividends_with_the_hand_entered_ones, what_the_holder_received_in_numbers, worth_of_each_exit_at_the_last_close,
)
from pipeline.reconcile.market.membership import (
    member_days_a_source_states_and_the_choice_leaves_out, member_days_chosen_among_sources, member_days_of_a_source, stays_from_member_days,
)
from pipeline.shared.market.bar_tables import CLOSE, CLOSE_KNOWN_AT, DAILY_BARS, DAY, DAY_OF_THE_MINUTE, END, HIGH, LOW, MARKET_TIME_ZONE, MINUTE_BARS, OPEN, PRICES, START, TICKER, VOLUME, VOLUME_SOURCE
from pipeline.shared.market.corporate_action_tables import (
    BUYER_SECURITY, BUYER_TICKER, CASH_DIVIDENDS, CASH_PER_SHARE, EFFECTIVE_DATE, EX_DATE, EXITS, NEW_SHARES_PER_OLD_SHARE, PAY_DATE, RECEIVED_PRICE, RECEIVED_PRICE_DAY,
    RECEIVED_PRICE_SOURCE, RECEIVED_SECURITY, RECEIVED_SHARES_PER_SHARE_HELD, RECEIVED_TICKER, SHARES_PAID_PER_SHARE_HELD, SPIN_OFFS, SPLITS, STOCK_DIVIDENDS,
)
from pipeline.shared.market.left_out_tables import (
    PART_OF_A_MINUTE_HELD_IN_PARTS, REPORT_AT_THE_CLOSING_PRICE, ALONE_AND_SHOWN_BY_NO_WITNESS, BACKED_BY_NO_OTHER_DATASET, FILED_AGAIN_UNDER_ANOTHER_CUSIP,
    MERGED_WITH_ANOTHER_RECORD_OF_THE_EXIT, NO_SESSION_THAT_DAY, OF_A_SECURITY_THAT_TRADES_ON, ON_THE_EX_DATE_OF_A_SPIN_OFF, OVERRULED_BY_A_HAND_ENTERED_RECORD, REASON,
    ROWS_WITHOUT_A_SECURITY, TABLES_OF_ROWS_LEFT_OUT, VOLUME_BELOW_THE_MINUTE_BARS,
)
from pipeline.shared.market.membership_tables import IN_THE_INDEX, MEMBER_DAYS
from pipeline.shared.market.security_tables import (
    EXCHANGE, FIRST_DAY, LAST_DAY, SECURITIES, SECURITY, TICKER_DETAILS, TICKER_HISTORY, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS,
)
from pipeline.shared.market.session_tables import AFTER_HOURS_END, PRE_MARKET_START, SESSION_END, SESSION_START, SESSIONS
from pipeline.shared.table import DOUBTS, SOURCE
from pipeline.standardise.market.exchange_calendar import sessions_of_an_exchange
from pipeline.standardise.raw_dataset import source_restates_prices_at_splits, vendor_of, vendors_of
from pipeline.validate.market.bar_checks import (
    largest_moves_with_no_corporate_action, late_opens_and_closes_by_year_and_exchange, longest_runs_of_an_unchanged_close, rows_out_of_the_order_of_their_key,
)
from pipeline.validate.market.daily_bars_against_the_minute_bars import (
    DISTANCE, GAIN, OUTSIDE, PLACE, PART_OF_THE_DAILY_VOLUME, VALUE, minute_volume_against_daily_volume, official_prices_against_the_minute_of_their_known_time,
    trades_toward_the_close,
)
from pipeline.validate.market.corporate_action_checks import (
    PART_OF_THE_PRICE, days_a_witness_shows_cash_and_the_set_has_no_dividend, dividends_a_witness_shows_nothing_for, dividends_in_another_currency_than_their_security,
)
from pipeline.validate.market.known_cases import (
    AS_STATED, NUMBER, OUTCOME, known_cases_against_the_rows, known_cases_found_in_any_piece, known_cases_of_a_table_not_built, what_a_case_names_that_its_table_lacks,
)
from pipeline.validate.market.membership_checks import REASON, member_days_with_no_daily_bar
from pipeline.validate.market.minute_bar_checks import (
    HELD_BY, LARGEST_GAP, PART_EQUAL, agreement_of_each_price_with_a_witness, largest_gaps_from_a_witness, minute_bars_against_a_witness,
)
from pipeline.validate.market.session_checks import BUSIEST_MINUTE, FIRST_MINUTE_MOST_SECURITIES_TRADE, securities_and_shares_of_each_minute, sessions_against_the_trading
from pipeline.validate.market.source_checks import ROWS, YEAR, daily_values_by_year_and_source, doubts_by_year
from pipeline.validate.market.total_return_checks import (
    GAP, KIND_OF_DAY, TOTAL_RETURN, WITNESS_RETURN, total_return_against_a_witness, total_return_of_an_adjusted_series, total_return_of_each_day,
)
from pipeline.validate.problems import count_problems

# Only for datasets not stored by month: a file named by its month cannot be opened up to this day.
END_OF_THE_FILES = date.max
MINUTE_BARS_OF_THE_SESSION = "minute_bars"
CORPORATE_ACTION_DAYS = {"splits": EX_DATE, "spin_offs": EX_DATE, "cash_dividends": EX_DATE, "stock_dividends": EX_DATE, "exits": EFFECTIVE_DATE}
MINUTES_A_TRADE_OF_THE_LEAK_TEST_IS_HELD = 10


@dataclass(frozen=True)
class Identified:
    securities: pl.DataFrame
    ticker_history: pl.DataFrame
    ticker_details: pl.DataFrame
    lookups: dict
    traded_days: pl.DataFrame


def month_by_month(first_day, last_day):
    months = []
    first_of_the_month = first_day
    while first_of_the_month <= last_day:
        first_of_the_next = (first_of_the_month.replace(day=1) + timedelta(days=32)).replace(day=1)
        months.append((first_of_the_month, min(last_day, first_of_the_next - timedelta(days=1))))
        first_of_the_month = first_of_the_next
    return months


def most_trusted(datasets_by_source):
    return next(iter(datasets_by_source.values()))


def rows_and_problems(rows, table):
    counts = count_problems(rows.lazy(), table)
    return counts["rows"], {name: count for name, count in counts.items() if count and name != "rows"}


def rows_left_out_as(table, rows, reason, source=None):
    stated = [name for name in table.columns if name not in (SOURCE, REASON)]
    values = [pl.col(name).cast(table.columns[name]) if name in rows.columns else pl.lit(None, dtype=table.columns[name]).alias(name) for name in stated]
    named = [] if SOURCE not in table.columns else [pl.col(SOURCE) if source is None else pl.lit(source, dtype=pl.String).alias(SOURCE)]
    return rows.select(*values, *named, pl.lit(reason, dtype=pl.String).alias(REASON)).select(list(table.columns))


def report_problems(rows, table):
    number_of_rows, problems = rows_and_problems(rows, table)
    print(f"{table.name}: {number_of_rows} rows, problems: {problems or 'none'}")


def report_doubts(rows, table):
    doubts = rows.select(pl.col(DOUBTS).explode().alias("doubt")).drop_nulls().group_by("doubt").len().sort("doubt")
    print(f"{table.name}: doubts: {dict(doubts.rows())}, with none: {rows.filter(pl.col(DOUBTS).list.len() == 0).height}")


def report_trust(what, rows_by_source, key, values_compared, margin, same_vendor):
    counts = times_each_source_stands_apart(rows_by_source, key, values_compared, margin, same_vendor).collect()
    if counts.height:
        each = ", ".join(f"{source} {apart} of {judged}" for source, judged, apart in counts.rows())
        print(f"trust, {what}: in the declared order, rows apart from what two other vendors agree on: {each}")


# A source: a name and the datasets of one vendor. "By trust": the most trusted first.
class MarketSet(WrittenSet):
    tables = {
        "securities": SECURITIES, "ticker_history": TICKER_HISTORY, "ticker_details": TICKER_DETAILS, "sessions": SESSIONS,
        "bars_1min": MINUTE_BARS, "bars_1day": DAILY_BARS, "spin_offs": SPIN_OFFS, "splits": SPLITS, "cash_dividends": CASH_DIVIDENDS,
        "stock_dividends": STOCK_DIVIDENDS, "exits": EXITS, "rows_without_a_security": ROWS_WITHOUT_A_SECURITY, **TABLES_OF_ROWS_LEFT_OUT,
    }
    checks = True
    period_of_each_file = {"bars_1min": "month", "bars_1day": "year"}

    window_first_day: date
    window_last_day: date
    also_wanted: tuple
    country: str
    exchange: str
    index_membership: dict
    security_links: tuple
    ticker_lists: tuple
    hand_entered_currencies: tuple
    traded_days_datasets: tuple
    sessions_of_silence_that_separate: int
    sessions_a_record_may_follow: int
    traded_days_first_day: date
    traded_days_last_day: date
    first_minute_of_a_day: time
    length_of_after_hours: timedelta
    minute_sources_by_trust: dict
    daily_sources: dict
    sources_by_trust_of_each_daily_value: dict
    witnesses_of_the_daily_values: dict
    spin_off_sources_by_trust: dict
    split_sources_by_trust: dict
    hand_entered_splits: dict
    cash_dividend_sources_by_trust: dict
    daily_series_adjusted_for_dividends: dict
    hand_entered_cash_dividends: dict
    stock_dividend_sources_by_trust: dict
    hand_entered_stock_dividends: dict
    exit_sources_by_trust: dict
    received_price_sources_by_trust: dict
    margin_between_prices: float
    margin_of_each_other_daily_value: dict
    margin_between_ratios: float
    margin_between_dividends: float
    days_a_shift_at_a_spin_off_is_read_from: int
    minutes_after_the_close_to_look_for_it: int
    least_percentage_of_the_volume_in_the_closing_minute: float
    least_percentage_of_the_session_minute_volume_in_a_daily_volume: float
    least_percentage_of_the_securities_trading_at_the_open: float
    least_percentage_of_them_trading_in_the_minute_after: float
    known_cases: tuple
    total_return_witnesses: dict
    minute_bar_witnesses: dict

    def __init__(self, raw):
        self.raw = Path(raw)
        self.files_read = set()
        self.start_the_records_of_rows_left_out()
        not_stated = [name for name in MarketSet.__annotations__ if not hasattr(self, name)]
        if not_stated:
            raise AttributeError(f"{type(self).__name__} does not state {not_stated}")
        named_and_lacking = [(number, lacking) for number, case in enumerate(self.known_cases) for lacking in what_a_case_names_that_its_table_lacks(case, self.tables)]
        if named_and_lacking:
            raise ValueError(f"{type(self).__name__}: known cases name what their tables lack: {named_and_lacking}")
        lacking_for_the_legend = {name: lacking for name, table in self.tables_of_the_legend().items() if (lacking := what_a_table_lacks_for_the_legend(table))}
        if lacking_for_the_legend:
            raise ValueError(f"{type(self).__name__}: tables lack what the legend says of them: {lacking_for_the_legend}")

    def start_the_records_of_rows_left_out(self):
        self.rows_without_a_security = []
        self.left_out = {name: [] for name in TABLES_OF_ROWS_LEFT_OUT}

    def leave_out(self, name, rows, reason, source=None):
        self.left_out[name].append(rows_left_out_as(self.tables[name], rows, reason, source))

    def rows_left_out(self, name):
        table, parts = self.tables[name], self.left_out[name]
        return (pl.concat(parts) if parts else pl.DataFrame(schema=table.columns)).sort(list(table.key))

    # Only one month of minute bars is held at a time.
    def pieces_in_order(self):
        self.start_the_records_of_rows_left_out()
        identified = self.identify()
        if self.checks:
            self.report_records_placed_after_a_last_trade(identified)
        whole_tables = {"securities": identified.securities, "ticker_history": identified.ticker_history, "ticker_details": identified.ticker_details}
        whole_tables.update({name: self.membership_of_an_index(name, identified) for name in self.index_membership})
        sessions = self.sessions_of_the_set()
        whole_tables["sessions"] = sessions
        for name, rows in whole_tables.items():
            yield self.piece(name, None, rows)
        spin_offs = self.chosen_spin_offs(identified)
        splits = self.chosen_splits(identified, spin_offs)
        daily_bars_by_source = self.daily_bars_of_each_source(identified, splits, spin_offs)
        closes, ranges = self.closes_and_ranges_of_the_other_datasets(identified, sessions, daily_bars_by_source)
        minute_bars_of_each_witness = self.minute_bars_of_each_witness(identified, splits) if self.checks else {}
        daily_bars_of_each_month, doubts_of_the_minute_bars_of_each_month, checks_of_each_month = [], [], []
        for first_day, last_day in month_by_month(self.window_first_day, self.window_last_day):
            minute_bars = self.minute_bars_of_a_month(identified, sessions, closes, ranges, first_day, last_day)
            yield self.piece("bars_1min", first_day, minute_bars)
            if self.checks:
                doubts_of_the_minute_bars_of_each_month.append(doubts_by_year(minute_bars.lazy(), START).collect())
            daily_bars_of_each_month.append(self.daily_bars_of_a_month(daily_bars_by_source, minute_bars, sessions, first_day, last_day))
            yield self.piece("bars_1day", first_day, daily_bars_of_each_month[-1])
            if self.checks:
                checks_of_each_month.append(self.checks_of_a_month(minute_bars, daily_bars_of_each_month[-1], minute_bars_of_each_witness))
        daily_bars = pl.concat(daily_bars_of_each_month)
        exits = self.chosen_exits(identified)
        traded_days_by_source = self.traded_days_of_what_is_no_security_of_the_set((spin_offs, exits), identified, sessions)
        corporate_actions = {
            "spin_offs": self.spin_offs_of_the_set(self.priced_spin_offs(spin_offs, daily_bars, traded_days_by_source, sessions), daily_bars),
            "splits": self.splits_of_the_set(splits, daily_bars),
            "cash_dividends": self.cash_dividends_of_the_set(identified, spin_offs, daily_bars),
            "stock_dividends": self.stock_dividends_of_the_set(identified, daily_bars),
            "exits": self.exits_of_the_set(self.priced_exits(exits, daily_bars, traded_days_by_source, sessions), identified, daily_bars),
        }
        for name, rows in corporate_actions.items():
            yield self.piece(name, None, rows)
        yield self.piece("rows_without_a_security", None, rows_without_a_security_together(self.rows_without_a_security))
        for name in TABLES_OF_ROWS_LEFT_OUT:
            yield self.piece(name, None, self.rows_left_out(name))
        if self.checks:
            whole_tables.update({"bars_1day": daily_bars, **corporate_actions})
            self.report_the_checks_of_the_whole_set(identified, whole_tables, sessions, pl.concat(doubts_of_the_minute_bars_of_each_month))
            self.report_the_checks_of_the_months(checks_of_each_month, sessions)
            self.report_the_known_cases(whole_tables, [month["known cases"] for month in checks_of_each_month])

    def piece(self, name, first_day, rows):
        if self.checks:
            out_of_order = rows_out_of_the_order_of_their_key(rows.lazy(), self.tables[name].key).collect().height
            if out_of_order:
                print(f"{name}{'' if first_day is None else f' of {first_day}'}: {out_of_order} rows out of the order of their key")
        return name, first_day, rows

    def rows_of_a_dataset(self, dataset, first_day, last_day, subjects=None, counted_elsewhere=False):
        rows = dataset(self.raw, self.files_read).read(first_day, last_day, subjects)
        if not self.checks or counted_elsewhere:
            return rows
        rows = rows.collect()
        number_of_rows, problems = rows_and_problems(rows, dataset.table)
        print(f"{dataset.__name__}, {first_day} to {'the end of its files' if last_day == END_OF_THE_FILES else last_day}: {number_of_rows} rows, problems: {problems or 'none'}")
        return rows.lazy()

    def rows_of_the_datasets(self, datasets, first_day, last_day, subjects=None, counted_elsewhere=False):
        return pl.concat([self.rows_of_a_dataset(dataset, first_day, last_day, subjects, counted_elsewhere) for dataset in datasets])

    # A witness's rows never enter the set, so none counts as a row without a security.
    def rows_with_their_securities(self, datasets, lookups, first_day, last_day, counted_elsewhere=False, of_a_witness=False):
        rows = []
        for dataset in datasets:
            lookup = lookups[dataset.ticker_meaning]
            of_the_dataset = self.rows_of_a_dataset(dataset, first_day, last_day, lookup[TICKER].unique().to_list(), counted_elsewhere)
            with_securities = rows_with_securities(of_the_dataset, lookup.lazy(), TICKER, dataset.table.period_column, SECURITY)
            if not (counted_elsewhere or of_a_witness):
                with_securities = with_securities.collect()
                self.rows_without_a_security.append(rows_without_a_security_of_a_dataset(with_securities, dataset.__name__, TICKER, dataset.table.period_column, SECURITY))
                with_securities = with_securities.lazy()
            rows.append(with_securities)
        return pl.concat(rows)

    def wanted_periods(self, stays):
        rows = {TICKER: list(self.also_wanted), FIRST_DAY: [self.window_first_day] * len(self.also_wanted), LAST_DAY: [None] * len(self.also_wanted)}
        stays = stays.select(TICKER, FIRST_DAY, LAST_DAY)
        return pl.concat([stays, pl.DataFrame(rows, schema=stays.collect_schema()).lazy()])

    def days_each_ticker_traded(self, tickers):
        months = month_by_month(self.traded_days_first_day, self.traded_days_last_day)
        return pl.concat([dataset(self.raw, self.files_read).read(first_day, last_day, tickers, only_columns=(TICKER, DAY)).collect() for first_day, last_day in months for dataset in self.traded_days_datasets])

    def datasets_of_every_index(self):
        return [dataset for sources in self.index_membership.values() for datasets in sources.values() for dataset in datasets]

    # The membership files must share one table, and the ticker lists one table and one meaning of a ticker.
    # A set's own description of an identify table changes only what is counted as a problem.
    def identify(self):
        window = (self.window_first_day, self.window_last_day)
        membership_datasets = self.datasets_of_every_index()
        no_stays = pl.LazyFrame(schema={TICKER: pl.String, FIRST_DAY: pl.Date, LAST_DAY: pl.Date})
        stays = self.rows_of_the_datasets(membership_datasets, *window) if membership_datasets else no_stays
        links = self.rows_of_the_datasets(self.security_links, *window)
        wanted = self.wanted_periods(stays)
        tickers = tickers_reached_through_renames(wanted.select(TICKER).unique().collect()[TICKER].to_list(), links)
        traded_days = self.days_each_ticker_traded(tickers)

        securities, ticker_history = securities_and_ticker_history(traded_days.lazy(), links, wanted, *window, self.country, self.sessions_of_silence_that_separate)
        ticker_history = ticker_history.collect()
        lookups = lookup_for_each_ticker_meaning(ticker_history.lazy(), traded_days.lazy(), self.sessions_a_record_may_follow)
        lookups = {meaning: lookup.collect() for meaning, lookup in lookups.items()}

        lookup_of_the_lists = lookups[self.ticker_lists[0].ticker_meaning]
        tickers_of_the_lists = lookup_of_the_lists[TICKER].unique().to_list()
        lists = self.rows_of_the_datasets(self.ticker_lists, *window, tickers_of_the_lists)
        details = ticker_details_with_securities(lists, lookup_of_the_lists.lazy(), traded_days.lazy()).collect()
        for dataset in self.ticker_lists:
            of_one_list = ticker_details_with_securities(self.rows_of_a_dataset(dataset, *window, tickers_of_the_lists, counted_elsewhere=True), lookup_of_the_lists.lazy(), traded_days.lazy())
            self.rows_without_a_security.append(rows_without_a_security_of_a_dataset(of_one_list, dataset.__name__, TICKER, "last_traded_day", SECURITY).collect())
        hand_entered_currencies = self.rows_with_their_securities(self.hand_entered_currencies, lookups, *window)
        identified = Identified(
            securities=securities_with_their_kinds_and_currencies(securities, details.lazy(), hand_entered_currencies).collect(),
            ticker_history=ticker_history,
            ticker_details=ticker_details_table(details.lazy()).collect(),
            lookups=lookups,
            traded_days=traded_days,
        )
        if self.checks:
            report_problems(identified.securities, self.tables["securities"])
            report_problems(identified.ticker_history, self.tables["ticker_history"])
            report_problems(identified.ticker_details, self.tables["ticker_details"])
            print("ticker-list rows without a security:", count_rows_without_a_security(details.lazy(), TICKER, "last_traded_day", SECURITY).collect()[TICKER].to_list())
        return identified

    # The market is never closed for more than four calendar days, so ten days on each side hold a market day.
    def sessions_and_one_market_day_beyond_each_end(self):
        reach = timedelta(days=10)
        sessions = sessions_of_an_exchange(self.exchange, self.window_first_day - reach, self.window_last_day + reach)
        day_before = sessions.filter(pl.col(DAY) < self.window_first_day)[DAY].max()
        day_after = sessions.filter(pl.col(DAY) > self.window_last_day)[DAY].min()
        return sessions.filter(pl.col(DAY).is_between(day_before, day_after))

    def membership_of_an_index(self, name, identified):
        table, window = self.tables[name], (self.window_first_day, self.window_last_day)
        sessions = self.sessions_and_one_market_day_beyond_each_end()
        member_days_by_source = {}
        for source, datasets in self.index_membership[name].items():
            stays = []
            for dataset in datasets:
                lookup = identified.lookups[dataset.ticker_meaning].lazy()
                of_the_dataset = periods_with_securities(self.rows_of_a_dataset(dataset, *window, counted_elsewhere=True), lookup, TICKER, FIRST_DAY, LAST_DAY, SECURITY).collect()
                self.rows_without_a_security.append(rows_without_a_security_of_a_dataset(of_the_dataset, dataset.__name__, TICKER, FIRST_DAY, SECURITY))
                stays.append(of_the_dataset.lazy())
            stays = pl.concat(stays).collect()
            member_days_by_source[source] = member_days_of_a_source(stays.lazy(), identified.securities.lazy(), sessions.lazy()).collect()
            if self.checks:
                without = stays.filter(pl.col(SECURITY).is_null()).sort(TICKER, FIRST_DAY).select(TICKER, FIRST_DAY, LAST_DAY).rows()
                print(f"{name}, {source}: {stays.height} stays, {len(without)} without a security, left out: {without}")
        member_days_by_source = {source: days.lazy() for source, days in member_days_by_source.items()}
        same_vendor = sources_of_the_same_vendor(vendors_of(self.index_membership[name]))
        chosen = member_days_chosen_among_sources(member_days_by_source, MEMBER_DAYS, same_vendor).collect()
        stays = stays_from_member_days(chosen.lazy(), table, sessions.lazy(), *window).collect()
        if self.checks:
            in_the_set = chosen.filter((pl.col(IN_THE_INDEX) == 1) & pl.col(DAY).is_between(*window))
            left_out = member_days_a_source_states_and_the_choice_leaves_out(member_days_by_source, chosen.lazy()).collect()
            print(f"{name}: {in_the_set.height} member days in the window; days a source gives and the choice leaves out: {left_out.rows()}")
            report_trust(name, member_days_by_source, MEMBER_DAYS.key, [IN_THE_INDEX], 0.0, same_vendor)
            report_doubts(stays, table)
            report_problems(stays, table)
        return stays

    # What is received is read on the later of the record's day and the pay date: by then the holder has it.
    def records_with_the_securities_they_name(self, datasets, lookups, first_day, last_day):
        rows = []
        for dataset in datasets:
            lookup, day_of_the_record = lookups[dataset.ticker_meaning].lazy(), dataset.table.period_column
            of_the_dataset = self.rows_with_their_securities((dataset,), lookups, first_day, last_day).with_columns(pl.max_horizontal(day_of_the_record, PAY_DATE).alias("day_the_shares_are_held"))
            with_the_received = rows_with_securities(of_the_dataset, lookup, RECEIVED_TICKER, "day_the_shares_are_held", RECEIVED_SECURITY).drop("day_the_shares_are_held")
            if BUYER_TICKER in dataset.table.columns:
                with_the_received = rows_with_securities(with_the_received, lookup, BUYER_TICKER, day_of_the_record, BUYER_SECURITY)
            rows.append(with_the_received)
        return pl.concat(rows, how="diagonal")

    # As far as the files go, beyond the window too: a restating source carries later splits in its prices.
    def chosen_spin_offs(self, identified):
        spin_offs_by_source = {}
        for source, datasets in self.spin_off_sources_by_trust.items():
            rows = self.records_with_the_securities_they_name(datasets, identified.lookups, self.window_first_day, END_OF_THE_FILES).collect()
            spin_offs_by_source[source] = rows.filter(pl.col(SECURITY).is_not_null()).lazy()
            if self.checks:
                twice = rows.filter(pl.len().over(self.tables["spin_offs"].key) > 1).height
                print(f"spin-offs of {source}: {rows.height} records, {rows.filter(pl.col(SECURITY).is_null()).height} without a security, {rows.filter(pl.col(RECEIVED_SECURITY).is_null()).height} without a received security, {twice} of a spin-off filed more than once")
        same_vendor = sources_of_the_same_vendor(vendors_of(self.spin_off_sources_by_trust))
        if self.checks:
            report_trust("spin-offs", spin_offs_by_source, self.tables["spin_offs"].key, [RECEIVED_SHARES_PER_SHARE_HELD], self.margin_between_ratios, same_vendor)
        return spin_offs_chosen_among_sources(spin_offs_by_source, self.tables["spin_offs"], self.margin_between_ratios, same_vendor).collect()

    def chosen_splits(self, identified, spin_offs):
        splits_by_source = {}
        for source, datasets in self.split_sources_by_trust.items():
            rows = self.rows_with_their_securities(datasets, identified.lookups, self.window_first_day, END_OF_THE_FILES).collect()
            records = rows.filter(pl.col(SECURITY).is_not_null())
            splits = records_that_state_no_spin_off(records.lazy(), spin_offs.lazy()).collect()
            self.leave_out("splits_left_out", records_on_the_ex_date_of_a_spin_off(records.lazy(), spin_offs.lazy()).collect(), ON_THE_EX_DATE_OF_A_SPIN_OFF, source)
            splits_by_source[source] = splits.lazy()
            if self.checks:
                print(f"splits of {source}: {rows.height} records, {rows.height - records.height} without a security, {records.height - splits.height} on a spin-off's ex-date left out")
        same_vendor = sources_of_the_same_vendor(vendors_of(self.split_sources_by_trust))
        if self.checks:
            report_trust("splits", splits_by_source, self.tables["splits"].key, [NEW_SHARES_PER_OLD_SHARE], self.margin_between_ratios, same_vendor)
        splits = splits_chosen_among_sources(splits_by_source, self.tables["splits"], self.margin_between_ratios, same_vendor).collect()
        for source, datasets in self.hand_entered_splits.items():
            hand_entered = self.rows_with_their_securities(datasets, identified.lookups, self.window_first_day, END_OF_THE_FILES).filter(pl.col(SECURITY).is_not_null()).collect()
            overruled = splits.join(hand_entered, on=[SECURITY, EX_DATE], how="semi").select(SECURITY, EX_DATE, NEW_SHARES_PER_OLD_SHARE, SOURCE, DOUBTS)
            self.leave_out("splits_left_out", overruled, OVERRULED_BY_A_HAND_ENTERED_RECORD)
            if self.checks:
                print(f"splits a hand-entered record overrules: {overruled.rows()}")
            splits = splits_with_the_hand_entered_ones(splits.lazy(), hand_entered.lazy(), self.tables["splits"], source).collect()
        return splits

    def margin_of_each_daily_value(self):
        return {value: self.margin_between_prices if value in PRICES else self.margin_of_each_other_daily_value[value] for value in self.sources_by_trust_of_each_daily_value}

    # The splits undone in a restating source are the set's chosen ones: a spin-off's factor is not among them.
    def daily_bars_of_each_source(self, identified, splits, spin_offs):
        bars_by_source = {}
        for source, datasets in self.daily_sources.items():
            restates = source_restates_prices_at_splits(datasets)
            last_day = END_OF_THE_FILES if restates else self.traded_days_last_day
            rows = self.rows_with_their_securities(datasets, identified.lookups, self.traded_days_first_day, last_day).collect()
            bars = rows.filter(pl.col(SECURITY).is_not_null()).select(SECURITY, DAY, *self.sources_by_trust_of_each_daily_value)
            if restates:
                bars = bars_with_later_splits_undone(bars.lazy(), splits.lazy(), prices=list(PRICES), volume=VOLUME).collect()
            bars_by_source[source] = bars
            if self.checks:
                print(f"daily bars of {source}: {rows.height} rows, {rows.height - bars.height} without a security")
        by_trust_for_the_close = [source for source in self.sources_by_trust_of_each_daily_value[CLOSE] if source in bars_by_source]
        for place, source in enumerate(by_trust_for_the_close):
            of_each_more_trusted_source = [bars_by_source[more_trusted].lazy() for more_trusted in by_trust_for_the_close[:place]]
            shifts = shifts_of_a_source_at_spin_offs(
                bars_by_source[source].lazy(), of_each_more_trusted_source, spin_offs.lazy(), self.days_a_shift_at_a_spin_off_is_read_from, self.margin_between_prices,
            ).collect()
            bars_by_source[source] = bars_with_their_shifts_at_spin_offs_undone(bars_by_source[source].lazy(), shifts.lazy(), prices=list(PRICES)).collect()
            if self.checks:
                print(f"daily bars of {source}: its own shift undone at {shifts.height} spin-offs: {shifts.sort(EX_DATE, SECURITY).rows()}")
        if self.checks:
            in_the_window = {source: bars.filter(pl.col(DAY).is_between(self.window_first_day, self.window_last_day)).lazy() for source, bars in bars_by_source.items()}
            margins, same_vendor = self.margin_of_each_daily_value(), sources_of_the_same_vendor(vendors_of(self.daily_sources))
            for value, sources in self.sources_by_trust_of_each_daily_value.items():
                report_trust(f"daily {value}", {source: in_the_window[source] for source in sources}, self.tables["bars_1day"].key, [value], margins[value], same_vendor)
        return bars_by_source

    def sessions_of_the_set(self):
        table = self.tables["sessions"]
        of_the_exchange = sessions_of_an_exchange(self.exchange, self.window_first_day, self.window_last_day)
        pre_market_start = pl.col(DAY).dt.combine(self.first_minute_of_a_day, "ns").dt.replace_time_zone(MARKET_TIME_ZONE).dt.convert_time_zone("UTC")
        after_hours_end = pl.col(SESSION_END).dt.offset_by(f"{self.length_of_after_hours // timedelta(microseconds=1)}us")
        sessions = of_the_exchange.with_columns(pre_market_start.alias(PRE_MARKET_START), after_hours_end.alias(AFTER_HOURS_END)).select(list(table.columns))
        if self.checks:
            report_problems(sessions, table)
        return sessions

    def minute_bars_in_the_hours_of_the_set(self, rows, sessions):
        hours = sessions.lazy().select(DAY, PRE_MARKET_START, AFTER_HOURS_END)
        in_the_hours = (pl.col(START) >= pl.col(PRE_MARKET_START)) & (pl.col(START) < pl.col(AFTER_HOURS_END))
        return rows.join(hours, on=DAY).filter(in_the_hours).drop(PRE_MARKET_START, AFTER_HOURS_END)

    def closes_and_ranges_of_the_other_datasets(self, identified, sessions, daily_bars_by_source):
        on_the_traded_scale = [bars for source, bars in daily_bars_by_source.items() if not source_restates_prices_at_splits(self.daily_sources[source])]
        daily_bars = pl.concat([bars.select(SECURITY, DAY, LOW, HIGH, CLOSE) for bars in on_the_traded_scale])
        ranges = [daily_bars.select(SECURITY, DAY, LOW, HIGH)]
        for first_day, last_day in month_by_month(self.window_first_day, self.window_last_day):
            read = self.rows_with_their_securities(most_trusted(self.minute_sources_by_trust), identified.lookups, first_day, last_day, counted_elsewhere=True)
            bars = self.minute_bars_in_the_hours_of_the_set(read, sessions)
            ranges.append(bars.filter(pl.col(SECURITY).is_not_null()).group_by(SECURITY, DAY).agg(pl.col(LOW).min(), pl.col(HIGH).max()).collect())
        return daily_bars.select(SECURITY, DAY, CLOSE).drop_nulls(), pl.concat(ranges)

    def minute_bars_of_a_month(self, identified, sessions, closes, ranges, first_day, last_day):
        table, bars_by_source, counts = self.tables["bars_1min"], {}, {}
        for source, datasets in self.minute_sources_by_trust.items():
            read = self.rows_with_their_securities(datasets, identified.lookups, first_day, last_day).collect()
            on_no_session = read.filter(pl.col(SECURITY).is_not_null()).join(sessions.select(DAY), on=DAY, how="anti")
            self.leave_out("bars_1min_left_out", on_no_session, NO_SESSION_THAT_DAY, source)
            rows = self.minute_bars_in_the_hours_of_the_set(read.lazy(), sessions).collect()
            with_a_security = rows.filter(pl.col(SECURITY).is_not_null())
            bars_by_source[source] = with_a_security.lazy()
            held_in_parts = with_a_security.filter(pl.len().over(table.key) > 1)
            self.leave_out("bars_1min_left_out", held_in_parts, PART_OF_A_MINUTE_HELD_IN_PARTS, source)
            if self.checks:
                counts[f"{source} rows"] = rows.height
                counts[f"{source} rows without a security"] = rows.height - with_a_security.height
                counts[f"{source} rows of a minute held more than once"] = held_in_parts.height
        same_vendor = sources_of_the_same_vendor(vendors_of(self.minute_sources_by_trust))
        chosen = bars_chosen_among_sources(bars_by_source, table, self.margin_between_prices, same_vendor).collect()
        without_reports = bars_without_reports_at_the_closing_price(chosen.lazy(), table, closes.lazy(), sessions.lazy()).collect()
        bars = bars_backed_by_other_datasets(without_reports.lazy(), table, ranges.lazy(), self.margin_between_prices).collect()
        not_backed = without_reports.join(bars.select(table.key), on=list(table.key), how="anti")
        self.leave_out("bars_1min_left_out", chosen.join(without_reports.select(table.key), on=list(table.key), how="anti"), REPORT_AT_THE_CLOSING_PRICE)
        self.leave_out("bars_1min_left_out", not_backed, BACKED_BY_NO_OTHER_DATASET)
        if self.checks:
            counts.update({"bars chosen": chosen.height, "reports at the closing price left out": chosen.height - without_reports.height, "not backed, left out": without_reports.height - bars.height})
            print(f"minute bars of {first_day:%Y-%m}: {counts}")
            print("  not backed, by security and day (bars, lowest, highest):", not_backed.group_by(SECURITY, DAY_OF_THE_MINUTE.alias(DAY)).agg(pl.len(), pl.col(LOW).min(), pl.col(HIGH).max()).sort(SECURITY, DAY).rows())
            report_trust(f"minute bars of {first_day:%Y-%m}", bars_by_source, table.key, list(PRICES), self.margin_between_prices, same_vendor)
            report_problems(bars, table)
        return bars

    # The set's own minute bars count as the most trusted minute source's vendor.
    def daily_bars_of_a_month(self, bars_by_source, minute_bars, sessions, first_day, last_day):
        of_the_month = {source: bars.filter(pl.col(DAY).is_between(first_day, last_day)).lazy() for source, bars in bars_by_source.items()}
        session_volume = session_volume_of_the_minute_bars(minute_bars.lazy(), sessions.lazy()).collect().lazy()
        volumes_left_out = {
            source: daily_volumes_below_the_minute_bars(of_the_month[source], session_volume, self.least_percentage_of_the_session_minute_volume_in_a_daily_volume).collect()
            for source in self.sources_by_trust_of_each_daily_value[VOLUME] if source in of_the_month
        }
        of_the_month.update({source: bars_with_these_volumes_left_out(of_the_month[source], left_out.lazy()) for source, left_out in volumes_left_out.items()})
        highest_and_lowest_minute = session_high_and_low_of_the_minute_bars(minute_bars.lazy(), sessions.lazy())
        vendors = {**vendors_of(self.daily_sources), MINUTE_BARS_OF_THE_SESSION: vendor_of(most_trusted(self.minute_sources_by_trust))}
        chosen = daily_values_chosen_among_sources(
            {**of_the_month, MINUTE_BARS_OF_THE_SESSION: highest_and_lowest_minute}, self.sources_by_trust_of_each_daily_value, self.witnesses_of_the_daily_values, self.margin_of_each_daily_value(),
            sources_of_the_same_vendor(vendors),
        )
        chosen = daily_bars_with_a_doubt_where_a_volume_was_left_out(chosen, [left_out.lazy() for left_out in volumes_left_out.values()]).collect()
        known = daily_bars_with_the_times_their_open_and_close_were_known(
            chosen.lazy(), self.tables["bars_1day"], minute_bars.lazy(), sessions.lazy(), self.minutes_after_the_close_to_look_for_it, self.least_percentage_of_the_volume_in_the_closing_minute,
            self.margin_between_prices,
        )
        bars = daily_bars_checked_against_the_minute_bars(known, minute_bars.lazy(), sessions.lazy(), self.margin_between_prices).collect()
        for source, left_out in volumes_left_out.items():
            self.leave_out("bars_1day_left_out", left_out.with_columns(pl.lit(source).alias(VOLUME_SOURCE)), VOLUME_BELOW_THE_MINUTE_BARS)
        self.leave_out("bars_1day_left_out", chosen.join(bars.select(SECURITY, DAY), on=[SECURITY, DAY], how="anti"), NO_SESSION_THAT_DAY)
        if self.checks:
            print(f"daily bars of {first_day:%Y-%m}: {chosen.height} chosen, {chosen.height - bars.height} on a day with no session")
            for source, left_out in volumes_left_out.items():
                if left_out.height:
                    by_security = left_out.group_by(SECURITY).agg(pl.len(), pl.col(DAY).min().alias("first"), pl.col(DAY).max().alias("last")).sort(SECURITY)
                    print(f"  volumes of {source} below the minute bars, left out (security, days, first, last): {by_security.rows()}")
            report_doubts(bars, self.tables["bars_1day"])
            report_problems(bars, self.tables["bars_1day"])
        return bars

    def records_in_the_window_set_against_the_price(self, records, table, set_against_the_price, daily_bars):
        in_the_window = records.filter(pl.col(EX_DATE) <= self.window_last_day)
        records = set_against_the_price(in_the_window.lazy(), table, daily_bars.lazy()).collect()
        if self.checks:
            report_doubts(records, table)
            report_problems(records, table)
        return records

    # A bar under a ticker that is a security of the set that day is that security's, even where a record names the
    # ticker for something else: a failed bank's share can go on off the exchanges under the listed share's ticker.
    def traded_days_of_what_is_no_security_of_the_set(self, records_of_each_table, identified, sessions):
        for datasets in self.received_price_sources_by_trust.values():
            for dataset in datasets:
                if dataset.ticker_meaning != TICKER_OF_THE_DAY or dataset.restates_prices_at_splits:
                    raise ValueError(f"{dataset.__name__} cannot price what was received: it must file under the ticker traded that day and keep prices as traded")
        no_security_of_the_set = pl.col(RECEIVED_TICKER).is_not_null() & pl.col(RECEIVED_SECURITY).is_null()
        tickers = sorted(set(pl.concat([records.filter(no_security_of_the_set).select(RECEIVED_TICKER) for records in records_of_each_table])[RECEIVED_TICKER].to_list()))
        days_by_source = {}
        for source, datasets in self.received_price_sources_by_trust.items():
            if not tickers:
                break
            days_of_each_dataset = []
            for dataset in datasets:
                bars = self.rows_of_a_dataset(dataset, self.window_first_day, self.window_last_day, tickers)
                days = session_days_of_minute_bars(bars, sessions.lazy()) if START in dataset.table.columns else bars
                days_of_each_dataset.append(days.select(TICKER, DAY, OPEN, CLOSE, VOLUME))
            held = rows_with_securities(pl.concat(days_of_each_dataset), identified.lookups[TICKER_OF_THE_DAY].lazy(), TICKER, DAY, SECURITY).collect()
            days_by_source[source] = held.filter(pl.col(SECURITY).is_null()).drop(SECURITY)
            if self.checks:
                traded = bars_with_a_trade(days_by_source[source].lazy()).collect()
                print(
                    f"received prices, {source}: {held.height} days of {held[TICKER].n_unique()} of {len(tickers)} tickers, {held.height - days_by_source[source].height} of a security of the set left out, "
                    f"{days_by_source[source].height - traded.height} with no trade"
                )
        return days_by_source

    def report_received_prices(self, what, priced, day_of_the_own_price):
        named = priced.filter(pl.col(RECEIVED_TICKER).is_not_null())
        on_a_later_day = named.filter(pl.col(RECEIVED_PRICE_DAY) > pl.col(day_of_the_own_price))
        not_priced = named.filter(pl.col(RECEIVED_PRICE).is_null())
        by_source = dict(named.filter(pl.col(RECEIVED_PRICE).is_not_null()).group_by(RECEIVED_PRICE_SOURCE).len().sort(RECEIVED_PRICE_SOURCE).rows())
        print(
            f"{what}: {named.height} name something received: {named.height - on_a_later_day.height - not_priced.height} priced on the day of their own price, "
            f"{on_a_later_day.height} on a later day, {not_priced.height} not priced; by source: {by_source}"
        )
        stated = [SECURITY, day_of_the_own_price, RECEIVED_TICKER]
        print(f"  priced on a later day: {on_a_later_day.sort(stated).select(*stated, RECEIVED_PRICE, RECEIVED_PRICE_DAY, RECEIVED_PRICE_SOURCE).rows()}")
        print(f"  not priced: {not_priced.sort(stated).select(stated).rows()}")

    def priced_spin_offs(self, spin_offs, daily_bars, traded_days_by_source, sessions):
        priced = spin_offs_with_the_price_of_what_was_received(
            spin_offs.lazy(), self.tables["spin_offs"], daily_bars.lazy(), {source: days.lazy() for source, days in traded_days_by_source.items()}, sessions.lazy(),
            self.sessions_of_silence_that_separate, self.margin_between_prices, sources_of_the_same_vendor(vendors_of(self.received_price_sources_by_trust)),
        ).collect()
        if self.checks:
            self.report_received_prices("spin-offs", priced.filter(pl.col(EX_DATE) <= self.window_last_day), EX_DATE)
        return priced

    def priced_exits(self, exits, daily_bars, traded_days_by_source, sessions):
        priced = exits_with_the_price_of_what_was_received(
            exits.lazy(), self.tables["exits"], daily_bars.lazy(), {source: days.lazy() for source, days in traded_days_by_source.items()}, sessions.lazy(),
            self.sessions_of_silence_that_separate, self.margin_between_prices, sources_of_the_same_vendor(vendors_of(self.received_price_sources_by_trust)),
        ).collect()
        if self.checks:
            self.report_received_prices("exits", priced.join(last_traded_close_of_each_security(daily_bars.lazy()).collect(), on=SECURITY, how="left"), LAST_DAY_WITH_A_BAR)
        return priced

    def spin_offs_of_the_set(self, spin_offs, daily_bars):
        return self.records_in_the_window_set_against_the_price(spin_offs, self.tables["spin_offs"], spin_offs_set_against_the_price, daily_bars)

    def splits_of_the_set(self, splits, daily_bars):
        return self.records_in_the_window_set_against_the_price(splits, self.tables["splits"], splits_set_against_the_price, daily_bars)

    def cash_of_each_day_at_a_source(self, source, datasets, identified, spin_offs):
        rows = self.rows_with_their_securities(datasets, identified.lookups, self.window_first_day, self.window_last_day).collect()
        records = rows.filter(pl.col(SECURITY).is_not_null())
        of_no_spin_off = records_that_state_no_spin_off(records.lazy(), spin_offs.lazy()).collect()
        counted_once = dividend_records_filed_under_several_cusips_counted_once(of_no_spin_off.lazy()).collect()
        self.leave_out("cash_dividends_left_out", records_on_the_ex_date_of_a_spin_off(records.lazy(), spin_offs.lazy()).collect(), ON_THE_EX_DATE_OF_A_SPIN_OFF, source)
        filed_again = of_no_spin_off.join(counted_once, on=of_no_spin_off.columns, how="anti", nulls_equal=True)
        self.leave_out("cash_dividends_left_out", filed_again, FILED_AGAIN_UNDER_ANOTHER_CUSIP, source)
        days = cash_of_each_day(counted_once.lazy(), MARKET_TIME_ZONE).collect()
        if self.checks:
            print(
                f"cash dividends of {source}: {rows.height} records, {rows.height - records.height} without a security, {records.height - of_no_spin_off.height} on a spin-off's ex-date left out, "
                f"{of_no_spin_off.height - counted_once.height} filed again under another cusip, {days.height} days"
            )
        return days

    def dividends_shown_by_each_witness(self, identified, daily_bars, counted_elsewhere=False):
        shown, window = {}, (self.window_first_day, self.window_last_day)
        for witness, (bars, bars_adjusted_for_dividends) in self.daily_series_adjusted_for_dividends.items():
            of_the_vendor = self.rows_with_their_securities((bars,), identified.lookups, *window, counted_elsewhere, of_a_witness=True).filter(pl.col(SECURITY).is_not_null())
            adjusted = self.rows_with_their_securities((bars_adjusted_for_dividends,), identified.lookups, *window, counted_elsewhere, of_a_witness=True).filter(pl.col(SECURITY).is_not_null())
            shown[witness] = dividends_shown_by_an_adjusted_series(of_the_vendor, adjusted, daily_bars.lazy()).collect()
        return shown

    def cash_dividends_of_the_set(self, identified, spin_offs, daily_bars):
        table = self.tables["cash_dividends"]
        days_of_each_source = {source: self.cash_of_each_day_at_a_source(source, datasets, identified, spin_offs) for source, datasets in self.cash_dividend_sources_by_trust.items()}
        shown_by_each_witness = self.dividends_shown_by_each_witness(identified, daily_bars)
        witnesses = {witness: shown.lazy() for witness, shown in shown_by_each_witness.items()}
        left_out = lone_dividends_no_witness_shows({source: days.lazy() for source, days in days_of_each_source.items()}, witnesses).collect()
        kept = {source: days.join(left_out.filter(pl.col(SOURCE) == source), on=[SECURITY, EX_DATE], how="anti").lazy() for source, days in days_of_each_source.items()}
        vendors = {**vendors_of(self.cash_dividend_sources_by_trust), **vendors_of(self.daily_series_adjusted_for_dividends)}
        same_vendor = sources_of_the_same_vendor(vendors)
        self.leave_out("cash_dividends_left_out", left_out, ALONE_AND_SHOWN_BY_NO_WITNESS)
        if self.checks:
            print(f"cash dividends that one source alone gives and no witness shows, left out: {left_out.sort(SECURITY, EX_DATE).rows()}")
            report_trust("cash dividends", {**kept, **witnesses}, table.key, [CASH_PER_SHARE], self.margin_between_dividends, same_vendor)
        dividends = cash_dividends_chosen_among_sources(kept, table, self.margin_between_dividends, same_vendor, witnesses).collect()
        for source, datasets in self.hand_entered_cash_dividends.items():
            hand_entered = self.cash_of_each_day_at_a_source(source, datasets, identified, spin_offs)
            overruled = dividends.join(hand_entered, on=[SECURITY, EX_DATE], how="semi").select(SECURITY, EX_DATE, CASH_PER_SHARE, SOURCE)
            self.leave_out("cash_dividends_left_out", overruled, OVERRULED_BY_A_HAND_ENTERED_RECORD)
            if self.checks:
                print(f"cash dividends a hand-entered record overrules: {overruled.rows()}")
            dividends = cash_dividends_with_the_hand_entered_ones(dividends.lazy(), hand_entered.lazy(), table, source).collect()
        if self.checks:
            report_doubts(dividends, table)
            report_problems(dividends, table)
        return dividends

    # A source that restates its prices at splits may restate at a stock dividend too: that is not undone.
    def stock_dividends_of_the_set(self, identified, daily_bars):
        table, window = self.tables["stock_dividends"], (self.window_first_day, self.window_last_day)
        stock_dividends_by_source = {}
        for source, datasets in self.stock_dividend_sources_by_trust.items():
            rows = self.rows_with_their_securities(datasets, identified.lookups, *window).collect()
            stock_dividends_by_source[source] = rows.filter(pl.col(SECURITY).is_not_null()).lazy()
            if self.checks:
                print(f"stock dividends of {source}: {rows.height} records, {rows.filter(pl.col(SECURITY).is_null()).height} without a security")
        same_vendor = sources_of_the_same_vendor(vendors_of(self.stock_dividend_sources_by_trust))
        stock_dividends = stock_dividends_chosen_among_sources(stock_dividends_by_source, table, self.margin_between_ratios, same_vendor).collect()
        for source, datasets in self.hand_entered_stock_dividends.items():
            hand_entered = self.rows_with_their_securities(datasets, identified.lookups, *window).filter(pl.col(SECURITY).is_not_null()).collect()
            overruled = stock_dividends.join(hand_entered, on=[SECURITY, EX_DATE], how="semi").select(SECURITY, EX_DATE, SHARES_PAID_PER_SHARE_HELD, SOURCE, DOUBTS)
            self.leave_out("stock_dividends_left_out", overruled, OVERRULED_BY_A_HAND_ENTERED_RECORD)
            if self.checks:
                print(f"stock dividends a hand-entered record overrules: {overruled.rows()}")
            stock_dividends = stock_dividends_with_the_hand_entered_ones(stock_dividends.lazy(), hand_entered.lazy(), table, source).collect()
        stock_dividends = stock_dividends_set_against_the_price(stock_dividends.lazy(), table, daily_bars.lazy()).collect()
        if self.checks:
            report_doubts(stock_dividends, table)
            report_problems(stock_dividends, table)
        return stock_dividends

    # Read past the window: a share that last trades inside it can be given up on a day after it.
    def chosen_exits(self, identified):
        table = self.tables["exits"]
        last_day_of_each_security = days_each_security_last_traded(identified.ticker_history.lazy())
        exits_by_source = {}
        for source, datasets in self.exit_sources_by_trust.items():
            rows = self.records_with_the_securities_they_name(datasets, identified.lookups, self.window_first_day, END_OF_THE_FILES).collect()
            records = rows.filter(pl.col(SECURITY).is_not_null())
            given_up = records_of_a_share_given_up(records.lazy(), last_day_of_each_security).collect()
            in_numbers = what_the_holder_received_in_numbers(given_up.lazy(), table)
            counted_once = exit_records_filed_twice_counted_once(in_numbers, table).collect()
            exits_by_source[source] = counted_once.lazy()
            trading_on = records_of_a_security_that_trades_on(records.lazy(), last_day_of_each_security).collect()
            self.leave_out("exits_left_out", what_the_holder_received_in_numbers(trading_on.lazy(), table).collect(), OF_A_SECURITY_THAT_TRADES_ON, source)
            self.leave_out("exits_left_out", exit_records_filed_more_than_once(in_numbers).collect(), MERGED_WITH_ANOTHER_RECORD_OF_THE_EXIT, source)
            if self.checks:
                print(
                    f"exits of {source}: {rows.height} records, {rows.height - records.height} without a security, {trading_on.height} of a security that trades on left out, "
                    f"{given_up.height - counted_once.height} filed again, {counted_once.height} exits"
                )
                stated = [name for name in (SECURITY, EFFECTIVE_DATE, CASH_PER_SHARE, RECEIVED_TICKER, RECEIVED_SHARES_PER_SHARE_HELD) if name in trading_on.columns]
                print(f"  records of a security that trades on: {trading_on.sort(EFFECTIVE_DATE, SECURITY).select(stated).rows()}")
        same_vendor = sources_of_the_same_vendor(vendors_of(self.exit_sources_by_trust))
        if self.checks:
            report_trust("exits", exits_by_source, table.key, [CASH_PER_SHARE, RECEIVED_SHARES_PER_SHARE_HELD], self.margin_between_ratios, same_vendor)
        return exits_chosen_among_sources(exits_by_source, table, self.margin_between_ratios, same_vendor).collect()

    def exits_of_the_set(self, exits, identified, daily_bars):
        table = self.tables["exits"]
        tested = exits_set_against_the_price(exits.lazy(), table, daily_bars.lazy()).collect()
        if self.checks:
            worth = worth_of_each_exit_at_the_last_close(exits.lazy(), daily_bars.lazy()).select(SECURITY, LAST_DAY_WITH_A_BAR, LAST_CLOSE, WORTH).unique().collect()
            worth = worth.with_columns((pl.col(WORTH) / pl.col(LAST_CLOSE) - 1).alias("worth_over_the_last_close_less_one"))
            furthest_first = worth.sort(pl.col("worth_over_the_last_close_less_one").abs(), SECURITY, descending=[True, False], nulls_last=True)
            print(f"exits: what the holder received against the last close, the furthest first: {furthest_first.rows()}")
            stopped = days_each_security_last_traded(identified.ticker_history.lazy()).filter(pl.col(LAST_DAY).is_not_null()).collect()
            print(f"securities that stop trading with no exit: {stopped.join(tested, on=SECURITY, how='anti').sort(LAST_DAY, SECURITY).rows()}")
            report_doubts(tested, table)
            report_problems(tested, table)
        return tested

    def checks_of_a_month(self, minute_bars, daily_bars, minute_bars_of_each_witness):
        minute_bars, daily_bars = minute_bars.lazy(), daily_bars.lazy()
        at_the_close = pl.col(END).dt.offset_by("1m")
        known_later = daily_bars.filter(pl.col(CLOSE_KNOWN_AT) > at_the_close)
        held = MINUTES_A_TRADE_OF_THE_LEAK_TEST_IS_HELD
        against_each_witness = {
            f"minute bars against {witness}": minute_bars_against_a_witness(minute_bars, bars.lazy(), daily_bars).collect() for witness, bars in minute_bars_of_each_witness.items()
        }
        return {
            "prices": official_prices_against_the_minute_of_their_known_time(daily_bars, minute_bars).collect(),
            "decided when the close is known": trades_toward_the_close(known_later, minute_bars, pl.col(CLOSE_KNOWN_AT), held).collect(),
            "decided at the session's close": trades_toward_the_close(known_later, minute_bars, at_the_close, held).collect(),
            "volumes": minute_volume_against_daily_volume(daily_bars, minute_bars).collect(),
            "minutes": securities_and_shares_of_each_minute(minute_bars).collect(),
            "known cases": known_cases_against_the_rows(minute_bars, self.known_cases_of_a_table("bars_1min"), self.margin_of_each_column_of_a_known_case()),
            **against_each_witness,
        }

    # Read to the end of their files, so that every split after a day they hold is undone.
    def minute_bars_of_each_witness(self, identified, splits):
        minute_bars_of_each_witness = {}
        for witness, datasets in self.minute_bar_witnesses.items():
            bars = self.rows_with_their_securities(datasets, identified.lookups, self.window_first_day, END_OF_THE_FILES, of_a_witness=True).filter(pl.col(SECURITY).is_not_null())
            if source_restates_prices_at_splits(datasets):
                bars = bars_with_later_splits_undone(bars, splits.lazy(), prices=list(PRICES), volume=VOLUME)
            minute_bars_of_each_witness[witness] = bars.collect()
        return minute_bars_of_each_witness

    def report_the_sessions_against_the_trading(self, sessions, minutes):
        compared = sessions_against_the_trading(
            sessions.lazy(), minutes.lazy(), self.least_percentage_of_the_securities_trading_at_the_open, self.least_percentage_of_them_trading_in_the_minute_after,
        ).collect()
        stated, with_bars = compared.filter(pl.col(SESSION_START).is_not_null()).height, compared.filter(pl.col(BUSIEST_MINUTE).is_not_null()).height
        close_elsewhere = compared.filter(pl.col(BUSIEST_MINUTE).ne_missing(pl.col(SESSION_END))).select(DAY, SESSION_END, BUSIEST_MINUTE)
        open_elsewhere = compared.filter(pl.col(FIRST_MINUTE_MOST_SECURITIES_TRADE).ne_missing(pl.col(SESSION_START))).select(DAY, SESSION_START, FIRST_MINUTE_MOST_SECURITIES_TRADE)
        print(f"check 19, the sessions against the trading: {stated} days stated, {with_bars} with bars")
        print(f"  the minute that holds the most shares of the day starts at the stated close on {compared.height - close_elsewhere.height} days; the others (day, stated, shown): {close_elsewhere.rows()}")
        print(
            f"  the first minute in which most securities trade, a minute alone not counted, starts at the stated open on {compared.height - open_elsewhere.height} days; "
            f"the others (day, stated, shown): {open_elsewhere.rows()}"
        )

    def report_the_checks_of_the_months(self, checks_of_each_month, sessions):
        checks = {name: pl.concat([month[name] for month in checks_of_each_month]) for name in checks_of_each_month[0]}
        self.report_the_sessions_against_the_trading(sessions, checks["minutes"])
        prices = checks["prices"]
        print(f"check 6, each official price against the minute its known time names: {prices.group_by(VALUE, PLACE).len().sort(VALUE, PLACE).rows()}")
        print(f"  the furthest outside: {prices.filter(pl.col(PLACE) == OUTSIDE).sort(DISTANCE, SECURITY, DAY, descending=[True, False, False]).head(20).rows()}")
        for name in ("decided when the close is known", "decided at the session's close"):
            trades = checks[name].group_by(pl.col(DAY).dt.year().alias(YEAR)).agg(
                pl.len().alias("trades"), (pl.col(GAIN) > 0).mean().alias("part_won"), (pl.col(GAIN) < 0).mean().alias("part_lost"),
                (pl.col(GAIN).mean() * 10000).alias("mean_gain_in_hundredths_of_a_percent"),
            ).sort(YEAR)
            print(f"check 7, a trade toward the close {name}, by year: {trades.rows()}")
        volumes = checks["volumes"].group_by(pl.col(DAY).dt.year().alias(YEAR)).agg(
            pl.len().alias("days"), *[pl.col(PART_OF_THE_DAILY_VOLUME).quantile(quantile).alias(f"quantile_{quantile}") for quantile in (0.05, 0.5, 0.95)],
        ).sort(YEAR)
        print(f"check 9, the minute bars' volume as a part of the daily volume, by year: {volumes.rows()}")
        least_first = checks["volumes"].sort(PART_OF_THE_DAILY_VOLUME, SECURITY, DAY)
        print(f"  the least: {least_first.head(10).rows()}")
        print(f"  the most: {least_first.reverse().head(10).rows()}")
        for witness in self.minute_bar_witnesses:
            compared = checks[f"minute bars against {witness}"]
            security_days = compared.select(SECURITY, DAY).unique().height
            held = dict(compared.group_by(HELD_BY).len().sort(HELD_BY).rows())
            agreement = agreement_of_each_price_with_a_witness(compared, self.margin_between_prices).with_columns(pl.col(PART_EQUAL).round(5), pl.col(LARGEST_GAP).round(5))
            print(f"check 14, the minute bars against {witness}: {security_days} security-days; minutes held by {held}")
            print(f"  each price (minutes, part the same, beyond the margin, largest gap): {agreement.rows()}")
            print(f"  the largest gaps: {largest_gaps_from_a_witness(compared, 10).rows()}")

    def report_the_checks_of_the_whole_set(self, identified, tables, sessions, doubts_of_the_minute_bars):
        for name in self.index_membership:
            self.report_member_days_with_no_daily_bar(name, tables[name], tables["bars_1day"], sessions, tables["exits"])
        self.report_moves_and_runs_of_the_close(tables)
        self.report_late_opens_and_closes(tables["bars_1day"], tables["ticker_details"])
        print(f"check 10, each daily value by year and source: {daily_values_by_year_and_source(tables['bars_1day'].lazy(), self.sources_by_trust_of_each_daily_value).collect().rows()}")
        self.report_dividends_against_each_witness(identified, tables["bars_1day"], tables["cash_dividends"])
        in_another_currency = dividends_in_another_currency_than_their_security(tables["cash_dividends"].lazy(), tables["securities"].lazy()).collect()
        print(f"check 20, dividends in another currency than their security's: {in_another_currency.height}: {in_another_currency.head(20).rows()}")
        self.report_total_return_against_each_witness(identified, tables)
        self.report_doubts_by_year(tables, doubts_of_the_minute_bars)

    def known_cases_of_a_table(self, name):
        return {number: case for number, case in enumerate(self.known_cases) if case.table == name}

    def margin_of_each_column_of_a_known_case(self):
        ratios = {column: self.margin_between_ratios for column in (NEW_SHARES_PER_OLD_SHARE, RECEIVED_SHARES_PER_SHARE_HELD, SHARES_PAID_PER_SHARE_HELD)}
        return {**self.margin_of_each_daily_value(), **ratios, CASH_PER_SHARE: self.margin_between_dividends}

    def report_the_known_cases(self, tables, known_cases_of_each_month):
        if not self.known_cases:
            return
        results = [known_cases_found_in_any_piece(known_cases_of_each_month)] if known_cases_of_each_month else []
        for name in self.tables:
            cases = self.known_cases_of_a_table(name)
            if cases and name != "bars_1min":
                results.append(known_cases_against_the_rows(tables[name].lazy(), cases, self.margin_of_each_column_of_a_known_case()) if name in tables else known_cases_of_a_table_not_built(cases))
        results = pl.concat(results).sort(pl.col(OUTCOME) == AS_STATED, NUMBER)
        print(f"check 16, the known cases: {dict(results.group_by(OUTCOME).len().sort(OUTCOME).rows())}")
        for number, table, key, column, stated, found, outcome, why in results.rows():
            print(f"  {number}, {outcome}: {table}, {key}, {column}: stated {stated}, found {found}" + ("" if outcome == AS_STATED else f". {why}"))

    def report_member_days_with_no_daily_bar(self, name, membership, daily_bars, sessions, exits):
        missing = member_days_with_no_daily_bar(membership.lazy(), daily_bars.lazy(), sessions.lazy(), exits.lazy()).collect()
        by_security = missing.group_by(SECURITY, REASON).agg(pl.len(), pl.col(DAY).min().alias("first"), pl.col(DAY).max().alias("last")).sort("first", SECURITY)
        print(f"check 1, {name}: member days with no daily bar, by reason: {dict(missing.group_by(REASON).len().sort(REASON).rows())}")
        print(f"  by security (reason, days, first, last): {by_security.rows()}")

    def report_moves_and_runs_of_the_close(self, tables):
        days_of_a_corporate_action = pl.concat([tables[name].lazy().select(SECURITY, pl.col(day).alias(DAY)) for name, day in CORPORATE_ACTION_DAYS.items()])
        moves = largest_moves_with_no_corporate_action(tables["bars_1day"].lazy(), days_of_a_corporate_action, 20).collect()
        print(f"check 3, the largest moves from one close to the next on a day of no corporate action: {moves.rows()}")
        print(f"check 3, the longest runs of an unchanged close: {longest_runs_of_an_unchanged_close(tables['bars_1day'].lazy(), 20).collect().rows()}")

    def report_late_opens_and_closes(self, daily_bars, ticker_details):
        exchange_of_each_security = ticker_details.lazy().sort(DAY).group_by(SECURITY).agg(pl.col(EXCHANGE).last())
        print(f"check 5, opens and closes that show up late, by year and exchange: {late_opens_and_closes_by_year_and_exchange(daily_bars.lazy(), exchange_of_each_security).collect().rows()}")

    def report_dividends_against_each_witness(self, identified, daily_bars, dividends):
        for witness, shown in self.dividends_shown_by_each_witness(identified, daily_bars, counted_elsewhere=True).items():
            steps = days_a_witness_shows_cash_and_the_set_has_no_dividend(shown.lazy(), dividends.lazy(), daily_bars.lazy()).collect()
            part = pl.col(PART_OF_THE_PRICE).abs()
            print(f"check 12, {witness}: days it shows cash and the set has no dividend: {steps.height}; over 1%, 0.1%, 0.01% of the price: {[steps.filter(part > band).height for band in (0.01, 0.001, 0.0001)]}")
            print(f"  the largest: {steps.head(20).rows()}")
            print(f"  dividends it shows nothing for: {dividends_a_witness_shows_nothing_for(shown.lazy(), dividends.lazy()).collect().rows()}")

    def report_total_return_against_each_witness(self, identified, tables):
        if not self.total_return_witnesses:
            return
        returns = total_return_of_each_day(*[tables[name].lazy() for name in ("bars_1day", "cash_dividends", "splits", "stock_dividends", "spin_offs")]).collect()
        in_percent = [SECURITY, DAY, KIND_OF_DAY, *[(pl.col(column) * 100).round(3).alias(column) for column in (TOTAL_RETURN, WITNESS_RETURN)]]
        for witness, datasets in self.total_return_witnesses.items():
            adjusted = self.rows_with_their_securities(datasets, identified.lookups, self.window_first_day, self.window_last_day, of_a_witness=True).filter(pl.col(SECURITY).is_not_null())
            compared = total_return_against_a_witness(returns.lazy(), total_return_of_an_adjusted_series(adjusted)).collect()
            bands = [(pl.col(GAP) <= band).mean().round(5).alias(f"within_{band}") for band in (0.0001, 0.001, 0.01)]
            by_kind = compared.group_by(KIND_OF_DAY).agg(pl.len().alias("days"), *bands).sort("days", KIND_OF_DAY, descending=[True, False])
            print(f"check 13, total return against {witness}: {compared.height} days; within 0.01%, 0.1%, 1%: {compared.select(bands).row(0)}; by kind of day: {by_kind.rows()}")
            print(f"  the largest gaps, in percent (security, day, kind, the set's, the witness's): {compared.head(30).select(in_percent).rows()}")
        print(f"  days a spin-off's received share has no price, so no total return: {returns.filter(pl.col(TOTAL_RETURN).is_null()).select(SECURITY, DAY).rows()}")

    def report_doubts_by_year(self, tables, doubts_of_the_minute_bars):
        for name, rows in tables.items():
            if DOUBTS not in self.tables[name].columns:
                continue
            day_column = next((column for column, dtype in self.tables[name].columns.items() if dtype == pl.Date), None)
            print(f"check 18, {name}: doubts by year: {doubts_by_year(rows.lazy(), day_column).collect().rows()}")
        minute_doubts = doubts_of_the_minute_bars.group_by(YEAR, DOUBTS).agg(pl.col(ROWS).sum()).sort(YEAR, DOUBTS)
        print(f"check 18, bars_1min: doubts by year: {minute_doubts.rows()}")

    def datasets_of_records(self):
        every_source = (
            self.spin_off_sources_by_trust, self.split_sources_by_trust, self.hand_entered_splits, self.cash_dividend_sources_by_trust, self.hand_entered_cash_dividends, self.stock_dividend_sources_by_trust,
            self.hand_entered_stock_dividends, self.exit_sources_by_trust,
        )
        return [dataset for datasets_by_source in every_source for datasets in datasets_by_source.values() for dataset in datasets]

    # Only a dataset filed under the ticker of the day can hold a record placed after its share's last trade.
    def report_records_placed_after_a_last_trade(self, identified):
        window = (self.window_first_day, self.window_last_day)
        days_after_trading_stops = lookup_days_after_trading_stops(identified.ticker_history.lazy(), identified.traded_days.lazy(), self.sessions_a_record_may_follow)
        tickers = identified.lookups[TICKER_OF_THE_DAY_FOR_RECORDS][TICKER].unique().to_list()
        links = self.rows_of_the_datasets(self.security_links, *window, counted_elsewhere=True).select(TICKER, EFFECTIVE_DATE)
        exit_records = [dataset(self.raw, self.files_read).read(self.window_first_day, END_OF_THE_FILES, tickers).select(TICKER, EFFECTIVE_DATE) for datasets in self.exit_sources_by_trust.values() for dataset in datasets]
        exit_records = pl.concat(exit_records) if exit_records else links.head(0)
        listed = {}
        for dataset in self.datasets_of_records():
            if dataset.ticker_meaning != TICKER_OF_THE_DAY_FOR_RECORDS:
                continue
            day_of_the_record = dataset.table.period_column
            records = dataset(self.raw, self.files_read).read(*window, tickers)
            with_no_reason = records_after_trading_stopped_with_no_name_change_or_merger(records, TICKER, day_of_the_record, days_after_trading_stops, links, exit_records).collect()
            if with_no_reason.height:
                listed[dataset.__name__] = with_no_reason.sort(TICKER, day_of_the_record).select(TICKER, day_of_the_record).rows()
        print(f"records dated after a last trade with no name change or exit in those days: {listed or 'none'}")
