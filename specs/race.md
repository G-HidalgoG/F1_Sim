# Race with rivals

## Order of computation within a lap

1. The actions are applied: compound, age, and two-compound flag.
2. Each car gets its lap time: the one in `specs/car.md`, plus traffic and, if it pits, the pit loss.
3. Compute when each car would reach the line: $A_i=H_i+\tau_i$.
4. On-track encounters are resolved and $A_i$ is corrected.
5. Retirements are drawn.
6. $H_i\leftarrow A_i$ and the age increases by 1.
7. The track status of the next lap is drawn.

`H` is not changed anywhere else. The pit stop enters in step 2, which is why it costs positions without writing any further rule.

## Traffic

A car at distance $d$ from the one ahead loses

$$\text{traffic}(d)=k\,\big(1-d/D\big)^2\quad\text{if } d<D,\qquad 0\ \text{ if } d\ge D.$$

$k$ depends on the circuit and $D$ is the distance at which the effect disappears. It is continuous. The first car loses nothing.

A car that stops has no traffic on that lap. The distance is measured to the nearest car ahead that does not stop on that lap. $D$ is 2.5 s, an assumption: the data do not tell it.

## On-track encounters

Cars are processed from front to back, by `H` at the start of the lap. Each one is compared with all those that were ahead of it, starting with the nearest:

- If the car ahead has pitted or retired, it is not in the way.
- If the car arrives after it, a minimum separation $s$ is enforced.
- If it arrives before, it tries to overtake, with probability $p$. If it does not succeed, it stays behind at distance $s$.

$$p=\frac{1}{1+\exp\!\big(-(\Delta-\mu)/\sigma\big)},\qquad \Delta=A_{\text{ahead}}-A_{\text{behind}}.$$

In all cases it goes on to the next car: the one ahead may have passed a slower car that is now in the way. If two cars arrive level because the same car holds them, the one that started behind goes first, because it passed the other.

$s$ is the median gap of the real held cars, so about half of them end closer.

$\mu$ and $\sigma$ depend on the circuit and are fitted with 2026 data. A final pass ensures that no car on track is less than $s$ behind the one ahead.

Overtake Mode enters through the data: it is only available within 1 s, so test whether the initial gap improves the prediction of $p$ and, if it does, add it.

## Neutralizations

`z` changes from one lap to the next with probabilities that depend on `z` and `z_age`.

- **VSC**: every car does the same, slower lap time. Gaps are kept. No overtaking.
- **Safety car**: slower lap time, and gaps close progressively down to a short distance. No overtaking.
- When the track goes back to green, the gaps are whatever is left.

The lap times and the closing of the gaps come from dry 2026 races without a red flag. The pit loss under the safety car is the green loss of the circuit times a ratio measured in those races, and so is that under a VSC in a circuit with fewer than 5 stops of its own (`specs/data.md`). New circuits are not added to the races that measure what a neutralization does, so that the files of the others do not change. Safety cars, and how long each neutralization lasts, use 2023 to 2026. How often a VSC starts uses only 2026, which had about three times as many.

### Rate per circuit

How often a safety car or a VSC starts depends on the circuit: the common rate times a multiplier that mixes the history of the circuit with the average, with a weight given by how much the circuits differ. It is used only if it predicts left-out seasons better than the common rate. The safety car and the VSC are decided separately.

For each circuit and kind of event, $n$ is the number of events that start from green in its races, and $E$ the number expected with the common rates: the sum, over its green laps, of the probability of that lap. The safety car keeps its two rates, first lap after a start or restart, and later. Real multipliers are taken as spread around 1 with standard deviation $s$ (gamma distribution), and $n$ as Poisson with mean $E$ times the multiplier. $s$ is fitted by maximum likelihood with all the circuits together, never chosen by hand.

$$m=w\,\frac{n}{E}+(1-w),\qquad w=\frac{E}{E+1/s^2}.$$

With $s=0$, $w=0$ and the common rate comes out. A circuit without history gets 1.

- **Safety car:** the common rates use 2023 to 2026.
- **VSC:** $E$ uses the rate of each season, so the history only tells how the circuits compare. The multiplier is applied to the 2026 rate.
- Multipliers are rescaled to average 1 over the laps that set the common rate (2026 for the VSC), so the level does not move.
- The error is $\sqrt{n+1/s^2}\,/\,(E+1/s^2)$, with the same rescaling. It is drawn once per scenario, never below 0, and multiplies both safety car rates. The error of $s$ is not included.

**Check.** Each of the four seasons is left out in turn, and $s$ and the multipliers are fitted with the other three. Taking the events of the left-out season as given, each version scores the logarithm of the probability it gave to the race where each one happened: in proportion to the expected events, times the multiplier in the new version. The number of events of the season is not scored, because both versions have the same level. The gain is the sum over the four seasons of the new version minus the common rate. A multiplier is adopted only if its gain is above 0; otherwise, or if $s=0$ with all the seasons, the common rate stays. The four partial gains are reported.

In 4,000 simulated histories per case with the real calendar, this adopts a multiplier 13% (safety car) and 14% (VSC) of the time when all the circuits are equal, 39% and 36% with $s=0.5$, and 83% and 74% with $s=1$. So keeping the common rate means that a difference was not shown, not that the circuits are equal.

**Result (2026-12-24):** with 2023 to 2026, `s` = 0 for both kinds, so the common rate stays and `configs/` has no multipliers. The check is repeated when the seasons are downloaded again.

The average used to rescale is weighted by the expected events, so the expected total does not change. A circuit without history gets exactly 1, with `s` as its error. When a season is left out, the VSC multipliers are rescaled with the last of the others.

**Known limit.** Races with a red flag or on wet tyres are left out, and they are not spread evenly between circuits. A circuit whose crashes end in red flags, or where it often rains, can look calmer than it is.

### Link with crashes

In this version, neutralizations are drawn separately from crashes. Linking them requires first checking that the frequencies per race are correct.

## Retirements

Probability per car and lap. It is calibrated with the number of times the code evaluates it and checked against the total per race. It uses only 2026, which had about twice as many as earlier seasons.

## Tests

- **R1.** Increasing the pit loss of a single car worsens its mean final position.
- **R2.** The first car loses no time to traffic, and neither does a car further than $D$.
- **R3.** Without noise, with equal cars and no pit stops, the order does not change.
- **R4.** Under VSC the gaps are kept. Under the safety car they shrink.
- **R5.** Undercut: with two equal cars running close together, pitting before the one ahead increases the probability of passing it if the tyres are worn, and much less if they are fresh. No rule codes this.
- **R6.** The four frequencies per race (overtakes, neutralizations, retirements, and pit stops) are compared with real races not used in the fit. Until there is another race of the circuit, overtakes are compared with the race of the fit and with laps left out of it. Stops are repeated in Block 8. Known limit, accepted: in Catalunya the simulated cars stop 2.69 times and the real ones 2.18, outside the margin of 0.5.
- **R7.** Two cars on track are never less than $s$ apart.
- **R8.** With histories generated with a known spread between circuits, the fit recovers it on average, within a margin taken from the number of histories. With no spread, the average weight stays close to 0. A circuit without history gets 1, and the common level does not move.
- **R9.** The left-out seasons are never used in their own fit, and `configs/` has multipliers only for what passed the check. Raising the safety car multiplier in a full race gives more safety cars.

## Assumptions

No lap behind the safety car is faster than the green lap, the median clean lap of the circuit. Lapped cars are not in the way, and being lapped costs them no time, although it really costs about 1.3 s. There are no driving errors other than noise. Teammates do not cooperate.
