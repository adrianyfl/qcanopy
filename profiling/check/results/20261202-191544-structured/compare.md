## Outcomes

All 1134 pairs (378 datasets x 3: one equivalent, two non-equivalent).

| outcome | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 541 | 552 | 556 |
| correct, 2 random states | 0 | 0 | 108 | 103 | 106 |
| correct but only "probably" | 13 | 30 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 4 | 3 |
| out of memory | 22 | 23 | 138 | 141 | 138 |
| unsupported (> 32 qubits) | 0 | 0 | 330 | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 9 | 4 | 1 |
| **decided correctly** | **892** | **874** | **649** | **655** | **662** |
| total time | 5.3 h | 7.1 h | 1.4 h | 0.9 h | 0.7 h |

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 625 | 366 (59%) | 1.34x | 0.86x | 33 ms | 31 ms |
| qcanopy CPU 1 thread | QCEC no-ZX | 620 | 368 (59%) | 1.31x | 0.83x | 32 ms | 31 ms |
| qcanopy CPU OpenMP | QCEC default | 630 | 486 (77%) | 1.71x | 1.36x | 21 ms | 31 ms |
| qcanopy CPU OpenMP | QCEC no-ZX | 626 | 486 (78%) | 1.74x | 1.30x | 21 ms | 31 ms |
| qcanopy CPU+GPU | QCEC default | 637 | 488 (77%) | 1.72x | 1.37x | 21 ms | 31 ms |
| qcanopy CPU+GPU | QCEC no-ZX | 633 | 492 (78%) | 1.75x | 1.33x | 21 ms | 31 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 649 | 541 (83%) | 1.61x | 1.74x | 76 | 3.78x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 649 | 555 (86%) | 1.64x | 1.91x | 76 | 7.82x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 655 | 408 (62%) | 1.01x | 1.11x | 56 | 3.16x |

## Median time by size

Median seconds per pair over the pairs each configuration decided correctly (count in brackets).

| qubits | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| 1–8 (336 pairs) | 30 ms (336) | 30 ms (336) | 16 ms (336) | 15 ms (336) | 15 ms (336) |
| 9–12 (78 pairs) | 35 ms (73) | 33 ms (69) | 27 ms (78) | 44 ms (78) | 46 ms (78) |
| 13–16 (168 pairs) | 33 ms (154) | 32 ms (148) | 144 ms (168) | 43 ms (168) | 42 ms (168) |
| 17–20 (42 pairs) | 36 ms (39) | 37 ms (42) | 1.0 s (42) | 224 ms (42) | 227 ms (42) |
| 21–24 (24 pairs) | 37 ms (22) | 39 ms (24) | 51.4 s (23) | 20.5 s (24) | 4.2 s (24) |
| 25–28 (18 pairs) | 62 ms (17) | 67 ms (18) | 204 s (2) | 136 s (7) | 51.0 s (14) |
| 29–32 (138 pairs) | 34 ms (92) | 34 ms (92) | – (0) | – (0) | – (0) |
| 33+ (330 pairs) | 68 ms (159) | 60 ms (145) | – (0) | – (0) | – (0) |

## Largest equivalent pair decided, per series

Qubits (and time) of the largest compiled, equivalent pair each configuration decided correctly. `*`: qcanopy's verdict came from 2 random states, not a proof.

