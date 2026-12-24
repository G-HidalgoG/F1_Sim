# Times of the core (N3)

Measured on 2026-12-24 with `pytest -m slow -s tests/test_numba.py`, with nothing else running and the laptop plugged in.

**Machine:** Intel Core i7-14700HX (28 threads), 32 GB of RAM, Linux, Python 3.12, NumPy 2.4.6, Numba 0.68.1.

**Race:** Hungary, 70 laps from the first one, 22 cars, with traffic, overtaking, neutralizations, retirements, and random stops. Times leave out compiling and drawing the parameters.

| Version | Threads | N | Best (ms) | Median (ms) | Best, per race (µs) |
|---|---|---|---|---|---|
| NumPy | 1 | 20 | 534 | 539 | 26,703 |
| Numba | 28 | 100 | 4.8 | 9.0 | 48 |
| Numba | 28 | 1,000 | 23.4 | 32.1 | 23 |
| Numba | 28 | 10,000 | 231 | 242 | 23 |
| Numba | 28 | 50,000 | 1,146 | 1,157 | 23 |

The best of 3 (NumPy) or 7 runs.

| Threads, N = 5,000 | Best (ms) | Times faster than one |
|---|---|---|
| 1 | 1,111 | 1.0 |
| 2 | 683 | 1.6 |
| 4 | 371 | 3.0 |
| 8 | 204 | 5.4 |
| 16 | 154 | 7.2 |
| 28 | 116 | 9.6 |

- **One thread** takes 222 µs per race, 120 times less than the NumPy reference.
- **A decision** with 4 actions and 1,000 scenarios from the first lap would take about 0.1 s, against a limit of 5 s.
- **Compiling** takes 8.5 s the first time in each process. It is not kept on disk: Numba would not notice a change in `car.py` or `track.py`.
- **Drawing the parameters** of 1,000 races takes 135 ms, about six times what simulating them does. It is Python code from Block 4, called once per scenario and parameter. It was left as it is.
