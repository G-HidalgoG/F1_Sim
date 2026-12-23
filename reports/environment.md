# Environment check (Block 1)

Checked on 2026-12-23. Everything the spec needs works, with the notes below.
The checks are in `tests/test_environment.py`; the figures come from the adapters in `pitwall/io/`.

## Machine and versions

Intel Core i7-14700HX (28 threads), 32 GB of RAM, NVIDIA RTX 5070 Laptop with 8 GB, driver 595.112.07, Linux, Python 3.12.3.

NumPy 2.4.6, Numba 0.68.1, numba-cuda 0.30.4, CuPy 14.3.0 with CUDA 13. All versions are pinned in `pyproject.toml`. NumPy 2.5.5 was tried first: numba-cuda fails with it because `np.row_stack` no longer exists.

## Libraries

| Check | Result |
|---|---|
| `@njit` function that calls another one, from Python | Same integers as plain Python |
| The same, in parallel on the CPU with `prange` | Same integers |
| The same, from a `numba-cuda` kernel | Same integers |
| CuPy: copy to the GPU, sort, and copy back | Works |

4,096 scenarios were compared. Decorating with `@njit` is enough, so the fallback in `specs/compute.md` is not needed.

## OpenF1: Hungary 2026

Session 11342, 22 cars, 70 laps.

| Data | Found |
|---|---|
| Laps and sectors | 1,432 laps; 3 without lap time, and 4, 2, and 3 without the time of sectors 1, 2, and 3 |
| Compound and age | 67 stints, none with missing data; 3 laps belong to no stint (see below) |
| Gaps | 29,593 rows for the 22 cars; `interval` is missing in 329 and `gap_to_leader` in 125 |
| Pit stops | 45; time in the pit lane always present, stationary time missing in 12 |
| Race control | 81 messages, including one VSC and sector yellow flags |

**Laps without a stint:** three laps belong to no stint, so they have no compound or age: car 77 lap 14, car 11 lap 49, and car 81 lap 56. They are the same three laps without a lap time, the last ones of the retired cars. The other 1,429 laps fall in exactly one stint. Block 3 must keep these three rows, with compound and age missing, instead of dropping them when it joins laps and stints.

## Jolpica: Hungary 2026

Round 11.

- **Laps:** 1,429, all of them also in OpenF1.
- **Match:** from lap 2 on, every time is identical. On lap 1, OpenF1 is 0.241 to 0.476 s longer, depending on the car.
- **Missing times:** it covers none of the 3. They are the unfinished last laps of the three retired cars (11, 77, and 81), so no later gap is affected.

Effect of the source of lap 1 on the order given by the sum of lap times, against Jolpica's positions:

| Lap 1 from | Different positions |
|---|---|
| OpenF1 | 8 of 1,429 |
| Jolpica | 0 of 1,429 |

With Jolpica's lap 1, the sum equals the official time to the millisecond for 17 of the 19 cars that have one. Cars 44 and 87 differ by exactly 5 s, the penalty race control announced for each of them. The three retired cars have no official time.

## Limits

- One race was checked. Other races may have more missing data.
- The figures are from a finished race; nothing was checked live.
- `torch` was not installed. Version 2.16.0 cannot be installed next to `cupy-cuda13x[ctk]` 14.3.0, because they ask for different versions of `nvidia-cublas`. To be solved before Block 9.
