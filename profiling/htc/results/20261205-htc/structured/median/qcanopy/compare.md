## Outcomes

All 1134 pairs (378 datasets x 3: one equivalent, two non-equivalent).

| outcome | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 905 | 886 | 520 | 552 | 564 |
| correct, 2 random states | 0 | 0 | 124 | 102 | 106 |
| correct but only "probably" | 27 | 30 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 12 | 3 | 0 | 0 | 0 |
| no verdict (gave up early) | 16 | 0 | 0 | 0 | 0 |
| timeout (300 s) | 26 | 57 | 18 | 15 | 7 |
| out of memory | 0 | 0 | 126 | 126 | 126 |
| unsupported (> 32 qubits) | 0 | 0 | 330 | 330 | 330 |
| skipped (series cut off) | 148 | 158 | 16 | 9 | 1 |
| **decided correctly** | **905** | **886** | **644** | **654** | **670** |
| total time | 7.6 h | 9.5 h | 2.6 h | 1.8 h | 1.3 h |

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 620 | 103 (17%) | 0.47x | 0.33x | 24 ms | 9.0 ms |
| qcanopy CPU 1 thread | QCEC no-ZX | 614 | 101 (16%) | 0.48x | 0.31x | 24 ms | 8.5 ms |
| qcanopy CPU OpenMP | QCEC default | 629 | 107 (17%) | 0.45x | 0.48x | 24 ms | 9.0 ms |
| qcanopy CPU OpenMP | QCEC no-ZX | 624 | 103 (17%) | 0.44x | 0.45x | 23 ms | 8.6 ms |
| qcanopy CPU+GPU | QCEC default | 644 | 181 (28%) | 0.69x | 0.69x | 15 ms | 9.2 ms |
| qcanopy CPU+GPU | QCEC no-ZX | 640 | 170 (27%) | 0.68x | 0.66x | 15 ms | 8.9 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 644 | 466 (72%) | 1.37x | 1.68x | 98 | 6.54x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 644 | 561 (87%) | 2.17x | 2.84x | 98 | 16.53x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 654 | 643 (98%) | 1.62x | 1.73x | 59 | 4.59x |

## Median time by size

Median seconds per pair over the pairs each configuration decided correctly (count in brackets).

| qubits | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| 1–8 (336 pairs) | 6.7 ms (335) | 6.3 ms (336) | 11 ms (336) | 13 ms (336) | 8.7 ms (336) |
| 9–12 (78 pairs) | 15 ms (72) | 11 ms (66) | 18 ms (78) | 50 ms (78) | 28 ms (78) |
| 13–16 (168 pairs) | 14 ms (155) | 13 ms (150) | 270 ms (168) | 58 ms (168) | 32 ms (168) |
| 17–20 (42 pairs) | 26 ms (39) | 25 ms (42) | 2.7 s (42) | 311 ms (42) | 246 ms (42) |
| 21–24 (24 pairs) | 26 ms (23) | 25 ms (24) | 97.1 s (20) | 21.6 s (24) | 3.5 s (24) |
| 25–28 (18 pairs) | 71 ms (17) | 84 ms (18) | – (0) | 155 s (6) | 42.3 s (16) |
| 29–32 (138 pairs) | 17 ms (92) | 18 ms (92) | – (0) | – (0) | 189 s (6) |
| 33+ (330 pairs) | 63 ms (172) | 64 ms (158) | – (0) | – (0) | – (0) |

## Largest equivalent pair decided, per series

Qubits (and time) of the largest compiled, equivalent pair each configuration decided correctly. `*`: qcanopy's verdict came from 2 random states, not a proof.

