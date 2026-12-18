// The tests of engine/tape.rs, in the model. That file names this one as its tests, so `cargo test` compiles it as a
// part of it, and the tests see what the file keeps to itself.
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
// to twenty minutes after it.
const FIRST_PRICES_KNOWN_AT: [i64; 4] = [8 * HOUR + MINUTE, 9 * HOUR + 40 * MINUTE, 11 * HOUR + 2 * MINUTE, 12 * HOUR + MINUTE];
const OTHER_PRICES_KNOWN_AT: [i64; 4] = [9 * HOUR, 10 * HOUR + 20 * MINUTE, 12 * HOUR + 5 * MINUTE, 13 * HOUR];

// One day whose hours run from seven to five, with its session from eight to four.
static ONE_DAY_FROM_SEVEN_TO_FIVE: Sessions<'static> = Sessions { pre_market_starts: &[7 * HOUR], session_starts: &[8 * HOUR], session_ends: &[16 * HOUR], after_hours_ends: &[17 * HOUR] };

fn the_bars() -> Bars<'static> {
    Bars { starts: &STARTS, ends: None, length: HOUR, opens: &OPENS, highs: Some(&HIGHS), lows: Some(&LOWS), closes: &CLOSES, finer: false }
}

fn tape_of_them(first_price_known: KnownFrom<'static>, other_prices_known: KnownFrom<'static>) -> Tape<'static> {
    match Tape::new(vec![the_bars()], vec![first_price_known], vec![other_prices_known], None) {
        Ok(tape) => tape,
        Err(why) => panic!("{why}"),
    }
}

fn each_way_of_stating_it() -> [(KnownFrom<'static>, KnownFrom<'static>); 4] {
    [
        (KnownFrom::AfterItsStart(0), KnownFrom::AsItEnds),
        (KnownFrom::AsItEnds, KnownFrom::AsItEnds),
        (KnownFrom::AfterItsStart(MINUTE), KnownFrom::AfterItsStart(HOUR + 5 * MINUTE)),
        (
            KnownFrom::At { moments: &FIRST_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: false },
            KnownFrom::At { moments: &OTHER_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: false },
        ),
    ]
}

fn first_price_known_at(known: &KnownFrom, bar_number: usize) -> i64 {
    known_at(known, &the_bars(), bar_number)
}

// For each way of stating when a bar's prices are known, at every date and every moment of knowledge: the bars handed
// out are those that had ended by the date and are known whole by the moment, each column cut at the same place, and no
// other; none that ended later, none that is not yet known, and none that is both held back.
#[test]
fn bars_handed_out_had_ended_by_the_date_and_are_known_by_the_moment_and_no_other() {
    for (first_price_known, other_prices_known) in each_way_of_stating_it() {
        let tape = tape_of_them(first_price_known, other_prices_known);
        for ended_by in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
            for known_by in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
                let mut wanted = 0;
                for bar_number in 0..STARTS.len() {
                    let known_whole_at = first_price_known_at(&first_price_known, bar_number).max(known_at(&other_prices_known, &the_bars(), bar_number));
                    if STARTS[bar_number] + HOUR <= ended_by && known_whole_at <= known_by {
                        wanted += 1;
                    }
                }
                let handed = tape.handed(0, ended_by, known_by);
                let columns = (handed.starts.len(), handed.opens.len(), handed.highs.unwrap().len(), handed.lows.unwrap().len(), handed.closes.len());
                assert_eq!(columns, (wanted, wanted, wanted, wanted, wanted), "ended by {ended_by}, known by {known_by}");
            }
        }
    }
}

// The first price handed out is that of the bar under way at the date, only where it is known by the moment, and with
// nothing of the bar but that price.
#[test]
fn first_price_handed_out_is_known_by_the_moment_and_tells_nothing_else_of_its_bar() {
    for (first_price_known, other_prices_known) in each_way_of_stating_it() {
        let tape = tape_of_them(first_price_known, other_prices_known);
        for at in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
            for known_by in ((7 * HOUR)..(14 * HOUR)).step_by(TEN_MINUTES) {
                let mut wanted = None;
                for (bar_number, start) in STARTS.iter().enumerate() {
                    if *start <= at && at < start + HOUR && first_price_known_at(&first_price_known, bar_number) <= known_by {
                        wanted = Some(bar_number);
                    }
                }
                match (tape.first_price_of_the_bar_under_way(0, at, known_by), wanted) {
                    (None, None) => {}
                    (Some((bar_number, at_its_open)), Some(expected)) => {
                        assert_eq!((bar_number, at_its_open.start, at_its_open.prices.open), (expected, STARTS[expected], OPENS[expected]), "at {at}, known by {known_by}");
                        assert!(at_its_open.prices.high.is_nan() && at_its_open.prices.low.is_nan() && at_its_open.prices.close.is_nan(), "at {at}, known by {known_by}");
                    }
                    (handed, expected) => panic!("at {at}, known by {known_by}: handed the first price of bar {:?}, where bar {expected:?} is the one", handed.map(first_of_the_pair)),
                }
            }
        }
    }
}

