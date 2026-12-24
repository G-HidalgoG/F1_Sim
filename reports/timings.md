# Times of the core (N3)

Measured on 2026-12-24 with `pytest -m slow -s tests/test_numba.py`, with no other test running. Measured again in Block 15, because the core draws the track status at the end of the lap instead of at the start: the times are the same as before, within what changes from one run to another.

**Machine:** Intel Core i7-14700HX (28 threads), 32 GB of RAM, Linux, Python 3.12, NumPy 2.4.6, Numba 0.68.1.

**Race:** Hungary, 70 laps from the first one, 22 cars, with traffic, overtaking, neutralizations, retirements, and random stops. Times leave out compiling and drawing the parameters.

| Version | Threads | N | Best (ms) | Median (ms) | Best, per race (µs) |
|---|---|---|---|---|---|
| NumPy | 1 | 20 | 543 | 544 | 27,138 |
| Numba | 28 | 100 | 3.9 | 7.7 | 39 |
| Numba | 28 | 1,000 | 23.1 | 30.9 | 23 |
| Numba | 28 | 10,000 | 237 | 251 | 24 |
| Numba | 28 | 50,000 | 1,150 | 1,188 | 23 |

The best of 3 (NumPy) or 7 runs.

| Threads, N = 5,000 | Best (ms) | Times faster than one |
|---|---|---|
| 1 | 1,116 | 1.0 |
| 2 | 678 | 1.6 |
| 4 | 369 | 3.0 |
| 8 | 201 | 5.6 |
| 16 | 155 | 7.2 |
| 28 | 113 | 9.9 |

- **One thread** takes 223 µs per race, 120 times less than the NumPy reference.
- **A decision** with 4 actions and 1,000 scenarios from the first lap would take about 0.1 s, against a limit of 5 s.
- **Compiling** takes 9.8 s the first time in each process. It is not kept on disk: Numba would not notice a change in `car.py` or `track.py`.
- **Drawing the parameters** of 1,000 races takes 93 ms, about four times what simulating them does. It is Python code from Block 4, called once per scenario and parameter. It was left as it is.

## Tables of the policies

Hungary, 70 laps. Best of 7 runs for one table and of 9 for the races; the 50 tables were built once. The code of Block 8 was measured in the same session, taking turns with the new one: two times each, and here the best of both.

| What | Block 15 | Block 8 |
|---|---|---|
| Table of a car alone | 14 ms | 19 ms |
| The 50 tables of the rivals, with their draws (23 MB) | 1.2 s, once per race | 1.4 s |
| A full race of 20 cars, all with the same table (28 threads, N = 5,000) | 18.5 µs | 18.3 µs |
| The same, with the 50 tables | 20.3 µs | 20.0 µs |

The first table also takes about 3.7 s to compile, once per process.
