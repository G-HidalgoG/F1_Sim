# Times of the core (N3)

Measured on 2026-12-24 with `pytest -m slow -s tests/test_numba.py`, with no other test running. Measured again in Block 8, because the table of actions has one more dimension, the time in the track status: the times are the same as before, within what changes from one run to another.

**Machine:** Intel Core i7-14700HX (28 threads), 32 GB of RAM, Linux, Python 3.12, NumPy 2.4.6, Numba 0.68.1.

**Race:** Hungary, 70 laps from the first one, 22 cars, with traffic, overtaking, neutralizations, retirements, and random stops. Times leave out compiling and drawing the parameters.

| Version | Threads | N | Best (ms) | Median (ms) | Best, per race (µs) |
|---|---|---|---|---|---|
| NumPy | 1 | 20 | 531 | 538 | 26,561 |
| Numba | 28 | 100 | 4.6 | 12.9 | 46 |
| Numba | 28 | 1,000 | 21.5 | 23.0 | 21 |
| Numba | 28 | 10,000 | 240 | 244 | 24 |
| Numba | 28 | 50,000 | 1,143 | 1,167 | 23 |

The best of 3 (NumPy) or 7 runs.

| Threads, N = 5,000 | Best (ms) | Times faster than one |
|---|---|---|
| 1 | 1,111 | 1.0 |
| 2 | 677 | 1.6 |
| 4 | 368 | 3.0 |
| 8 | 204 | 5.4 |
| 16 | 154 | 7.2 |
| 28 | 113 | 9.8 |

- **One thread** takes 222 µs per race, 120 times less than the NumPy reference.
- **A decision** with 4 actions and 1,000 scenarios from the first lap would take about 0.1 s, against a limit of 5 s.
- **Compiling** takes 8.8 s the first time in each process. It is not kept on disk: Numba would not notice a change in `car.py` or `track.py`.
- **Drawing the parameters** of 1,000 races takes 128 ms, about six times what simulating them does. It is Python code from Block 4, called once per scenario and parameter. It was left as it is.

## Tables of the policies (Block 8)

Hungary, 70 laps. Best of 7 runs for one table and of 9 for the races; the 50 tables were built once.

| What | Time |
|---|---|
| Table of a car alone | 18 ms |
| The 50 tables of the rivals, with their draws (23 MB) | 1.4 s, once per race |
| A full race of 20 cars, all with the same table (28 threads, N = 5,000) | 18.2 µs |
| The same, with the 50 tables | 20.5 µs |

The first table also takes about 4.5 s to compile, once per process.
