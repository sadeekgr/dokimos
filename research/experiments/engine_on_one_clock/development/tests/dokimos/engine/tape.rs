// The tests of engine/tape.rs, in the model on one clock. That file names this one as its tests, so `cargo test`
// compiles it as a part of it, and the tests see what the file keeps to itself.
use super::*;

const HOUR: i64 = 3_600;
const MINUTE: i64 = 60;
const TEN_MINUTES: usize = 600;

// Bars by the hour from eight to one, with none in the hour from ten.
const STARTS: [i64; 4] = [8 * HOUR, 9 * HOUR, 11 * HOUR, 12 * HOUR];
const OPENS: [f64; 4] = [100.0, 101.0, 102.0, 103.0];
const HIGHS: [f64; 4] = [100.5, 101.5, 102.5, 103.5];
const LOWS: [f64; 4] = [99.5, 100.5, 101.5, 102.5];
const CLOSES: [f64; 4] = [100.2, 101.2, 102.2, 103.2];
// A first price stated for each bar, from one minute to forty after its start, and the other prices from the bar's end
// to seventy minutes after it: the second bar's other prices are stated as known only at ten past eleven, after the
// third bar's first price, at two past eleven.
const FIRST_PRICES_KNOWN_AT: [i64; 4] = [8 * HOUR + MINUTE, 9 * HOUR + 40 * MINUTE, 11 * HOUR + 2 * MINUTE, 12 * HOUR + MINUTE];
const OTHER_PRICES_KNOWN_AT: [i64; 4] = [9 * HOUR, 11 * HOUR + 10 * MINUTE, 12 * HOUR + 5 * MINUTE, 13 * HOUR];
// One day whose hours run from seven to five, with its session from eight to four.
static ONE_DAY_FROM_SEVEN_TO_FIVE: Sessions<'static> = Sessions { pre_market_starts: &[7 * HOUR], session_starts: &[8 * HOUR], session_ends: &[16 * HOUR], after_hours_ends: &[17 * HOUR] };

fn the_bars() -> Bars<'static> {
    Bars { starts: &STARTS, ends: None, length: HOUR, opens: &OPENS, highs: Some(&HIGHS), lows: Some(&LOWS), closes: &CLOSES, finer: false }
}

fn tape_of_them(first_price_known: KnownFrom<'static>, other_prices_known: KnownFrom<'static>, sessions: Option<&'static Sessions<'static>>) -> Tape<'static> {
    match Tape::new(vec![the_bars()], vec![first_price_known], vec![other_prices_known], sessions) {
        Ok(tape) => tape,
        Err(why) => panic!("{why}"),
    }
}

fn stated_for_each_bar(absent_by_the_end_of_the_day_s_hours: bool) -> (KnownFrom<'static>, KnownFrom<'static>) {
    (KnownFrom::At { moments: &FIRST_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours }, KnownFrom::At { moments: &OTHER_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours })
}

fn each_way_of_stating_it() -> [(KnownFrom<'static>, KnownFrom<'static>); 4] {
    [(KnownFrom::AfterItsStart(0), KnownFrom::AsItEnds), (KnownFrom::AsItEnds, KnownFrom::AsItEnds), (KnownFrom::AfterItsStart(MINUTE), KnownFrom::AfterItsStart(HOUR + 5 * MINUTE)), stated_for_each_bar(false)]
}

// The moments each bar's first price and the whole of it are learned at, worked out apart: a value is learned at its own
// stated moment, or when everything that happened before it in its security is learned, whichever is later.
fn learned_apart(first_price_known: &KnownFrom, other_prices_known: &KnownFrom) -> ([i64; 4], [i64; 4]) {
    let (mut first, mut whole, mut so_far) = ([0; 4], [0; 4], i64::MIN);
    for bar_number in 0..STARTS.len() {
        so_far = so_far.max(known_at(first_price_known, &the_bars(), bar_number));
        first[bar_number] = so_far;
        so_far = so_far.max(known_at(other_prices_known, &the_bars(), bar_number));
        whole[bar_number] = so_far;
    }
    (first, whole)
}

