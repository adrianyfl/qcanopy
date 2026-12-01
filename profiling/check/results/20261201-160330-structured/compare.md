## Outcomes

All 1134 pairs (378 datasets x 3: one equivalent, two non-equivalent).

| outcome | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 540 | 552 | 556 |
| correct, 2 random states | 0 | 0 | 109 | 103 | 106 |
| correct but only "probably" | 13 | 30 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 4 | 3 |
| out of memory | 22 | 23 | 138 | 141 | 138 |
| unsupported (> 32 qubits) | 0 | 0 | 330 | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 9 | 4 | 1 |
| **decided correctly** | **892** | **874** | **649** | **655** | **662** |
| total time | 5.3 h | 7.1 h | 1.4 h | 0.9 h | 0.6 h |

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 625 | 361 (58%) | 1.30x | 0.84x | 35 ms | 31 ms |
| qcanopy CPU 1 thread | QCEC no-ZX | 620 | 362 (58%) | 1.29x | 0.81x | 34 ms | 31 ms |
| qcanopy CPU OpenMP | QCEC default | 630 | 481 (76%) | 1.69x | 1.31x | 22 ms | 31 ms |
| qcanopy CPU OpenMP | QCEC no-ZX | 626 | 482 (77%) | 1.70x | 1.26x | 22 ms | 31 ms |
| qcanopy CPU+GPU | QCEC default | 637 | 470 (74%) | 1.63x | 1.25x | 23 ms | 31 ms |
| qcanopy CPU+GPU | QCEC no-ZX | 633 | 472 (75%) | 1.69x | 1.22x | 23 ms | 31 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 649 | 532 (82%) | 1.60x | 1.72x | 79 | 3.77x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 649 | 511 (79%) | 1.53x | 1.79x | 79 | 7.29x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 655 | 339 (52%) | 1.00x | 1.05x | 56 | 3.14x |

## Median time by size

Median seconds per pair over the pairs each configuration decided correctly (count in brackets).

| qubits | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| 1–8 (336 pairs) | 30 ms (336) | 30 ms (336) | 17 ms (336) | 16 ms (336) | 16 ms (336) |
| 9–12 (78 pairs) | 35 ms (73) | 33 ms (69) | 28 ms (78) | 46 ms (78) | 69 ms (78) |
| 13–16 (168 pairs) | 33 ms (154) | 32 ms (148) | 155 ms (168) | 46 ms (168) | 45 ms (168) |
| 17–20 (42 pairs) | 36 ms (39) | 37 ms (42) | 1.1 s (42) | 238 ms (42) | 311 ms (42) |
| 21–24 (24 pairs) | 37 ms (22) | 39 ms (24) | 53.8 s (23) | 21.8 s (24) | 4.4 s (24) |
| 25–28 (18 pairs) | 62 ms (17) | 67 ms (18) | 200 s (2) | 135 s (7) | 49.9 s (14) |
| 29–32 (138 pairs) | 34 ms (92) | 34 ms (92) | – (0) | – (0) | – (0) |
| 33+ (330 pairs) | 68 ms (159) | 60 ms (145) | – (0) | – (0) | – (0) |

## Largest equivalent pair decided, per series

Qubits (and time) of the largest compiled, equivalent pair each configuration decided correctly. `*`: qcanopy's verdict came from 2 random states, not a proof.