| suite | family | variant | sizes built | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---|---|---|---|---|---|---|---|
| feynman | adder_n | mapped | 24–24 | 24 (47 ms) | 24 (42 ms) | 24* (219 s) | 24* (79.0 s) | 24* (13.0 s) |
| feynman | adder_n | opt | 24–24 | 24 (60 ms) | 24 (53 ms) | 24* (154 s) | 24* (58.7 s) | 24* (9.9 s) |
| feynman | barenco_tof_n | mapped | 5–19 | 19 (43 ms) | 19 (37 ms) | 19* (3.8 s) | 19* (477 ms) | 19* (400 ms) |
| feynman | barenco_tof_n | opt | 5–19 | 19 (37 ms) | 19 (40 ms) | 19* (1.5 s) | 19* (335 ms) | 19* (336 ms) |
| feynman | csla_mux_n | mapped | 15–15 | 15 (31 ms) | 15 (28 ms) | 15* (91 ms) | 15* (34 ms) | 15* (34 ms) |
| feynman | csla_mux_n | opt | 15–15 | 15 (29 ms) | 15 (29 ms) | 15* (58 ms) | 15* (26 ms) | 15* (25 ms) |
| feynman | csum_mux_n | mapped | 30–30 | 30 (41 ms) | 30 (33 ms) | – | – | – |
| feynman | csum_mux_n | opt | 30–30 | 30 (33 ms) | 30 (31 ms) | – | – | – |
| feynman | gf2^n_mult | mapped | 12–96 | 96 (4.6 s) | 30 (2.7 s) | 21* (31.1 s) | 24* (125 s) | 27* (197 s) |
| feynman | gf2^n_mult | opt | 12–384 | 192 (64.1 s) | 30 (2.3 s) | 24* (157 s) | 24* (61.5 s) | 27* (94.6 s) |
| feynman | grover_n | mapped | 9–9 | 9 (43 ms) | 9 (47 ms) | 9* (33 ms) | 9* (21 ms) | 9* (21 ms) |
| feynman | grover_n | opt | 9–9 | 9 (48 ms) | 9 (50 ms) | 9* (28 ms) | 9* (17 ms) | 9* (17 ms) |
| feynman | hamn-high | mapped | 20–20 | 20 (698 ms) | 20 (608 ms) | 20* (98.2 s) | 20* (20.3 s) | 20* (3.4 s) |
| feynman | hamn-high | opt | 20–20 | 20 (604 ms) | 20 (587 ms) | 20* (49.9 s) | 20* (10.8 s) | 20* (1.9 s) |
| feynman | hamn-low | mapped | 17–17 | 17 (37 ms) | 17 (36 ms) | 17* (1.1 s) | 17* (230 ms) | 17* (233 ms) |
| feynman | hamn-low | opt | 17–17 | 17 (37 ms) | 17 (33 ms) | 17* (419 ms) | 17* (103 ms) | 17* (100 ms) |
| feynman | hamn-med | mapped | 17–17 | 17 (68 ms) | 17 (58 ms) | 17* (1.9 s) | 17* (408 ms) | 17* (411 ms) |
| feynman | hamn-med | opt | 17–17 | 17 (66 ms) | 17 (56 ms) | 17* (1.0 s) | 17* (252 ms) | 17* (236 ms) |
| feynman | hwbn | mapped | 7–12 | 12 (10.4 s) | 12 (9.0 s) | 12* (788 ms) | 12* (279 ms) | 12* (250 ms) |
| feynman | hwbn | opt | 7–16 | 12 (12.5 s) | 12 (10.7 s) | 16* (30.8 s) | 16* (6.4 s) | 16* (3.0 s) |
| feynman | mod5_n | mapped | 5–5 | 5 (29 ms) | 5 (30 ms) | 5 (14 ms) | 5 (14 ms) | 5 (14 ms) |
| feynman | mod5_n | opt | 5–5 | 5 (30 ms) | 5 (29 ms) | 5 (14 ms) | 5 (15 ms) | 5 (14 ms) |
| feynman | mod_adder_n | mapped | 28–28 | 28 (4.5 s) | 28 (8.3 s) | – | – | – |
| feynman | mod_adder_n | opt | 28–28 | 28 (4.5 s) | 28 (9.3 s) | – | – | – |
| feynman | mod_mult_n | mapped | 9–9 | 9 (21 ms) | 9 (24 ms) | 9* (25 ms) | 9 (54 ms) | 9 (56 ms) |
| feynman | mod_mult_n | opt | 9–9 | 9 (33 ms) | 9 (22 ms) | 9* (21 ms) | 9 (37 ms) | 9 (39 ms) |
| feynman | mod_red_n | mapped | 11–11 | 11 (30 ms) | 11 (31 ms) | 11* (44 ms) | 11* (18 ms) | 11* (19 ms) |
| feynman | mod_red_n | opt | 11–11 | 11 (30 ms) | 11 (29 ms) | 11* (25 ms) | 11* (18 ms) | 11* (16 ms) |
| feynman | qcla_adder_n | mapped | 36–36 | 36 (41 ms) | 36 (46 ms) | – | – | – |
| feynman | qcla_adder_n | opt | 36–36 | 36 (42 ms) | 36 (39 ms) | – | – | – |
| feynman | qcla_com_n | mapped | 24–24 | 24 (36 ms) | 24 (30 ms) | 24* (116 s) | 24* (42.2 s) | 24* (8.0 s) |
| feynman | qcla_com_n | opt | 24–24 | 24 (35 ms) | 24 (40 ms) | 24* (73.0 s) | 24* (28.4 s) | 24* (5.9 s) |
| feynman | qcla_mod_n | mapped | 26–26 | 26 (64 ms) | 26 (64 ms) | – | – | 26* (63.2 s) |
| feynman | qcla_mod_n | opt | 26–26 | 26 (62 ms) | 26 (69 ms) | – | 26* (236 s) | 26* (38.9 s) |
| feynman | qft_n | mapped | 5–5 | 5 (31 ms) | 5 (35 ms) | 5 (14 ms) | 5 (15 ms) | 5 (12 ms) |
| feynman | qft_n | opt | 5–5 | 5 (24 ms) | 5 (20 ms) | 5 (13 ms) | 5 (14 ms) | 5 (14 ms) |
| feynman | rc_adder_n | mapped | 14–14 | 14 (30 ms) | 14 (34 ms) | 14* (67 ms) | 14* (23 ms) | 14* (22 ms) |
| feynman | rc_adder_n | opt | 14–14 | 14 (29 ms) | 14 (30 ms) | 14* (42 ms) | 14* (20 ms) | 14* (22 ms) |
| feynman | tof_n | mapped | 5–19 | 19 (28 ms) | 19 (34 ms) | 19* (1.4 s) | 19* (318 ms) | 19* (321 ms) |
| feynman | tof_n | opt | 5–19 | 19 (32 ms) | 19 (30 ms) | 19* (867 ms) | 19* (211 ms) | 19* (210 ms) |
| feynman | vbe_adder_n | mapped | 10–10 | 10 (21 ms) | 10 (30 ms) | 10* (27 ms) | 10* (15 ms) | 10* (15 ms) |
| feynman | vbe_adder_n | opt | 10–10 | 10 (30 ms) | 10 (30 ms) | 10* (21 ms) | 10* (15 ms) | 10* (15 ms) |
| mqtbench | ae | mapped | 4–32 | 16 (168 ms) | 16 (161 ms) | 16* (431 ms) | 16* (97 ms) | 16* (100 ms) |
| mqtbench | ae | opt | 4–32 | 16 (532 ms) | 16 (508 ms) | 16* (288 ms) | 16* (71 ms) | 16* (73 ms) |
| mqtbench | bmw_quark_copula | mapped | 4–128 | 16 (59 ms) | 16 (71 ms) | 16* (463 ms) | 16* (108 ms) | 16* (108 ms) |
| mqtbench | bmw_quark_copula | opt | 4–256 | 32 (318 ms) | 32 (279 ms) | 16* (259 ms) | 16* (65 ms) | 16* (65 ms) |
| mqtbench | bv | mapped | 4–128 | 128 (44 ms) | 128 (40 ms) | 16* (57 ms) | 16* (25 ms) | 16* (25 ms) |
| mqtbench | bv | opt | 4–256 | 256 (53 ms) | 256 (68 ms) | 16* (32 ms) | 16* (20 ms) | 16* (20 ms) |
| mqtbench | cdkm_ripple_carry_adder | mapped | 4–128 | 128 (240 ms) | 128 (203 ms) | 16* (180 ms) | 16* (51 ms) | 16* (49 ms) |
| mqtbench | cdkm_ripple_carry_adder | opt | 4–256 | 256 (1.7 s) | 256 (6.5 s) | 16* (126 ms) | 16* (39 ms) | 16* (40 ms) |
| mqtbench | dj | mapped | 4–128 | 128 (49 ms) | 128 (36 ms) | 16* (71 ms) | 16* (29 ms) | 16* (28 ms) |
| mqtbench | dj | opt | 4–256 | 256 (53 ms) | 256 (339 ms) | 16* (40 ms) | 16* (22 ms) | 16* (22 ms) |
| mqtbench | draper_qft_adder | mapped | 4–128 | 32 (114 ms) | 32 (14.0 s) | 16* (380 ms) | 16* (91 ms) | 16* (90 ms) |
| mqtbench | draper_qft_adder | opt | 4–256 | 32 (113 ms) | 16 (109 ms) | 16* (213 ms) | 16* (57 ms) | 16* (57 ms) |
| mqtbench | ghz | mapped | 4–128 | 128 (35 ms) | 128 (22 ms) | 16* (38 ms) | 16* (21 ms) | 16* (21 ms) |
| mqtbench | ghz | opt | 4–256 | 256 (41 ms) | 256 (32 ms) | 16* (29 ms) | 16* (23 ms) | 16* (20 ms) |
| mqtbench | graphstate | mapped | 4–128 | 128 (86 ms) | 64 (2.9 s) | 16* (90 ms) | 16* (31 ms) | 16* (30 ms) |
| mqtbench | graphstate | opt | 4–256 | 64 (39 ms) | 32 (84 ms) | 16* (39 ms) | 16* (21 ms) | 16* (22 ms) |
| mqtbench | grover | mapped | 4–14 | 10 (33.3 s) | 10 (263 s) | 14* (23.6 s) | 14* (5.6 s) | 14* (5.7 s) |
| mqtbench | grover | opt | 4–14 | 10 (199 s) | 8 (1.0 s) | 14* (13.9 s) | 14* (4.0 s) | 14* (3.9 s) |
| mqtbench | hrs_cumulative_multiplier | mapped | 5–65 | 9 (65 ms) | 17 (1.7 s) | 17* (5.0 s) | 17* (1.1 s) | 17* (561 ms) |
| mqtbench | hrs_cumulative_multiplier | opt | 5–129 | 5 (33 ms) | 17 (2.2 s) | 17* (3.9 s) | 17* (854 ms) | 17* (496 ms) |
| mqtbench | modular_adder | mapped | 4–128 | 128 (184 ms) | 128 (160 ms) | 16* (269 ms) | 16* (67 ms) | 16* (68 ms) |
| mqtbench | modular_adder | opt | 4–256 | 256 (391 ms) | 256 (381 ms) | 16* (120 ms) | 16* (36 ms) | 16* (36 ms) |
| mqtbench | multiplier | mapped | 4–64 | 16 (705 ms) | 16 (538 ms) | 16* (2.2 s) | 16* (456 ms) | 16* (458 ms) |
| mqtbench | multiplier | opt | 4–128 | 16 (774 ms) | 16 (677 ms) | 16* (1.7 s) | 16* (362 ms) | 16* (357 ms) |
| mqtbench | qaoa | mapped | 4–128 | 32 (183 ms) | 32 (1.5 s) | 16* (434 ms) | 16* (101 ms) | 16* (101 ms) |
| mqtbench | qaoa | opt | 4–256 | 64 (103 ms) | 64 (86 ms) | 16* (221 ms) | 16* (57 ms) | 16* (57 ms) |
| mqtbench | qft | mapped | 4–128 | 16 (76 ms) | 16 (129 ms) | 16* (391 ms) | 16* (93 ms) | 16* (93 ms) |
| mqtbench | qft | opt | 4–256 | 16 (39 ms) | 16 (248 ms) | 16* (279 ms) | 16* (71 ms) | 16* (71 ms) |
| mqtbench | qftentangled | mapped | 4–128 | 16 (76 ms) | 16 (355 ms) | 16* (419 ms) | 16* (97 ms) | 16* (95 ms) |
| mqtbench | qftentangled | opt | 4–256 | 16 (41 ms) | 16 (686 ms) | 16* (287 ms) | 16* (73 ms) | 16* (70 ms) |
| mqtbench | qnn | mapped | 4–128 | 128 (68 ms) | 128 (35 ms) | 16* (44 ms) | 16* (22 ms) | 16* (22 ms) |
| mqtbench | qnn | opt | 4–256 | 256 (59 ms) | 256 (50 ms) | 16* (36 ms) | 16* (22 ms) | 16* (22 ms) |
| mqtbench | qpeexact | mapped | 4–128 | 16 (48 ms) | 16 (217 ms) | 16* (406 ms) | 16* (99 ms) | 16* (98 ms) |
| mqtbench | qpeexact | opt | 4–256 | 16 (44 ms) | 16 (730 ms) | 16* (282 ms) | 16* (70 ms) | 16* (72 ms) |
| mqtbench | qpeinexact | mapped | 4–128 | 16 (46 ms) | 16 (222 ms) | 16* (412 ms) | 16* (95 ms) | 16* (97 ms) |
| mqtbench | qpeinexact | opt | 4–256 | 16 (60 ms) | 16 (736 ms) | 16* (290 ms) | 16* (71 ms) | 16* (72 ms) |
| mqtbench | qwalk | mapped | 4–16 | 16 (73.4 s) | 8 (3.8 s) | 16* (20.2 s) | 16* (4.3 s) | 16* (2.0 s) |
| mqtbench | qwalk | opt | 4–16 | 16 (71.5 s) | 8 (383 ms) | 16* (9.7 s) | 16* (2.1 s) | 16* (1.1 s) |
| mqtbench | vbe_ripple_carry_adder | mapped | 4–127 | 127 (438 ms) | 31 (73 ms) | 16* (237 ms) | 16* (62 ms) | 16* (61 ms) |
| mqtbench | vbe_ripple_carry_adder | opt | 4–127 | 127 (403 ms) | 31 (70 ms) | 16* (132 ms) | 16* (41 ms) | 16* (40 ms) |
| mqtbench | vqe_real_amp | mapped | 4–128 | 32 (35 ms) | 32 (33 ms) | 16* (73 ms) | 16* (28 ms) | 16* (27 ms) |
| mqtbench | vqe_real_amp | opt | 4–256 | 32 (38 ms) | 32 (35 ms) | 16* (64 ms) | 16* (28 ms) | 16* (28 ms) |
| mqtbench | vqe_su2 | mapped | 4–128 | 32 (31 ms) | 32 (32 ms) | 16* (75 ms) | 16* (29 ms) | 16* (28 ms) |
| mqtbench | vqe_su2 | opt | 4–256 | 32 (30 ms) | 32 (31 ms) | 16* (72 ms) | 16* (29 ms) | 16* (30 ms) |
| mqtbench | vqe_two_local | mapped | 4–128 | 32 (954 ms) | 32 (1.0 s) | 16* (538 ms) | 16* (124 ms) | 16* (121 ms) |
| mqtbench | vqe_two_local | opt | 4–256 | 32 (42 ms) | 32 (47 ms) | 16* (264 ms) | 16* (68 ms) | 16* (69 ms) |
| mqtbench | wstate | mapped | 4–128 | 128 (68 ms) | 128 (49 ms) | 16* (55 ms) | 16* (25 ms) | 16* (25 ms) |
| mqtbench | wstate | opt | 4–256 | 256 (171 ms) | 256 (133 ms) | 16* (48 ms) | 16* (25 ms) | 16* (24 ms) |