fn first_of_the_pair(pair: (usize, Bar)) -> usize {
    pair.0
}

// The hour from ten has no bar. That is certain by the clock where the prices are known by the clock; where each bar
// states its own moments, only once a later bar is known, or after everything.
#[test]
fn stretch_with_no_bar_is_known_to_have_none_only_when_its_dataset_can_say_so() {
    let (start, end) = (10 * HOUR, 11 * HOUR);
    let as_the_bar_starts = tape_of_them(KnownFrom::AfterItsStart(0), KnownFrom::AsItEnds);
    assert!(!as_the_bar_starts.it_is_known_to_have_no_bar(0, start, end, start - 1) && as_the_bar_starts.it_is_known_to_have_no_bar(0, start, end, start));
    let as_the_bar_ends = tape_of_them(KnownFrom::AsItEnds, KnownFrom::AsItEnds);
    assert!(!as_the_bar_ends.it_is_known_to_have_no_bar(0, start, end, end - 1) && as_the_bar_ends.it_is_known_to_have_no_bar(0, start, end, end));
    assert!(!as_the_bar_ends.first_price_is_settled(0, start, end, end - 1) && as_the_bar_ends.first_price_is_settled(0, start, end, end));
    let stated_for_each_bar = tape_of_them(
        KnownFrom::At { moments: &FIRST_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: false },
        KnownFrom::At { moments: &OTHER_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: false },
    );
    let the_next_bar_s_first_price_is_known_at = 11 * HOUR + 2 * MINUTE;
    assert!(!stated_for_each_bar.it_is_known_to_have_no_bar(0, start, end, the_next_bar_s_first_price_is_known_at - 1));
    assert!(stated_for_each_bar.it_is_known_to_have_no_bar(0, start, end, the_next_bar_s_first_price_is_known_at));
    let the_last_hour = (13 * HOUR, 14 * HOUR);
    assert!(!stated_for_each_bar.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 20 * HOUR) && stated_for_each_bar.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, AFTER_EVERYTHING));
    // Where the dataset says a value with no moment counts from the end of its day's hours, here five o'clock: a stretch
    // with no bar is known to have none from then, and sooner where a later bar is known.
    let by_the_end_of_the_day = match Tape::new(
        vec![the_bars()],
        vec![KnownFrom::At { moments: &FIRST_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: true }],
        vec![KnownFrom::At { moments: &OTHER_PRICES_KNOWN_AT, absent_by_the_end_of_the_day_s_hours: true }],
        Some(&ONE_DAY_FROM_SEVEN_TO_FIVE),
    ) {
        Ok(tape) => tape,
        Err(why) => panic!("{why}"),
    };
    assert!(!by_the_end_of_the_day.it_is_known_to_have_no_bar(0, start, end, the_next_bar_s_first_price_is_known_at - 1) && by_the_end_of_the_day.it_is_known_to_have_no_bar(0, start, end, the_next_bar_s_first_price_is_known_at));
    assert!(!by_the_end_of_the_day.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 17 * HOUR - 1) && by_the_end_of_the_day.it_is_known_to_have_no_bar(0, the_last_hour.0, the_last_hour.1, 17 * HOUR));
    // A stretch that has a bar is never known to have none, and is settled when its prices are known.
    assert!(!stated_for_each_bar.it_is_known_to_have_no_bar(0, 9 * HOUR, 10 * HOUR, AFTER_EVERYTHING));
    assert!(!stated_for_each_bar.first_price_is_settled(0, 9 * HOUR, 10 * HOUR, 9 * HOUR + 39 * MINUTE) && stated_for_each_bar.first_price_is_settled(0, 9 * HOUR, 10 * HOUR, 9 * HOUR + 40 * MINUTE));
    assert!(!stated_for_each_bar.whole_bar_is_settled(0, 9 * HOUR, 10 * HOUR, 10 * HOUR + 19 * MINUTE) && stated_for_each_bar.whole_bar_is_settled(0, 9 * HOUR, 10 * HOUR, 10 * HOUR + 20 * MINUTE));
}

