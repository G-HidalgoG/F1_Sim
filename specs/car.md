# Single car

## Lap time

On a green track, car $i$ on lap $t$ with compound $c$ and age $e$ takes

$$\tau = \text{base}_i - f\,t + v_c + g_c(e) + \text{noise}$$

- $\text{base}_i$: race pace of the car, in seconds.
- $f$: seconds gained per lap as fuel burns and the track improves.
- $v_c$: pace difference of compound $c$ when new, relative to the soft.
- $g_c(e)$: degradation, with $g_c(0)=0$.
- noise: normal with zero mean and a standard deviation per car.

This is **the only lap time function in the project**. The planner, the base policy table, and the simulator all call the same one.

## Degradation

Two candidates are fitted, and the choice is made with data not used in the fit:

- line: $g_c(e)=\alpha_c\,e$
- parabola: $g_c(e)=\alpha_c\,e+\beta_c\,e^2$

A sharp final drop is added only if it improves prediction on long stints. Never extrapolate beyond the maximum observed age without a warning.

## Pit stop

The time lost is $L(z)+\text{delay}$.

- $L(z)$: typical loss, depending on the track status. It is smaller under a neutralization.
- delay: random variable with a long tail towards slow stops and zero mean. Log-normal and log-logistic are compared.

## Tests

- **C1.** On real stints not used for calibration, the mean prediction error is compared with that of a model without degradation, and improves on it.
- **C2.** The total time of a car without traffic falls within the simulated 90% interval.
- **C3.** When new, the soft is faster than the medium and the medium faster than the hard, unless the circuit's data says otherwise.
- **C4.** The simulated delays have the same quantiles as the real ones, within sampling error.

The user approves the margin of C1 and C2 after seeing the first fit.
