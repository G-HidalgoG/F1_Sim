---
name: optimize-for-gpu
description: Guide to writing, checking, and timing this project's GPU core with numba-cuda and CuPy. Use in Block 7, in the GPU check of Block 1, or when the user asks for GPU work. Do not use to speed up other parts on your own initiative.
license: MIT
---

# GPU in this project

Reduced and adapted version of `optimize-for-gpu`, by K-Dense. Origin and changes are in `ORIGIN.md`.

## What prevails

`Rules.md`, `SPEC.md`, and `specs/compute.md` prevail over this skill. In particular:

- It adds no dependencies. Of those mentioned in the references, only `numba-cuda`, `cupy`, and `torch` are approved. The others (RMM, cuDF, Warp, `numba-cuda-mlir`...) require going through `02_Change.md`.
- The installation commands in the references are examples. Install only what `pyproject.toml` pins, from PyPI, without extra indexes or `sudo`.
- Do not use the random generators of Numba or CuPy. Use `pitwall/rng.py`.

## Steps

1. **Baseline.** Time the Numba CPU version with the project's N values. Note machine, versions, and types.
2. **Fit.** Continue only if the work fits in memory and is launched in large batches.
3. **Core.** One scenario per thread. Data to the GPU once at the start and back once at the end.
4. **Correctness before speed.** Test N4 against the CPU.
5. **Timing.** Warm up first and synchronize before stopping the clock; launches are asynchronous. Count transfers too.
6. **Decision.** Keep the GPU only if it improves the total measured time. If not, say what limits it.

## References

Read only the one you need:

- `references/numba.md`: custom kernels, memory, and common errors.
- `references/cupy.md`: array operations, statistics, and `RawKernel`.