// A price stated as known before it exists, or before the price of an earlier bar, is refused.
#[test]
fn moments_that_lie_before_their_bar_or_go_back_are_refused() {
    let before_its_bar_starts = [8 * HOUR - 1, 9 * HOUR, 11 * HOUR, 12 * HOUR];
    let going_back = [9 * HOUR + 10 * MINUTE, 9 * HOUR, 11 * HOUR, 12 * HOUR];
    for moments in [&before_its_bar_starts, &going_back] {
        let stated = KnownFrom::At { moments, absent_by_the_end_of_the_day_s_hours: false };
        assert!(Tape::new(vec![the_bars()], vec![stated], vec![KnownFrom::AsItEnds], None).is_err());
    }
    let too_few = [8 * HOUR, 9 * HOUR];
    assert!(Tape::new(vec![the_bars()], vec![KnownFrom::At { moments: &too_few, absent_by_the_end_of_the_day_s_hours: false }], vec![KnownFrom::AsItEnds], None).is_err());
}

// The clock of a table by the hour, with one day's sessions from seven to seventeen: a stretch is under way only inside
// those hours, strictly between its edges.
#[test]
fn stretch_is_under_way_strictly_inside_it_and_only_in_the_hours_bars_can_lie_in() {
    let (pre_market_starts, session_starts, session_ends, after_hours_ends) = ([7 * HOUR], [8 * HOUR], [16 * HOUR], [17 * HOUR]);
    let sessions = Sessions { pre_market_starts: &pre_market_starts, session_starts: &session_starts, session_ends: &session_ends, after_hours_ends: &after_hours_ends };
    let by_the_hour = Stretches { length: HOUR, sessions: Some(&sessions) };
    assert_eq!(by_the_hour.under_way_at(9 * HOUR + 600), Some((9 * HOUR, 10 * HOUR)));
    assert_eq!(by_the_hour.under_way_at(9 * HOUR), None);
    assert_eq!(by_the_hour.under_way_at(6 * HOUR + 600), None);
    assert_eq!(by_the_hour.under_way_at(17 * HOUR + 600), None);
    assert_eq!(by_the_hour.under_way_at(16 * HOUR + 600), Some((16 * HOUR, 17 * HOUR)));
    assert_eq!(by_the_hour.next_edge_after(9 * HOUR + 600), Some(10 * HOUR));
    assert_eq!(by_the_hour.next_edge_after(3 * HOUR), Some(7 * HOUR));
    assert_eq!(by_the_hour.next_edge_after(16 * HOUR), Some(17 * HOUR));
    assert_eq!(by_the_hour.next_edge_after(17 * HOUR), None);
    assert_eq!((by_the_hour.starting_at(9 * HOUR), by_the_hour.starting_at(9 * HOUR + 600), by_the_hour.starting_at(17 * HOUR)), (Some((9 * HOUR, 10 * HOUR)), None, None));
    assert_eq!((by_the_hour.ending_at(9 * HOUR), by_the_hour.ending_at(7 * HOUR), by_the_hour.ending_at(17 * HOUR)), (Some((8 * HOUR, 9 * HOUR)), None, Some((16 * HOUR, 17 * HOUR))));
    assert_eq!((by_the_hour.first_starting_from(9 * HOUR + 600), by_the_hour.first_starting_from(3 * HOUR), by_the_hour.first_starting_from(17 * HOUR)), (Some((10 * HOUR, 11 * HOUR)), Some((7 * HOUR, 8 * HOUR)), None));
    let by_the_day = Stretches { length: 0, sessions: Some(&sessions) };
    assert_eq!((by_the_day.under_way_at(9 * HOUR), by_the_day.under_way_at(8 * HOUR), by_the_day.under_way_at(16 * HOUR)), (Some((8 * HOUR, 16 * HOUR)), None, None));
    assert_eq!((by_the_day.starting_at(8 * HOUR), by_the_day.ending_at(16 * HOUR), by_the_day.starting_at(9 * HOUR)), (Some((8 * HOUR, 16 * HOUR)), Some((8 * HOUR, 16 * HOUR)), None));
    assert_eq!((by_the_day.next_edge_after(7 * HOUR), by_the_day.next_edge_after(8 * HOUR), by_the_day.next_edge_after(16 * HOUR)), (Some(8 * HOUR), Some(16 * HOUR), None));
    assert_eq!((by_the_day.first_starting_from(8 * HOUR), by_the_day.first_starting_from(8 * HOUR + 1)), (Some((8 * HOUR, 16 * HOUR)), None));
}
