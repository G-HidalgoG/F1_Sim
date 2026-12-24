# Race with rivals

## Order of computation within a lap

1. The track status is updated.
2. The actions are applied: compound, age, and two-compound flag.
3. Each car gets its lap time: the one in `specs/car.md`, plus traffic and, if it pits, the pit loss.
4. Compute when each car would reach the line: $A_i=H_i+\tau_i$.
5. On-track encounters are resolved and $A_i$ is corrected.
6. Retirements are drawn.
7. $H_i\leftarrow A_i$ and the age increases by 1.

`H` is not changed anywhere else. The pit stop enters in step 3, which is why it costs positions without writing any further rule.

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

The lap times and the closing of the gaps come from dry 2026 races without a red flag. The pit loss under the safety car is the green loss of the circuit times a ratio measured in those races. Safety cars, and how long each neutralization lasts, use 2023 to 2026. How often a VSC starts uses only 2026, which had about three times as many.

In this version, neutralizations are drawn separately from crashes. Linking them requires first checking that the frequencies per race are correct.

## Retirements

Probability per car and lap. It is calibrated with the number of times the code evaluates it and checked against the total per race. It uses only 2026, which had about twice as many as earlier seasons.

## Tests

- **R1.** Increasing the pit loss of a single car worsens its mean final position.
- **R2.** The first car loses no time to traffic, and neither does a car further than $D$.
- **R3.** Without noise, with equal cars and no pit stops, the order does not change.
- **R4.** Under VSC the gaps are kept. Under the safety car they shrink.
- **R5.** Undercut: with two equal cars running close together, pitting before the one ahead increases the probability of passing it if the tyres are worn, and much less if they are fresh. No rule codes this.
- **R6.** The four frequencies per race (overtakes, neutralizations, retirements, and pit stops) are compared with real races not used in the fit. Until there is another race of the circuit, overtakes are compared with the race of the fit and with laps left out of it. Stops are repeated in Block 8.
- **R7.** Two cars on track are never less than $s$ apart.

## Assumptions

No lap behind the safety car is faster than the green lap, the median clean lap of the circuit. Lapped cars are not in the way, and being lapped costs them no time, although it really costs about 1.3 s. There are no driving errors other than noise. Teammates do not cooperate.