// For each way of stating when a bar's prices are known, at every date and every moment of knowledge: the bars handed
// out are those that had ended by the date and are learned whole by the moment, each column cut at the same place, and
// no other. A first price is handed out from the moment it is learned, never before, with nothing else of its bar.
#[test]
fn nothing_is_handed_out_before_it_is_learned() {
    for (first_price_known, other_prices_known) in each_way_of_stating_it() {
        let tape = tape_of_them(first_price_known, other_prices_known, None);
        let (first, whole) = learned_apart(&first_price_known, &other_prices_known);
        for known_by in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
            for ended_by in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
                let mut wanted = 0;
                for bar_number in 0..STARTS.len() {
                    if STARTS[bar_number] + HOUR <= ended_by && whole[bar_number] <= known_by {
                        wanted += 1;
                    }
                }
                let handed = tape.handed(0, ended_by, known_by);
                let columns = (handed.starts.len(), handed.opens.len(), handed.highs.unwrap().len(), handed.lows.unwrap().len(), handed.closes.len());
                assert_eq!(columns, (wanted, wanted, wanted, wanted, wanted), "ended by {ended_by}, known by {known_by}");
            }
            for bar_number in 0..STARTS.len() + 1 {
                let is_learned = bar_number < STARTS.len() && first[bar_number] <= known_by;
                assert_eq!(tape.first_price_known(0, bar_number, known_by).is_some(), is_learned, "the first price of bar {bar_number}, known by {known_by}");
                match tape.first_price_of(0, bar_number, known_by) {
                    Some(at_its_open) => {
                        assert!(is_learned && at_its_open.prices.open == OPENS[bar_number] && at_its_open.start == STARTS[bar_number]);
                        assert!(at_its_open.prices.high.is_nan() && at_its_open.prices.low.is_nan() && at_its_open.prices.close.is_nan());
                    }
                    None => assert!(!is_learned),
                }
                let is_learned_whole = bar_number < STARTS.len() && whole[bar_number] <= known_by;
                assert_eq!(tape.whole_bar_known(0, bar_number, known_by).is_some(), is_learned_whole, "the whole of bar {bar_number}, known by {known_by}");
            }
        }
    }
}

// The bars of a security are learned in the order they happened in. The third bar's first price is stated as known at
// two past eleven, before the second bar's other prices, at ten past eleven: it is learned only then.
#[test]
fn bar_is_learned_no_sooner_than_the_bar_before_it() {
    let (first_price_known, other_prices_known) = stated_for_each_bar(false);
    let tape = tape_of_them(first_price_known, other_prices_known, None);
    let the_second_is_whole_at = 11 * HOUR + 10 * MINUTE;
    assert_eq!(tape.first_price_known(0, 2, the_second_is_whole_at - 1), None);
    assert_eq!(tape.first_price_known(0, 2, the_second_is_whole_at), Some((11 * HOUR, the_second_is_whole_at)));
    assert_eq!(tape.whole_bar_known(0, 1, the_second_is_whole_at), Some((10 * HOUR, the_second_is_whole_at)));
    assert_eq!((tape.first_prices_known_before(0, the_second_is_whole_at), tape.first_prices_known_before(0, the_second_is_whole_at + 1)), (2, 3));
    assert_eq!((tape.whole_bars_known_by(0, the_second_is_whole_at - 1), tape.whole_bars_known_by(0, the_second_is_whole_at)), (1, 2));
    assert!(!tape.bars_that_started_before_are_known(0, 10 * HOUR, the_second_is_whole_at - 1) && tape.bars_that_started_before_are_known(0, 10 * HOUR, the_second_is_whole_at));
}

// The hour from ten has no bar. That is certain by the clock where the prices are known by the clock; where each bar
// states its own moments, once a later bar is learned, as its day's hours end where the dataset says so, or after
// everything.
#[test]
fn stretch_with_no_bar_is_known_to_have_none_only_when_its_dataset_can_say_so() {
    let (start, end) = (10 * HOUR, 11 * HOUR);
    let as_the_bar_starts = tape_of_them(KnownFrom::AfterItsStart(0), KnownFrom::AsItEnds, None);
    assert!(!as_the_bar_starts.it_is_known_to_have_no_bar(0, start, end, start - 1) && as_the_bar_starts.it_is_known_to_have_no_bar(0, start, end, start));
    let as_the_bar_ends = tape_of_them(KnownFrom::AsItEnds, KnownFrom::AsItEnds, None);
    assert!(!as_the_bar_ends.it_is_known_to_have_no_bar(0, start, end, end - 1) && as_the_bar_ends.it_is_known_to_have_no_bar(0, start, end, end));
    assert!(!as_the_bar_ends.whole_bar_is_settled(0, start, end, end - 1) && as_the_bar_ends.whole_bar_is_settled(0, start, end, end));
    let (first_price_known, other_prices_known) = stated_for_each_bar(false);
    let each_states_its_own = tape_of_them(first_price_known, other_prices_known, None);
    let the_next_bar_is_learned_from = 11 * HOUR + 10 * MINUTE;
    assert!(!each_states_its_own.it_is_known_to_have_no_bar(0, start, end, the_next_bar_is_learned_from - 1) && each_states_its_own.it_is_known_to_have_no_bar(0, start, end, the_next_bar_is_learned_from));
    let the_last_hour = (13 * HOUR, 14 * HOUR);
    assert!(!each_states_its_own.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 20 * HOUR) && each_states_its_own.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, AFTER_EVERYTHING));
    let (first_price_known, other_prices_known) = stated_for_each_bar(true);
    let by_the_end_of_the_day = tape_of_them(first_price_known, other_prices_known, Some(&ONE_DAY_FROM_SEVEN_TO_FIVE));
    assert!(!by_the_end_of_the_day.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 17 * HOUR - 1) && by_the_end_of_the_day.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 17 * HOUR));
    // A stretch that has a bar is never known to have none, and is settled when its bar is learned whole.
    assert!(!each_states_its_own.it_is_known_to_have_no_bar(0, 9 * HOUR, 10 * HOUR, AFTER_EVERYTHING));
    assert!(!each_states_its_own.whole_bar_is_settled(0, 9 * HOUR, 10 * HOUR, 11 * HOUR + 9 * MINUTE) && each_states_its_own.whole_bar_is_settled(0, 9 * HOUR, 10 * HOUR, 11 * HOUR + 10 * MINUTE));
}

