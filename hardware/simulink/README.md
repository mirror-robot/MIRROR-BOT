# Simulink models

| File | What it is |
|---|---|
| `mirror_power.slx` | Servo power circuit: 6 V supply, fuse, E-stop, bulk capacitor, wire, PCA9685 rail, six servo loads (Simscape Foundation library, no Simscape Electrical needed) |
| `mirror_signal.slx` | Angle to pulse width to PCA9685 12-bit ticks and back: how much rounding error the driver adds |
| `build_power_model.m`, `build_signal_model.m` | Create the two models from code |
| `run_power_scenarios.m` | Builds both, runs 5 power scenarios + the signal check, writes `results/` |

Run (MATLAB R2025b with Simulink and Simscape):

```
cd hardware/simulink
run_power_scenarios
```

Outputs: `results/power_circuit.png`, `results/signal_model.png`, `results/results.json`.
Then rebuild the slides with `Docs/Presentation/build_deck.js` (see the header of that file).

The servo currents (2.5 A start-up spike for 40 ms, 0.9 A moving, 0.15 A holding) are datasheet-typical
estimates, not measurements. Change them in `run_power_scenarios.m` and `build_power_model.m` once measured.
Scenarios do not plot in MATLAB batch mode here; the deck draws its charts from `results.json`.