| suite | family | variant | sizes built | QCEC default | QCEC no-ZX | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---|---|---|---|---|---|---|---|
| feynman | adder_n | mapped | 24–24 | 24 (47 ms) | 24 (42 ms) | 24* (230 s) | 24* (83.4 s) | 24* (13.4 s) |
| feynman | adder_n | opt | 24–24 | 24 (60 ms) | 24 (53 ms) | 24* (161 s) | 24* (61.4 s) | 24* (10.1 s) |
| feynman | barenco_tof_n | mapped | 5–19 | 19 (43 ms) | 19 (37 ms) | 19* (2.4 s) | 19* (505 ms) | 19* (438 ms) |
| feynman | barenco_tof_n | opt | 5–19 | 19 (37 ms) | 19 (40 ms) | 19* (1.6 s) | 19* (352 ms) | 19* (364 ms) |
| feynman | csla_mux_n | mapped | 15–15 | 15 (31 ms) | 15 (28 ms) | 15* (98 ms) | 15* (35 ms) | 15* (32 ms) |
| feynman | csla_mux_n | opt | 15–15 | 15 (29 ms) | 15 (29 ms) | 15* (62 ms) | 15* (26 ms) | 15* (26 ms) |
| feynman | csum_mux_n | mapped | 30–30 | 30 (41 ms) | 30 (33 ms) | – | – | – |
| feynman | csum_mux_n | opt | 30–30 | 30 (33 ms) | 30 (31 ms) | – | – | – |
| feynman | gf2^n_mult | mapped | 12–96 | 96 (4.6 s) | 30 (2.7 s) | 21* (35.2 s) | 24* (132 s) | 27* (196 s) |
| feynman | gf2^n_mult | opt | 12–384 | 192 (64.1 s) | 30 (2.3 s) | 24* (162 s) | 24* (65.4 s) | 27* (92.3 s) |
| feynman | grover_n | mapped | 9–9 | 9 (43 ms) | 9 (47 ms) | 9* (32 ms) | 9* (19 ms) | 9* (19 ms) |
| feynman | grover_n | opt | 9–9 | 9 (48 ms) | 9 (50 ms) | 9* (30 ms) | 9* (19 ms) | 9* (18 ms) |
| feynman | hamn-high | mapped | 20–20 | 20 (698 ms) | 20 (608 ms) | 20* (103 s) | 20* (21.3 s) | 20* (3.5 s) |
| feynman | hamn-high | opt | 20–20 | 20 (604 ms) | 20 (587 ms) | 20* (53.1 s) | 20* (12.6 s) | 20* (1.9 s) |
| feynman | hamn-low | mapped | 17–17 | 17 (37 ms) | 17 (36 ms) | 17* (1.1 s) | 17* (242 ms) | 17* (241 ms) |
| feynman | hamn-low | opt | 17–17 | 17 (37 ms) | 17 (33 ms) | 17* (440 ms) | 17* (107 ms) | 17* (106 ms) |
| feynman | hamn-med | mapped | 17–17 | 17 (68 ms) | 17 (58 ms) | 17* (2.0 s) | 17* (422 ms) | 17* (408 ms) |
| feynman | hamn-med | opt | 17–17 | 17 (66 ms) | 17 (56 ms) | 17* (1.1 s) | 17* (235 ms) | 17* (243 ms) |
| feynman | hwbn | mapped | 7–12 | 12 (10.4 s) | 12 (9.0 s) | 12* (827 ms) | 12* (245 ms) | 12* (308 ms) |
| feynman | hwbn | opt | 7–16 | 12 (12.5 s) | 12 (10.7 s) | 16* (32.0 s) | 16* (6.9 s) | 16* (3.0 s) |
| feynman | mod5_n | mapped | 5–5 | 5 (29 ms) | 5 (30 ms) | 5 (14 ms) | 5 (15 ms) | 5 (15 ms) |
| feynman | mod5_n | opt | 5–5 | 5 (30 ms) | 5 (29 ms) | 5 (14 ms) | 5 (15 ms) | 5 (15 ms) |
| feynman | mod_adder_n | mapped | 28–28 | 28 (4.5 s) | 28 (8.3 s) | – | – | – |
| feynman | mod_adder_n | opt | 28–28 | 28 (4.5 s) | 28 (9.3 s) | – | – | – |
| feynman | mod_mult_n | mapped | 9–9 | 9 (21 ms) | 9 (24 ms) | 9* (27 ms) | 9 (55 ms) | 9 (55 ms) |
| feynman | mod_mult_n | opt | 9–9 | 9 (33 ms) | 9 (22 ms) | 9* (22 ms) | 9 (39 ms) | 9 (39 ms) |
| feynman | mod_red_n | mapped | 11–11 | 11 (30 ms) | 11 (31 ms) | 11* (42 ms) | 11* (18 ms) | 11* (61 ms) |
| feynman | mod_red_n | opt | 11–11 | 11 (30 ms) | 11 (29 ms) | 11* (27 ms) | 11* (17 ms) | 11* (69 ms) |
| feynman | qcla_adder_n | mapped | 36–36 | 36 (41 ms) | 36 (46 ms) | – | – | – |
| feynman | qcla_adder_n | opt | 36–36 | 36 (42 ms) | 36 (39 ms) | – | – | – |
| feynman | qcla_com_n | mapped | 24–24 | 24 (36 ms) | 24 (30 ms) | 24* (121 s) | 24* (44.1 s) | 24* (8.3 s) |
| feynman | qcla_com_n | opt | 24–24 | 24 (35 ms) | 24 (40 ms) | 24* (74.8 s) | 24* (29.5 s) | 24* (6.2 s) |
| feynman | qcla_mod_n | mapped | 26–26 | 26 (64 ms) | 26 (64 ms) | – | – | 26* (62.4 s) |
| feynman | qcla_mod_n | opt | 26–26 | 26 (62 ms) | 26 (69 ms) | – | 26* (232 s) | 26* (37.4 s) |
| feynman | qft_n | mapped | 5–5 | 5 (31 ms) | 5 (35 ms) | 5 (15 ms) | 5 (15 ms) | 5 (15 ms) |
| feynman | qft_n | opt | 5–5 | 5 (24 ms) | 5 (20 ms) | 5 (15 ms) | 5 (15 ms) | 5 (15 ms) |
| feynman | rc_adder_n | mapped | 14–14 | 14 (30 ms) | 14 (34 ms) | 14* (71 ms) | 14* (23 ms) | 14* (22 ms) |
| feynman | rc_adder_n | opt | 14–14 | 14 (29 ms) | 14 (30 ms) | 14* (43 ms) | 14* (21 ms) | 14* (21 ms) |
| feynman | tof_n | mapped | 5–19 | 19 (28 ms) | 19 (34 ms) | 19* (1.5 s) | 19* (333 ms) | 19* (329 ms) |
| feynman | tof_n | opt | 5–19 | 19 (32 ms) | 19 (30 ms) | 19* (891 ms) | 19* (217 ms) | 19* (217 ms) |
| feynman | vbe_adder_n | mapped | 10–10 | 10 (21 ms) | 10 (30 ms) | 10* (26 ms) | 10* (16 ms) | 10* (16 ms) |
| feynman | vbe_adder_n | opt | 10–10 | 10 (30 ms) | 10 (30 ms) | 10* (22 ms) | 10* (16 ms) | 10* (16 ms) |
| mqtbench | ae | mapped | 4–32 | 16 (168 ms) | 16 (161 ms) | 16* (426 ms) | 16* (106 ms) | 16* (103 ms) |
| mqtbench | ae | opt | 4–32 | 16 (532 ms) | 16 (508 ms) | 16* (299 ms) | 16* (77 ms) | 16* (76 ms) |
| mqtbench | bmw_quark_copula | mapped | 4–128 | 16 (59 ms) | 16 (71 ms) | 16* (488 ms) | 16* (112 ms) | 16* (119 ms) |
| mqtbench | bmw_quark_copula | opt | 4–256 | 32 (318 ms) | 32 (279 ms) | 16* (262 ms) | 16* (68 ms) | 16* (68 ms) |
| mqtbench | bv | mapped | 4–128 | 128 (44 ms) | 128 (40 ms) | 16* (67 ms) | 16* (25 ms) | 16* (25 ms) |
| mqtbench | bv | opt | 4–256 | 256 (53 ms) | 256 (68 ms) | 16* (35 ms) | 16* (22 ms) | 16* (21 ms) |
| mqtbench | cdkm_ripple_carry_adder | mapped | 4–128 | 128 (240 ms) | 128 (203 ms) | 16* (189 ms) | 16* (64 ms) | 16* (53 ms) |
| mqtbench | cdkm_ripple_carry_adder | opt | 4–256 | 256 (1.7 s) | 256 (6.5 s) | 16* (132 ms) | 16* (57 ms) | 16* (43 ms) |
| mqtbench | dj | mapped | 4–128 | 128 (49 ms) | 128 (36 ms) | 16* (74 ms) | 16* (29 ms) | 16* (29 ms) |
| mqtbench | dj | opt | 4–256 | 256 (53 ms) | 256 (339 ms) | 16* (43 ms) | 16* (23 ms) | 16* (26 ms) |
| mqtbench | draper_qft_adder | mapped | 4–128 | 32 (114 ms) | 32 (14.0 s) | 16* (405 ms) | 16* (97 ms) | 16* (98 ms) |
| mqtbench | draper_qft_adder | opt | 4–256 | 32 (113 ms) | 16 (109 ms) | 16* (225 ms) | 16* (60 ms) | 16* (60 ms) |
| mqtbench | ghz | mapped | 4–128 | 128 (35 ms) | 128 (22 ms) | 16* (39 ms) | 16* (21 ms) | 16* (26 ms) |
| mqtbench | ghz | opt | 4–256 | 256 (41 ms) | 256 (32 ms) | 16* (31 ms) | 16* (27 ms) | 16* (23 ms) |
| mqtbench | graphstate | mapped | 4–128 | 128 (86 ms) | 64 (2.9 s) | 16* (94 ms) | 16* (34 ms) | 16* (33 ms) |
| mqtbench | graphstate | opt | 4–256 | 64 (39 ms) | 32 (84 ms) | 16* (40 ms) | 16* (23 ms) | 16* (27 ms) |
| mqtbench | grover | mapped | 4–14 | 10 (33.3 s) | 10 (263 s) | 14* (24.5 s) | 14* (6.1 s) | 14* (6.7 s) |
| mqtbench | grover | opt | 4–14 | 10 (199 s) | 8 (1.0 s) | 14* (13.5 s) | 14* (3.4 s) | 14* (3.4 s) |
| mqtbench | hrs_cumulative_multiplier | mapped | 5–65 | 9 (65 ms) | 17 (1.7 s) | 17* (5.2 s) | 17* (1.1 s) | 17* (612 ms) |
| mqtbench | hrs_cumulative_multiplier | opt | 5–129 | 5 (33 ms) | 17 (2.2 s) | 17* (4.0 s) | 17* (837 ms) | 17* (542 ms) |
| mqtbench | modular_adder | mapped | 4–128 | 128 (184 ms) | 128 (160 ms) | 16* (281 ms) | 16* (73 ms) | 16* (86 ms) |
| mqtbench | modular_adder | opt | 4–256 | 256 (391 ms) | 256 (381 ms) | 16* (123 ms) | 16* (38 ms) | 16* (39 ms) |
| mqtbench | multiplier | mapped | 4–64 | 16 (705 ms) | 16 (538 ms) | 16* (2.2 s) | 16* (500 ms) | 16* (471 ms) |
| mqtbench | multiplier | opt | 4–128 | 16 (774 ms) | 16 (677 ms) | 16* (1.7 s) | 16* (380 ms) | 16* (458 ms) |
| mqtbench | qaoa | mapped | 4–128 | 32 (183 ms) | 32 (1.5 s) | 16* (456 ms) | 16* (107 ms) | 16* (110 ms) |
| mqtbench | qaoa | opt | 4–256 | 64 (103 ms) | 64 (86 ms) | 16* (227 ms) | 16* (60 ms) | 16* (60 ms) |
| mqtbench | qft | mapped | 4–128 | 16 (76 ms) | 16 (129 ms) | 16* (412 ms) | 16* (100 ms) | 16* (99 ms) |
| mqtbench | qft | opt | 4–256 | 16 (39 ms) | 16 (248 ms) | 16* (291 ms) | 16* (72 ms) | 16* (73 ms) |
| mqtbench | qftentangled | mapped | 4–128 | 16 (76 ms) | 16 (355 ms) | 16* (416 ms) | 16* (100 ms) | 16* (103 ms) |
| mqtbench | qftentangled | opt | 4–256 | 16 (41 ms) | 16 (686 ms) | 16* (294 ms) | 16* (76 ms) | 16* (75 ms) |
| mqtbench | qnn | mapped | 4–128 | 128 (68 ms) | 128 (35 ms) | 16* (47 ms) | 16* (24 ms) | 16* (23 ms) |
| mqtbench | qnn | opt | 4–256 | 256 (59 ms) | 256 (50 ms) | 16* (38 ms) | 16* (24 ms) | 16* (24 ms) |
| mqtbench | qpeexact | mapped | 4–128 | 16 (48 ms) | 16 (217 ms) | 16* (428 ms) | 16* (110 ms) | 16* (104 ms) |
| mqtbench | qpeexact | opt | 4–256 | 16 (44 ms) | 16 (730 ms) | 16* (294 ms) | 16* (74 ms) | 16* (75 ms) |
| mqtbench | qpeinexact | mapped | 4–128 | 16 (46 ms) | 16 (222 ms) | 16* (425 ms) | 16* (102 ms) | 16* (102 ms) |
| mqtbench | qpeinexact | opt | 4–256 | 16 (60 ms) | 16 (736 ms) | 16* (293 ms) | 16* (77 ms) | 16* (74 ms) |
| mqtbench | qwalk | mapped | 4–16 | 16 (73.4 s) | 8 (3.8 s) | 16* (20.9 s) | 16* (4.5 s) | 16* (2.1 s) |
| mqtbench | qwalk | opt | 4–16 | 16 (71.5 s) | 8 (383 ms) | 16* (10.1 s) | 16* (2.2 s) | 16* (1.1 s) |
| mqtbench | vbe_ripple_carry_adder | mapped | 4–127 | 127 (438 ms) | 31 (73 ms) | 16* (257 ms) | 16* (66 ms) | 16* (74 ms) |
| mqtbench | vbe_ripple_carry_adder | opt | 4–127 | 127 (403 ms) | 31 (70 ms) | 16* (145 ms) | 16* (49 ms) | 16* (45 ms) |
| mqtbench | vqe_real_amp | mapped | 4–128 | 32 (35 ms) | 32 (33 ms) | 16* (76 ms) | 16* (29 ms) | 16* (30 ms) |
| mqtbench | vqe_real_amp | opt | 4–256 | 32 (38 ms) | 32 (35 ms) | 16* (68 ms) | 16* (29 ms) | 16* (28 ms) |
| mqtbench | vqe_su2 | mapped | 4–128 | 32 (31 ms) | 32 (32 ms) | 16* (77 ms) | 16* (30 ms) | 16* (29 ms) |
| mqtbench | vqe_su2 | opt | 4–256 | 32 (30 ms) | 32 (31 ms) | 16* (74 ms) | 16* (30 ms) | 16* (34 ms) |
| mqtbench | vqe_two_local | mapped | 4–128 | 32 (954 ms) | 32 (1.0 s) | 16* (556 ms) | 16* (126 ms) | 16* (128 ms) |
| mqtbench | vqe_two_local | opt | 4–256 | 32 (42 ms) | 32 (47 ms) | 16* (271 ms) | 16* (72 ms) | 16* (70 ms) |
| mqtbench | wstate | mapped | 4–128 | 128 (68 ms) | 128 (49 ms) | 16* (60 ms) | 16* (25 ms) | 16* (27 ms) |
| mqtbench | wstate | opt | 4–256 | 256 (171 ms) | 256 (133 ms) | 16* (51 ms) | 16* (26 ms) | 16* (23 ms) |
