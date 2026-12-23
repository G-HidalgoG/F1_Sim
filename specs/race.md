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

## On-track encounters

Cars are processed from front to back, by `H` at the start of the lap. Each one is compared with those that were ahead of it, starting with the nearest:

- If the car ahead has pitted or retired, it is not in the way.
- If the car arrives after it, a minimum separation $s$ is enforced and the process ends.
- If it arrives before, it tries to overtake, with probability

$$p=\frac{1}{1+\exp\!\big(-(\Delta-\mu)/\sigma\big)},\qquad \Delta=A_{\text{ahead}}-A_{\text{behind}}.$$

If it succeeds, it moves on to the next car. If not, it stays behind at distance $s$ and the process ends.

$\mu$ and $\sigma$ depend on the circuit and are fitted with 2026 data. A final pass ensures that no car on track is less than $s$ behind the one ahead.

Overtake Mode enters through the data: it is only available within 1 s, so test whether the initial gap improves the prediction of $p$ and, if it does, add it.

## Neutralizations

`z` changes from one lap to the next with probabilities that depend on `z` and `z_age`.

- **VSC**: every car does the same, slower lap time. Gaps are kept. No overtaking.
- **Safety car**: slower lap time, and gaps close progressively down to a short distance. No overtaking.
- When the track goes back to green, the gaps are whatever is left.

As a starting point, the literature uses a VSC lap of 140% of the fast lap, and 160% under the safety car. These are replaced with 2026 data.

In this version, neutralizations are drawn separately from crashes. Linking them requires first checking that the frequencies per race are correct.

## Retirements

Probability per car and lap. It is calibrated with the number of times the code evaluates it and checked against the total per race.

## Tests

- **R1.** Increasing the pit loss of a single car worsens its mean final position.
- **R2.** The first car loses no time to traffic, and neither does a car further than $D$.
- **R3.** Without noise, with equal cars and no pit stops, the order does not change.
- **R4.** Under VSC the gaps are kept. Under the safety car they shrink.
- **R5.** Undercut: with two equal cars running close together, pitting before the one ahead increases the probability of passing it if the tyres are worn, and much less if they are fresh. No rule codes this.
- **R6.** The four frequencies per race (overtakes, neutralizations, retirements, and pit stops) are compared with real races not used in the fit.
- **R7.** Two cars on track are never less than $s$ apart.

## Assumptions

Lapped cars are not in the way. There are no driving errors other than noise. Teammates do not cooperate.
