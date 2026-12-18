// The times must rise or stay the same from one row to the next. A row known exactly at `now` is known.
pub fn rows_known_by(known_times: &[i64], now: i64) -> usize {
    let (mut known, mut not_known) = (0, known_times.len());
    while known < not_known {
        let middle = known + (not_known - known) / 2;
        if known_times[middle] <= now {
            known = middle + 1;
        } else {
            not_known = middle;
        }
    }
    known
}

// The codes must rise or stay the same from one row to the next: the rows of one subject are then one stretch, from
// its first row to the row before `after_last`. A subject with no row gives an empty stretch.
pub fn rows_of_a_subject<Code: Copy + PartialOrd>(codes: &[Code], code: Code) -> (usize, usize) {
    let (mut first, mut not_before) = (0, codes.len());
    while first < not_before {
        let middle = first + (not_before - first) / 2;
        if codes[middle] < code {
            first = middle + 1;
        } else {
            not_before = middle;
        }
    }
    let (mut after_last, mut of_a_later_subject) = (first, codes.len());
    while after_last < of_a_later_subject {
        let middle = after_last + (of_a_later_subject - after_last) / 2;
        if codes[middle] <= code {
            after_last = middle + 1;
        } else {
            of_a_later_subject = middle;
        }
    }
    (first, after_last)
}

// For each subject asked for: its first row, and the row after the last of its rows known at `latest`. The rows must
// lie by subject, and by known time within a subject. A code too large for the file's codes is of no row of the file.
pub fn known_rows_of_each_subject<Code: Copy + PartialOrd + TryFrom<u32>>(codes: &[Code], known_times: &[i64], asked: &[u32], latest: i64) -> Vec<(usize, usize)> {
    let mut known_rows = Vec::with_capacity(asked.len());
    for code in asked {
        let (first, after_last) = match Code::try_from(*code) {
            Ok(code) => rows_of_a_subject(codes, code),
            Err(_) => (codes.len(), codes.len()),
        };
        known_rows.push((first, first + rows_known_by(&known_times[first..after_last], latest)));
    }
    known_rows
}