// A price stated as known before it exists is refused, and so are moments that do not match the bars.
#[test]
fn moments_that_lie_before_their_bar_or_do_not_match_the_bars_are_refused() {
    let before_its_bar_starts = [8 * HOUR - 1, 9 * HOUR, 11 * HOUR, 12 * HOUR];
    let stated = KnownFrom::At { moments: &before_its_bar_starts, absent_by_the_end_of_the_day_s_hours: false };
    assert!(Tape::new(vec![the_bars()], vec![stated], vec![KnownFrom::AsItEnds], None).is_err());
    let too_few = [8 * HOUR, 9 * HOUR];
    assert!(Tape::new(vec![the_bars()], vec![KnownFrom::At { moments: &too_few, absent_by_the_end_of_the_day_s_hours: false }], vec![KnownFrom::AsItEnds], None).is_err());
}

// The clock of a table by the hour, with one day's sessions from seven to seventeen: a stretch is under way only inside
// those hours, strictly between its edges.
#[test]
fn stretch_is_under_way_strictly_inside_it_and_only_in_the_hours_bars_can_lie_in() {
    let by_the_hour = Stretches { length: HOUR, sessions: Some(&ONE_DAY_FROM_SEVEN_TO_FIVE) };
    assert_eq!(by_the_hour.under_way_at(9 * HOUR + 600), Some((9 * HOUR, 10 * HOUR)));
    assert_eq!(by_the_hour.under_way_at(9 * HOUR), None);
    assert_eq!(by_the_hour.under_way_at(6 * HOUR + 600), None);
    assert_eq!(by_the_hour.under_way_at(17 * HOUR + 600), None);
    assert_eq!(by_the_hour.under_way_at(16 * HOUR + 600), Some((16 * HOUR, 17 * HOUR)));
    assert_eq!((by_the_hour.first_starting_from(9 * HOUR + 600), by_the_hour.first_starting_from(3 * HOUR), by_the_hour.first_starting_from(17 * HOUR)), (Some((10 * HOUR, 11 * HOUR)), Some((7 * HOUR, 8 * HOUR)), None));
    assert_eq!((by_the_hour.last_starting_before(9 * HOUR + 600), by_the_hour.last_starting_before(9 * HOUR), by_the_hour.last_starting_before(20 * HOUR), by_the_hour.last_starting_before(7 * HOUR)), (Some((9 * HOUR, 10 * HOUR)), Some((8 * HOUR, 9 * HOUR)), Some((16 * HOUR, 17 * HOUR)), None));
    let by_the_day = Stretches { length: 0, sessions: Some(&ONE_DAY_FROM_SEVEN_TO_FIVE) };
    assert_eq!((by_the_day.under_way_at(9 * HOUR), by_the_day.under_way_at(8 * HOUR), by_the_day.under_way_at(16 * HOUR)), (Some((8 * HOUR, 16 * HOUR)), None, None));
    assert_eq!((by_the_day.first_starting_from(8 * HOUR), by_the_day.first_starting_from(8 * HOUR + 1)), (Some((8 * HOUR, 16 * HOUR)), None));
    assert_eq!((by_the_day.last_starting_before(8 * HOUR), by_the_day.last_starting_before(8 * HOUR + 1), by_the_day.last_starting_before(20 * HOUR)), (None, Some((8 * HOUR, 16 * HOUR)), Some((8 * HOUR, 16 * HOUR))));
}
