# PLC samples: Siemens S7-1500, TIA Portal V19

Four small machine programs in one TIA Portal project. Two are written in **ladder logic (LAD)** and two in **Structured Control Language (SCL**, Siemens' version of IEC 61131-3 Structured Text). All four compile with 0 errors. **47 automatic tests** run against the compiled program in PLCSIM Advanced, and all 47 pass.

| Program | Language | Block | What it shows |
|---|---|---|---|
| Motor forward/reverse | LAD | `Motor_FwdRev` [FC1] | Seal-in circuits, contactor interlock, 3 s dead time before reversing, start counter |
| Traffic light with pedestrian button | LAD | `Traffic_Light` [FC2] | Step sequence with compare contacts, one timer per step, request latch that shortens green |
| Water tank level control | SCL | `Tank_Level` [FB1] | Analog scaling (0..27648 to %), pump hysteresis 20/80 %, latched high trip, low-level dry-run lock, 2 s sensor-fault filter, built-in tank model |
| Conveyor with height sorting | SCL | `Conveyor_Sort` [FB2] | FIFO tracking of tall/short boxes from the infeed to the diverter, 1 s diverter pulse, jam detection, counters |

`Main` [OB1] (SCL) calls all four.

## Ladder in TIA Portal (live monitoring in PLCSIM)

![Traffic light ladder, live](docs/tia_lad_traffic_live.png)

![Motor forward/reverse ladder](docs/tia_lad_motor.png)

## SCL in TIA Portal

![Tank level SCL](docs/tia_scl_tank.png)

## Test results

`tests/test_samples.ps1` drives the simulated PLC through the PLCSIM Advanced Runtime API. It presses buttons, moves sensors and writes analog values, then checks every output. Timers are measured on the PLC's own clock. Full log: [`results/test_results.txt`](results/test_results.txt).

```
1. Motor forward/reverse (ladder, FC1)         11 / 11
   e.g. KM2 on 3.03 s after the REV press (want 3 s); KM1 and KM2 never on together
2. Traffic light with pedestrian button (FC2)  10 / 10
   red 10.01 s, green 19.98 s, amber 3.00 s; button cuts green to 5.00 s; never two lamps at once
3. Tank level control (SCL, FB1)               16 / 16
   pump on at 20.1 %, off at 80.0 %; high trip at 95 %; sensor fault after 2.03 s
4. Conveyor with height sorting (SCL, FB2)     10 / 10
   pushes = tall, short, tall, short, short -> True, False, True, False, False; jam after 4.01 s
RESULT: 47 passed, 0 failed
```

The traffic light's lamp sequence is logged in [`results/traffic_trace.csv`](results/traffic_trace.csv).

## I/O list

| Tag | Address | | Tag | Address |
|---|---|---|---|---|
| Stop_PB / Fwd_PB / Rev_PB | %I0.0 / %I0.1 / %I0.2 | | KM1_Fwd / KM2_Rev | %Q0.0 / %Q0.1 |
| TL_Enable / TL_Ped_Button | %I1.0 / %I1.1 | | TL_Red / Amber / Green / Walk | %Q1.0 - %Q1.3 |
| Tank_Enable / Simulate / Demand / Manual / Ack | %I2.0 - %I2.4 | | Tank_Pump / Tank_Outlet | %Q2.0 / %Q2.1 |
| Tank_Raw (level transmitter) | %IW64 | | Tank_Level_Pct (Real) | %MD34 |
| Conv_Start / Stop / Reset | %I3.0 - %I3.2 | | Conv_Motor / Conv_Diverter | %Q3.0 / %Q3.1 |
| Conv_Infeed_Eye / Tall_Eye / Divert_Eye | %I3.3 - %I3.5 | | Counts, queue, status | %MW44 - %MW48 |

## Files

- `tia-project/PLC_Samples_V19.zap19`: the archived TIA Portal V19 project. Open it with *Project > Retrieve*.
- `scl/`: SCL source of the two function blocks, plus `Main.scl` (OB1 and the data blocks).
- `ladder/`: the two LAD blocks as SimaticML XML. `gen_lad.py` generates them from a short Python description of each network (`ladder_builder.py` turns contacts, coils, timers and compares into TIA's part-and-wire XML).
- `openness/`: TIA Portal Openness scripts that build the whole project (CPU, tag tables, blocks, compile) and download it to PLCSIM.
- `tests/`: `holder.ps1` starts the PLCSIM Advanced instance, and `test_samples.ps1` runs the 47 checks.

## Notes

- The CPU is set to full access without a configuration password so it can run in the simulator. Set protection levels before using anything like this on real hardware.
- The compile warning "inputs or outputs not in the configured hardware" is expected, because no I/O modules are fitted in this simulation-only project.
- Written with AI assistance and checked by me. Every behaviour above was verified by the tests, not just by reading the code.
