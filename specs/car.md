# Single car

## Lap time

On a green track, car $i$ on lap $t$ with compound $c$ and age $e$ takes

$$\tau = \text{base}_i - f\,t + v_c + g_c(e) + \text{noise}$$

- $\text{base}_i$: race pace of the car, in seconds.
- $f$: seconds gained per lap as fuel burns and the track improves.
- $v_c$: pace difference of compound $c$ when new, relative to the soft.
- $g_c(e)$: degradation, with $g_c(0)=0$.
- noise: normal with zero mean. It fades from lap to lap: $r_t=\rho\,r_{t-1}+\sqrt{1-\rho^2}\,\sigma_i\,\xi_t$, with $\xi_t$ standard normal, one draw per car and lap. $\rho$ is estimated for each race and $\sigma_i$ for each car. It starts at 0 by default and continues through pit stops.

This is **the only lap time function in the project**. The planner, the base policy table, and the simulator all call the same one.

## Degradation

Straight line: $g_c(e)=\alpha_c\,e$. A parabola did not predict stints left out of the fit better by more than the noise in any of the three races. Never extrapolate beyond the maximum age observed in the clean laps (`oldest_tyre` in `configs/`) without a warning.

**Known limit.** The wear $\alpha_c$ is the same for every car, and it does not depend on how hard the driver pushes. To be tested after Block 14: wear per car, shrunk towards the average of all of them, and judged by how well it predicts stints left out of the fit.

## Pit stop

The time lost is $L(z)+\text{delay}$.

- $L(z)$: typical loss, depending on the track status. It is smaller under a neutralization.
- delay: random variable with a long tail towards slow stops and zero mean. It is a log-logistic minus its mean; a log-normal fitted equally well.

## Tests

- **C1.** On stints left out of the fit, the mean absolute error is lower than that of a model without degradation by more than the noise: 2 errors of the difference, with the laps grouped by stint.
- **C2.** On stints left out of the fit, the share whose total time falls within the simulated 90% interval is within 2 binomial errors of 90%, in each race. The cars that were not lapped are reported too, without the stops in traffic. Known limit, accepted: it fails in Hungary (41 of 52), Spielberg (39 of 49), and Austin (33 of 42), so the 90% intervals cover about 80%; it passes in Catalunya. It is revisited in Block 6 with real races.
- **C3.** When new, the soft is faster than the medium and the medium faster than the hard, unless the circuit's data says otherwise. Known limit of the data, accepted as inconclusive: in Hungary and Spielberg the order cannot be measured, because every difference is within 1.6 errors of zero.
- **C4.** The simulated delays have the same quantiles as the real ones, within sampling error.
