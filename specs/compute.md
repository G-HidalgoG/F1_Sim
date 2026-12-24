# Parallel computation

## Idea

Scenarios are independent, so the parallelism is over $N$. Within a scenario, on-track encounters go in order from front to back and are not parallelized. That is why the core is written as **one function that simulates one scenario**, launched many times at once.

## Versions

| Version | Purpose | How |
|---|---|---|
| NumPy | Reference, meant to be read and checked | Simple loops |
| Numba on CPU | Working version | `@njit(parallel=True)` and `prange` over scenarios |
| Numba on GPU | Very large batches | `numba-cuda` package, one scenario per thread |
| CuPy | Operations on whole arrays: statistics, preparing data for networks, selection | CuPy arrays |

The core is not written with CuPy array operations: on-track encounters depend on the result of the previous car, so a pass over the cars would be needed anyway. If `numba-cuda` causes problems, the alternative is the same core in CUDA C launched from CuPy with `RawKernel`.

The single-car functions (`car.py`, `track.py`, `rng.py`) are written once, **decorated with `@njit`**, and called the same way from the NumPy reference, the parallel CPU core, and the GPU kernel. Block 1 checks this with two functions, one inside the other.

Only if that fails, they are written undecorated and each version wraps them: `@njit` on CPU and `@cuda.jit(device=True)` on GPU. Wrapping only the outer function is not enough, because Numba does not accept a plain Python function called inside it. Each version wraps the inner functions first, and then wraps a copy of the outer one whose global names point to them (`types.FunctionType` with the same code and modified globals).

All versions share the contract, parameters, and random numbers.

## Measured starting point

A simplified prototype of the contract (22 cars, 70 laps, uncalibrated) in Numba, with 2 CPU cores:

- about 36 µs per full race;
- `f1_sim` took about 0.08 s per race, on 1 core;
- a decision with 4 actions and 1,000 scenarios from the first lap would fit in a few tenths of a second.

Consequence: **the CPU is probably enough for the normal rollout**. The GPU is justified by tree search, by generating data to train networks, and by parameter sweeps. This is decided by measuring, not in advance.

Measured in Block 6 on the reference laptop (`reports/timings.md`): 222 µs per full race with one thread and 23 µs with 28, for 22 cars and 70 laps. Drawing the parameters takes about 135 µs per race, more than simulating it with all the threads. The compiled code is not kept on disk, because Numba does not notice changes in `car.py` or `track.py`: each process compiles once, in about 9 s.

## Rules

- Allocate memory before the loops.
- Compile before the race with a trial call. Numba's first call does not count as decision time.
- Move data between CPU and GPU only at the start and end of each batch.
- `float64` in the reference. `float32` on GPU only if it passes N4; with race times of thousands of seconds, its resolution is half a millisecond. On consumer GPUs `float64` is much slower, so this may decide whether the GPU pays off. Alternative: store `H` as the difference to the leader.
- Do not launch processes on top of parallel Numba.

## GPU installation

The RTX 5070 uses the Blackwell architecture and needs CUDA 12.8 or later. The GPU support built into Numba is being retired; use the `numba-cuda` package, which is in maintenance: it receives fixes, not new features. Its successor is `numba-cuda-mlir`; switching to it would require `02_Change.md`. Pin versions in the dependency file and check the installation in Block 1. NumPy is pinned to 2.4.6 because `numba-cuda` 0.30.4 uses `np.row_stack`, which NumPy 2.5 no longer has.

## Tests

- **N1.** Numba and NumPy give the same final order in every test scenario, and `H` matches up to rounding.
- **N2.** The result does not change with the number of threads.
- **N3.** Table of times for several $N$, without compilation, on the reference machine.
- **N4.** The GPU gives the same distribution of positions as the CPU. With `float64`, also the same final order except for ties due to rounding, which are counted.
