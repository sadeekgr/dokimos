# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/written_code/the_cost_of_another_process.py
#
# The strongest way to keep written code from the data is to run it in a process of its own that is given rows and
# gives numbers back, and can open nothing. The plan keeps that for generated code, later (PLAN 7.10, 8.5). What would
# it cost at each decision? Here a second Python process is handed rows and answers with their average, as a calculation
# would: 200 closes (one fund), and 150,000 closes (every security's last 253). The time is for the round trip alone:
# this experiment does not take the second process's rights away, which is the operating system's work.
import multiprocessing
import time

import numpy as np


def answers_with_the_average(its_end):
    while True:
        rows = its_end.recv()
        if rows is None:
            return
        its_end.send(float(np.mean(rows)))


def main():
    our_end, its_end = multiprocessing.Pipe()
    other = multiprocessing.Process(target=answers_with_the_average, args=(its_end,))
    other.start()
    chance = np.random.default_rng(1)
    for rows_handed, times in ((200, 20_000), (150_000, 400)):
        rows = chance.normal(100.0, 5.0, rows_handed)
        our_end.send(rows)
        our_end.recv()
        started = time.perf_counter()
        for _ in range(times):
            our_end.send(rows)
            our_end.recv()
        across = (time.perf_counter() - started) / times
        started = time.perf_counter()
        for _ in range(times):
            float(np.mean(rows.copy()))
        here = (time.perf_counter() - started) / times
        print(f"{rows_handed:,} closes handed: {across * 1e6:,.0f} millionths of a second there and back in another process, {here * 1e6:,.1f} in this one")
    our_end.send(None)
    other.join()


if __name__ == "__main__":
    main()