| suite | family | variant | sizes built | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---|---|---|---|---|---|---|---|
| feynman | adder_n | mapped | 24–24 | 24 (43 ms) | 24 (43 ms) | – | 24* (53.0 s) | 24* (8.8 s) |
| feynman | adder_n | opt | 24–24 | 24 (56 ms) | 24 (53 ms) | – | 24* (96.0 s) | 24* (7.3 s) |
| feynman | barenco_tof_n | mapped | 5–19 | 19 (22 ms) | 19 (23 ms) | 19* (7.2 s) | 19* (488 ms) | 19* (298 ms) |
| feynman | barenco_tof_n | opt | 5–19 | 19 (28 ms) | 19 (25 ms) | 19* (5.2 s) | 19* (465 ms) | 19* (268 ms) |
| feynman | csla_mux_n | mapped | 15–15 | 15 (10 ms) | 15 (11 ms) | 15* (146 ms) | 15* (44 ms) | 15* (25 ms) |
| feynman | csla_mux_n | opt | 15–15 | 15 (10 ms) | 15 (9.4 ms) | 15* (88 ms) | 15* (35 ms) | 15* (20 ms) |
| feynman | csum_mux_n | mapped | 30–30 | 30 (17 ms) | 30 (17 ms) | – | – | – |
| feynman | csum_mux_n | opt | 30–30 | 30 (14 ms) | 30 (15 ms) | – | – | – |
| feynman | gf2^n_mult | mapped | 12–96 | 96 (11.2 s) | 30 (5.1 s) | 21* (72.3 s) | 24* (119 s) | 27* (111 s) |
| feynman | gf2^n_mult | opt | 12–384 | 192 (136 s) | 30 (4.2 s) | 21* (30.0 s) | 24* (63.0 s) | 27* (67.1 s) |
| feynman | grover_n | mapped | 9–9 | 9 (37 ms) | 9 (34 ms) | 9* (18 ms) | 9* (17 ms) | 9* (13 ms) |
| feynman | grover_n | opt | 9–9 | 9 (38 ms) | 9 (38 ms) | 9* (16 ms) | 9* (12 ms) | 9* (13 ms) |
| feynman | hamn-high | mapped | 20–20 | 20 (1.3 s) | 20 (1.3 s) | 20* (255 s) | 20* (17.3 s) | 20* (1.5 s) |
| feynman | hamn-high | opt | 20–20 | 20 (1.1 s) | 20 (1.4 s) | 20* (128 s) | 20* (8.8 s) | 20* (896 ms) |
| feynman | hamn-low | mapped | 17–17 | 17 (28 ms) | 17 (26 ms) | 17* (3.1 s) | 17* (298 ms) | 17* (154 ms) |
| feynman | hamn-low | opt | 17–17 | 17 (19 ms) | 17 (20 ms) | 17* (895 ms) | 17* (188 ms) | 17* (80 ms) |
| feynman | hamn-med | mapped | 17–17 | 17 (73 ms) | 17 (70 ms) | 17* (4.0 s) | 17* (921 ms) | 17* (246 ms) |
| feynman | hamn-med | opt | 17–17 | 17 (98 ms) | 17 (70 ms) | 17* (2.4 s) | 17* (324 ms) | 17* (180 ms) |
| feynman | hwbn | mapped | 7–12 | 12 (17.0 s) | 12 (17.9 s) | 12* (1.8 s) | 12* (475 ms) | 12* (452 ms) |
| feynman | hwbn | opt | 7–16 | 12 (20.7 s) | 12 (21.9 s) | 16* (63.8 s) | 16* (6.9 s) | 16* (1.7 s) |
| feynman | mod5_n | mapped | 5–5 | 5 (6.6 ms) | 5 (6.5 ms) | 5 (13 ms) | 5 (17 ms) | 5 (9.6 ms) |
| feynman | mod5_n | opt | 5–5 | 5 (4.9 ms) | 5 (4.5 ms) | 5 (8.5 ms) | 5 (12 ms) | 5 (9.4 ms) |
| feynman | mod_adder_n | mapped | 28–28 | 28 (9.9 s) | 28 (21.0 s) | – | – | – |
| feynman | mod_adder_n | opt | 28–28 | 28 (8.2 s) | 28 (17.5 s) | – | – | – |
| feynman | mod_mult_n | mapped | 9–9 | 9 (7.1 ms) | 9 (6.4 ms) | 9* (8.8 ms) | 9 (58 ms) | 9 (35 ms) |
| feynman | mod_mult_n | opt | 9–9 | 9 (5.7 ms) | 9 (5.9 ms) | 9* (8.6 ms) | 9 (55 ms) | 9 (26 ms) |
| feynman | mod_red_n | mapped | 11–11 | 11 (11 ms) | 11 (12 ms) | 11* (19 ms) | 11* (16 ms) | 11* (15 ms) |
| feynman | mod_red_n | opt | 11–11 | 11 (11 ms) | 11 (11 ms) | 11* (19 ms) | 11* (19 ms) | 11* (13 ms) |
| feynman | qcla_adder_n | mapped | 36–36 | 36 (22 ms) | 36 (28 ms) | – | – | – |
| feynman | qcla_adder_n | opt | 36–36 | 36 (19 ms) | 36 (23 ms) | – | – | – |
| feynman | qcla_com_n | mapped | 24–24 | 24 (21 ms) | 24 (22 ms) | 24* (251 s) | 24* (27.1 s) | 24* (6.0 s) |
| feynman | qcla_com_n | opt | 24–24 | 24 (20 ms) | 24 (22 ms) | 24* (146 s) | 24* (36.1 s) | 24* (5.0 s) |
| feynman | qcla_mod_n | mapped | 26–26 | 26 (75 ms) | 26 (85 ms) | – | – | 26* (40.3 s) |
| feynman | qcla_mod_n | opt | 26–26 | 26 (71 ms) | 26 (94 ms) | – | – | 26* (28.5 s) |
| feynman | qft_n | mapped | 5–5 | 5 (7.5 ms) | 5 (8.2 ms) | 5 (12 ms) | 5 (15 ms) | 5 (9.5 ms) |
| feynman | qft_n | opt | 5–5 | 5 (8.5 ms) | 5 (9.0 ms) | 5 (10 ms) | 5 (18 ms) | 5 (9.4 ms) |
| feynman | rc_adder_n | mapped | 14–14 | 14 (13 ms) | 14 (9.4 ms) | 14* (71 ms) | 14* (27 ms) | 14* (18 ms) |
| feynman | rc_adder_n | opt | 14–14 | 14 (9.3 ms) | 14 (9.3 ms) | 14* (53 ms) | 14* (24 ms) | 14* (18 ms) |
| feynman | tof_n | mapped | 5–19 | 19 (13 ms) | 19 (13 ms) | 19* (4.6 s) | 19* (433 ms) | 19* (264 ms) |
| feynman | tof_n | opt | 5–19 | 19 (13 ms) | 19 (13 ms) | 19* (2.9 s) | 19* (318 ms) | 19* (161 ms) |
| feynman | vbe_adder_n | mapped | 10–10 | 10 (8.0 ms) | 10 (8.5 ms) | 10* (14 ms) | 10* (13 ms) | 10* (10 ms) |
| feynman | vbe_adder_n | opt | 10–10 | 10 (6.9 ms) | 10 (8.3 ms) | 10* (11 ms) | 10* (12 ms) | 10* (10 ms) |
| mqtbench | ae | mapped | 4–32 | 16 (144 ms) | 16 (151 ms) | 16* (823 ms) | 16* (223 ms) | 16* (80 ms) |
| mqtbench | ae | opt | 4–32 | 16 (576 ms) | 16 (593 ms) | 16* (551 ms) | 16* (119 ms) | 16* (58 ms) |
| mqtbench | bmw_quark_copula | mapped | 4–128 | 16 (60 ms) | 16 (51 ms) | 16* (909 ms) | 16* (144 ms) | 16* (84 ms) |
| mqtbench | bmw_quark_copula | opt | 4–256 | 32 (1.4 s) | 32 (1.5 s) | 16* (552 ms) | 16* (88 ms) | 16* (49 ms) |
| mqtbench | bv | mapped | 4–128 | 128 (18 ms) | 128 (23 ms) | 16* (79 ms) | 16* (28 ms) | 16* (19 ms) |
| mqtbench | bv | opt | 4–256 | 256 (33 ms) | 256 (68 ms) | 16* (34 ms) | 16* (24 ms) | 16* (15 ms) |
| mqtbench | cdkm_ripple_carry_adder | mapped | 4–128 | 128 (368 ms) | 128 (420 ms) | 16* (329 ms) | 16* (66 ms) | 16* (37 ms) |
| mqtbench | cdkm_ripple_carry_adder | opt | 4–256 | 256 (3.2 s) | 256 (15.4 s) | 16* (265 ms) | 16* (68 ms) | 16* (30 ms) |
| mqtbench | dj | mapped | 4–128 | 128 (21 ms) | 128 (20 ms) | 16* (118 ms) | 16* (35 ms) | 16* (23 ms) |
| mqtbench | dj | opt | 4–256 | 256 (43 ms) | 256 (404 ms) | 16* (62 ms) | 16* (28 ms) | 16* (19 ms) |
| mqtbench | draper_qft_adder | mapped | 4–128 | 32 (158 ms) | 32 (30.7 s) | 16* (746 ms) | 16* (123 ms) | 16* (71 ms) |
| mqtbench | draper_qft_adder | opt | 4–256 | 32 (130 ms) | 16 (180 ms) | 16* (392 ms) | 16* (103 ms) | 16* (47 ms) |
| mqtbench | ghz | mapped | 4–128 | 128 (7.8 ms) | 128 (6.9 ms) | 16* (40 ms) | 16* (27 ms) | 16* (15 ms) |
| mqtbench | ghz | opt | 4–256 | 256 (15 ms) | 256 (13 ms) | 16* (42 ms) | 16* (27 ms) | 16* (16 ms) |
| mqtbench | graphstate | mapped | 4–128 | 128 (94 ms) | 64 (11.4 s) | 16* (144 ms) | 16* (36 ms) | 16* (23 ms) |
| mqtbench | graphstate | opt | 4–256 | 64 (6.8 ms) | 32 (64 ms) | 16* (47 ms) | 16* (23 ms) | 16* (16 ms) |
| mqtbench | grover | mapped | 4–14 | 10 (53.5 s) | 8 (720 ms) | 14* (61.4 s) | 14* (12.3 s) | 14* (7.6 s) |
| mqtbench | grover | opt | 4–14 | 8 (1.9 s) | 8 (1.8 s) | 14* (26.3 s) | 14* (4.3 s) | 14* (4.2 s) |
| mqtbench | hrs_cumulative_multiplier | mapped | 5–65 | 9 (74 ms) | 17 (2.9 s) | 17* (11.4 s) | 17* (1.7 s) | 17* (330 ms) |
| mqtbench | hrs_cumulative_multiplier | opt | 5–129 | 9 (83 ms) | 17 (4.1 s) | 17* (8.4 s) | 17* (944 ms) | 17* (300 ms) |
| mqtbench | modular_adder | mapped | 4–128 | 128 (269 ms) | 128 (246 ms) | 16* (528 ms) | 16* (70 ms) | 16* (49 ms) |
| mqtbench | modular_adder | opt | 4–256 | 256 (725 ms) | 256 (748 ms) | 16* (195 ms) | 16* (44 ms) | 16* (27 ms) |
| mqtbench | multiplier | mapped | 4–64 | 16 (1.3 s) | 16 (1.5 s) | 16* (5.0 s) | 16* (789 ms) | 16* (293 ms) |
| mqtbench | multiplier | opt | 4–128 | 16 (1.7 s) | 16 (1.4 s) | 16* (3.7 s) | 16* (379 ms) | 16* (268 ms) |
| mqtbench | qaoa | mapped | 4–128 | 32 (201 ms) | 32 (2.2 s) | 16* (874 ms) | 16* (129 ms) | 16* (75 ms) |
| mqtbench | qaoa | opt | 4–256 | 64 (139 ms) | 64 (128 ms) | 16* (456 ms) | 16* (85 ms) | 16* (42 ms) |
| mqtbench | qft | mapped | 4–128 | 16 (129 ms) | 16 (337 ms) | 16* (865 ms) | 16* (155 ms) | 16* (76 ms) |
| mqtbench | qft | opt | 4–256 | 16 (27 ms) | 16 (892 ms) | 16* (581 ms) | 16* (136 ms) | 16* (57 ms) |
| mqtbench | qftentangled | mapped | 4–128 | 16 (112 ms) | 16 (594 ms) | 16* (971 ms) | 16* (220 ms) | 16* (77 ms) |
| mqtbench | qftentangled | opt | 4–256 | 16 (24 ms) | 16 (1.6 s) | 16* (529 ms) | 16* (114 ms) | 16* (58 ms) |
| mqtbench | qnn | mapped | 4–128 | 128 (23 ms) | 128 (22 ms) | 16* (54 ms) | 16* (27 ms) | 16* (17 ms) |
| mqtbench | qnn | opt | 4–256 | 256 (42 ms) | 256 (39 ms) | 16* (51 ms) | 16* (27 ms) | 16* (16 ms) |
| mqtbench | qpeexact | mapped | 4–128 | 16 (33 ms) | 16 (213 ms) | 16* (810 ms) | 16* (142 ms) | 16* (78 ms) |
| mqtbench | qpeexact | opt | 4–256 | 16 (29 ms) | 16 (1.1 s) | 16* (531 ms) | 16* (98 ms) | 16* (59 ms) |
| mqtbench | qpeinexact | mapped | 4–128 | 16 (28 ms) | 16 (292 ms) | 16* (907 ms) | 16* (130 ms) | 16* (79 ms) |
| mqtbench | qpeinexact | opt | 4–256 | 16 (35 ms) | 16 (1.2 s) | 16* (550 ms) | 16* (97 ms) | 16* (57 ms) |
| mqtbench | qwalk | mapped | 4–16 | 16 (194 s) | 8 (8.6 s) | 16* (50.7 s) | 16* (6.9 s) | 16* (1.2 s) |
| mqtbench | qwalk | opt | 4–16 | 16 (166 s) | 8 (613 ms) | 16* (20.4 s) | 16* (2.3 s) | 16* (679 ms) |
| mqtbench | vbe_ripple_carry_adder | mapped | 4–127 | 127 (940 ms) | 31 (104 ms) | 16* (467 ms) | 16* (101 ms) | 16* (47 ms) |
| mqtbench | vbe_ripple_carry_adder | opt | 4–127 | 127 (733 ms) | 31 (92 ms) | 16* (240 ms) | 16* (55 ms) | 16* (32 ms) |
| mqtbench | vqe_real_amp | mapped | 4–128 | 128 (39 ms) | 128 (33 ms) | 16* (128 ms) | 16* (39 ms) | 16* (22 ms) |
| mqtbench | vqe_real_amp | opt | 4–256 | 64 (19 ms) | 64 (19 ms) | 16* (137 ms) | 16* (34 ms) | 16* (23 ms) |
| mqtbench | vqe_su2 | mapped | 4–128 | 32 (15 ms) | 32 (13 ms) | 16* (114 ms) | 16* (42 ms) | 16* (20 ms) |
| mqtbench | vqe_su2 | opt | 4–256 | 32 (12 ms) | 32 (9.6 ms) | 16* (161 ms) | 16* (37 ms) | 16* (21 ms) |
| mqtbench | vqe_two_local | mapped | 4–128 | 32 (1.8 s) | 32 (2.2 s) | 16* (1.1 s) | 16* (156 ms) | 16* (87 ms) |
| mqtbench | vqe_two_local | opt | 4–256 | 256 (2.7 s) | 256 (2.6 s) | 16* (516 ms) | 16* (96 ms) | 16* (50 ms) |
| mqtbench | wstate | mapped | 4–128 | 128 (44 ms) | 128 (43 ms) | 16* (84 ms) | 16* (32 ms) | 16* (18 ms) |
| mqtbench | wstate | opt | 4–256 | 256 (186 ms) | 256 (164 ms) | 16* (89 ms) | 16* (35 ms) | 16* (18 ms) |
