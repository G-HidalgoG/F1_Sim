# Preliminary research

Supporting material for writing and reviewing `specs/`. Not normative.

## What was consulted

| Topic | Source | What is taken | Read |
|---|---|---|---|
| Lap-by-lap simulation | Heilmeier et al. (2020), *Application of Monte Carlo Methods...*, https://www.mdpi.com/2076-3417/10/12/4229/html | Sum of effects per lap, order from accumulated time, VSC at 140% and safety car at 160%, log-logistic for pit stops | First part. Not the overtaking section: review in Block 5 |
| Pit stops with dynamic programming | Carrasco Heine and Thraves (2023) | Single-car table, with and without randomness | Abstract only |
| Rollout | Bertsekas, *A Course in Reinforcement Learning*, https://web.mit.edu/dimitrib/www/RLCOURSECOMPLETE.pdf | Improvement of the base policy and differences with the same randomness | Sections 2.7.3 and 2.7.4 |
| Common scenarios | Glasserman and Yao (1992) | One number per use; when it can fail | Summary by sections |
| Two-stage selection | Clark and Yang (1986) | Number of scenarios and guarantee | Own derivation in the notes |
| Data | https://openf1.org/docs and https://api.jolpi.ca/ergast/f1 | Available fields and limits | Cited pages |
| GPU | https://docs.cupy.dev and https://nvidia.github.io/numba-cuda | CUDA versions | Installation pages |

The notes `apuntes_rollout_v2.pdf` (in Spanish) develop the theory behind `specs/policies.md` and engines M1 and M2. They can be kept outside the repository.

## Prototype results

A throwaway prototype of the contract, with made-up parameters. It shows that the design is viable; do not take values from it.

| Check | Result |
|---|---|
| Time per race, Numba with 2 cores | about 36 µs |
| Mean position of a car when only its pit loss increases: 0, 21, and 60 s | 3.1, 4.3, and 6.4 |
| Variance of the difference between two actions: common against independent scenarios | 3.3 against 22.1 |
| Probability of passing the car ahead when pitting at the same time, and when pitting two laps earlier on 25-lap-old tyres | 5% and 69% |
| The same with new tyres | 5% and 7% |

The undercut appears without having been coded, and almost disappears with fresh tyres.

## To be investigated

- Block 5: overtaking model with 2026 data and the real effect of Overtake Mode.
- Block 5: distance at which traffic is no longer noticeable with the 2026 cars.
- Block 9: networks that treat the cars as a set, against a simple network with the cars in order.
- Block 10: tree search over sequences of actions with randomness.
- Block 12: delay and terms of use of the live sources.
