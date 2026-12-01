## Outcomes

All 1134 pairs (378 datasets x 3: one equivalent, two non-equivalent).

| outcome | QCEC default | QCEC no-ZX | qcanopy CPU | qcanopy default |
|---|---:|---:|---:|---:|
| correct, exact | 892 | 874 | 537 | 558 |
| correct, 2 random states | 0 | 0 | 112 | 104 |
| correct but only "probably" | 13 | 30 | 0 | 0 |
| "probably", pointing the wrong way | 6 | 4 | 0 | 0 |
| no verdict (gave up early) | 20 | 0 | 0 | 0 |
| timeout (300 s) | 23 | 33 | 8 | 3 |
| out of memory | 22 | 23 | 144 | 138 |
| unsupported (> 32 qubits) | 0 | 0 | 330 | 330 |
| skipped (series cut off) | 158 | 170 | 3 | 1 |
| **decided correctly** | **892** | **874** | **649** | **662** |
| total time | 5.3 h | 7.1 h | 2.0 h | 1.5 h |

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU | QCEC default | 625 | 364 (58%) | 1.37x | 0.81x | 36 ms | 31 ms |
| qcanopy CPU | QCEC no-ZX | 620 | 362 (58%) | 1.35x | 0.79x | 35 ms | 31 ms |
| qcanopy default | QCEC default | 637 | 66 (10%) | 0.17x | 0.26x | 223 ms | 31 ms |
| qcanopy default | QCEC no-ZX | 633 | 64 (10%) | 0.18x | 0.26x | 223 ms | 31 ms |

qcanopy default vs qcanopy CPU on 649 pairs both decided: default faster on 124, median speed-up 0.23x, geometric mean 0.38x.

## Median time by size

Median seconds per pair over the pairs each configuration decided correctly (count in brackets).

| qubits | QCEC default | QCEC no-ZX | qcanopy CPU | qcanopy default |
|---|---:|---:|---:|---:|
| 1–8 (336 pairs) | 30 ms (336) | 30 ms (336) | 15 ms (336) | 83 ms (336) |
| 9–12 (78 pairs) | 35 ms (73) | 33 ms (69) | 25 ms (78) | 219 ms (78) |
| 13–16 (168 pairs) | 33 ms (154) | 32 ms (148) | 157 ms (168) | 252 ms (168) |
| 17–20 (42 pairs) | 36 ms (39) | 37 ms (42) | 1.2 s (42) | 328 ms (42) |
| 21–24 (24 pairs) | 37 ms (22) | 39 ms (24) | 56.0 s (23) | 4.8 s (24) |
| 25–28 (18 pairs) | 62 ms (17) | 67 ms (18) | 227 s (2) | 54.5 s (14) |
| 29–32 (138 pairs) | 34 ms (92) | 34 ms (92) | – (0) | – (0) |
| 33+ (330 pairs) | 68 ms (159) | 60 ms (145) | – (0) | – (0) |

## Largest equivalent pair decided, per series

Qubits (and time) of the largest compiled, equivalent pair each configuration decided correctly. `*`: qcanopy's verdict came from 2 random states, not a proof.

| suite | family | variant | sizes built | QCEC default | QCEC no-ZX | qcanopy CPU | qcanopy default |
|---|---|---|---|---|---|---|---|
| feynman | adder_n | mapped | 24–24 | 24 (47 ms) | 24 (42 ms) | 24* (263 s) | 24* (16.7 s) |
| feynman | adder_n | opt | 24–24 | 24 (60 ms) | 24 (53 ms) | 24* (187 s) | 24* (12.4 s) |
| feynman | barenco_tof_n | mapped | 5–19 | 19 (43 ms) | 19 (37 ms) | 19* (4.5 s) | 19* (420 ms) |
| feynman | barenco_tof_n | opt | 5–19 | 19 (37 ms) | 19 (40 ms) | 19* (1.9 s) | 19* (361 ms) |
| feynman | csla_mux_n | mapped | 15–15 | 15 (31 ms) | 15 (28 ms) | 15* (109 ms) | 15* (234 ms) |
| feynman | csla_mux_n | opt | 15–15 | 15 (29 ms) | 15 (29 ms) | 15* (77 ms) | 15* (214 ms) |
| feynman | csum_mux_n | mapped | 30–30 | 30 (41 ms) | 30 (33 ms) | – | – |
| feynman | csum_mux_n | opt | 30–30 | 30 (33 ms) | 30 (31 ms) | – | – |
| feynman | gf2^n_mult | mapped | 12–96 | 96 (4.6 s) | 30 (2.7 s) | 21* (35.3 s) | 27* (202 s) |
| feynman | gf2^n_mult | opt | 12–384 | 192 (64.1 s) | 30 (2.3 s) | 24* (172 s) | 27* (109 s) |
| feynman | grover_n | mapped | 9–9 | 9 (43 ms) | 9 (47 ms) | 9* (28 ms) | 9* (67 ms) |
| feynman | grover_n | opt | 9–9 | 9 (48 ms) | 9 (50 ms) | 9* (27 ms) | 9* (66 ms) |
| feynman | hamn-high | mapped | 20–20 | 20 (698 ms) | 20 (608 ms) | 20* (111 s) | 20* (7.3 s) |
| feynman | hamn-high | opt | 20–20 | 20 (604 ms) | 20 (587 ms) | 20* (59.0 s) | 20* (4.2 s) |
| feynman | hamn-low | mapped | 17–17 | 17 (37 ms) | 17 (36 ms) | 17* (1.2 s) | 17* (289 ms) |
| feynman | hamn-low | opt | 17–17 | 17 (37 ms) | 17 (33 ms) | 17* (512 ms) | 17* (260 ms) |
| feynman | hamn-med | mapped | 17–17 | 17 (68 ms) | 17 (58 ms) | 17* (2.2 s) | 17* (415 ms) |
| feynman | hamn-med | opt | 17–17 | 17 (66 ms) | 17 (56 ms) | 17* (1.3 s) | 17* (294 ms) |
| feynman | hwbn | mapped | 7–12 | 12 (10.4 s) | 12 (9.0 s) | 12* (897 ms) | 12* (943 ms) |
| feynman | hwbn | opt | 7–16 | 12 (12.5 s) | 12 (10.7 s) | 16* (87.0 s) | 16* (39.6 s) |
| feynman | mod5_n | mapped | 5–5 | 5 (29 ms) | 5 (30 ms) | 5 (15 ms) | 5 (71 ms) |
| feynman | mod5_n | opt | 5–5 | 5 (30 ms) | 5 (29 ms) | 5 (15 ms) | 5 (74 ms) |
| feynman | mod_adder_n | mapped | 28–28 | 28 (4.5 s) | 28 (8.3 s) | – | – |
| feynman | mod_adder_n | opt | 28–28 | 28 (4.5 s) | 28 (9.3 s) | – | – |
| feynman | mod_mult_n | mapped | 9–9 | 9 (21 ms) | 9 (24 ms) | 9* (20 ms) | 9 (223 ms) |
| feynman | mod_mult_n | opt | 9–9 | 9 (33 ms) | 9 (22 ms) | 9* (20 ms) | 9 (234 ms) |
| feynman | mod_red_n | mapped | 11–11 | 11 (30 ms) | 11 (31 ms) | 11* (26 ms) | 11* (68 ms) |
| feynman | mod_red_n | opt | 11–11 | 11 (30 ms) | 11 (29 ms) | 11* (19 ms) | 11* (64 ms) |
| feynman | qcla_adder_n | mapped | 36–36 | 36 (41 ms) | 36 (46 ms) | – | – |
| feynman | qcla_adder_n | opt | 36–36 | 36 (42 ms) | 36 (39 ms) | – | – |
| feynman | qcla_com_n | mapped | 24–24 | 24 (36 ms) | 24 (30 ms) | 24* (133 s) | 24* (9.5 s) |
| feynman | qcla_com_n | opt | 24–24 | 24 (35 ms) | 24 (40 ms) | 24* (85.6 s) | 24* (7.3 s) |
| feynman | qcla_mod_n | mapped | 26–26 | 26 (64 ms) | 26 (64 ms) | – | 26* (65.5 s) |
| feynman | qcla_mod_n | opt | 26–26 | 26 (62 ms) | 26 (69 ms) | – | 26* (43.6 s) |
| feynman | qft_n | mapped | 5–5 | 5 (31 ms) | 5 (35 ms) | 5 (15 ms) | 5 (69 ms) |
| feynman | qft_n | opt | 5–5 | 5 (24 ms) | 5 (20 ms) | 5 (14 ms) | 5 (67 ms) |
| feynman | rc_adder_n | mapped | 14–14 | 14 (30 ms) | 14 (34 ms) | 14* (62 ms) | 14* (258 ms) |
| feynman | rc_adder_n | opt | 14–14 | 14 (29 ms) | 14 (30 ms) | 14* (44 ms) | 14* (209 ms) |
| feynman | tof_n | mapped | 5–19 | 19 (28 ms) | 19 (34 ms) | 19* (1.7 s) | 19* (368 ms) |
| feynman | tof_n | opt | 5–19 | 19 (32 ms) | 19 (30 ms) | 19* (1.2 s) | 19* (342 ms) |
| feynman | vbe_adder_n | mapped | 10–10 | 10 (21 ms) | 10 (30 ms) | 10* (18 ms) | 10 (261 ms) |
| feynman | vbe_adder_n | opt | 10–10 | 10 (30 ms) | 10 (30 ms) | 10* (16 ms) | 10 (276 ms) |
| mqtbench | ae | mapped | 4–32 | 16 (168 ms) | 16 (161 ms) | 16* (544 ms) | 16* (303 ms) |
| mqtbench | ae | opt | 4–32 | 16 (532 ms) | 16 (508 ms) | 16* (349 ms) | 16* (286 ms) |
| mqtbench | bmw_quark_copula | mapped | 4–128 | 16 (59 ms) | 16 (71 ms) | 16* (663 ms) | 16* (301 ms) |
| mqtbench | bmw_quark_copula | opt | 4–256 | 32 (318 ms) | 32 (279 ms) | 16* (327 ms) | 16* (249 ms) |
| mqtbench | bv | mapped | 4–128 | 128 (44 ms) | 128 (40 ms) | 16* (66 ms) | 16* (228 ms) |
| mqtbench | bv | opt | 4–256 | 256 (53 ms) | 256 (68 ms) | 16* (33 ms) | 16* (226 ms) |
| mqtbench | cdkm_ripple_carry_adder | mapped | 4–128 | 128 (240 ms) | 128 (203 ms) | 16* (199 ms) | 16* (265 ms) |
| mqtbench | cdkm_ripple_carry_adder | opt | 4–256 | 256 (1.7 s) | 256 (6.5 s) | 16* (137 ms) | 16* (232 ms) |
| mqtbench | dj | mapped | 4–128 | 128 (49 ms) | 128 (36 ms) | 16* (85 ms) | 16* (238 ms) |
| mqtbench | dj | opt | 4–256 | 256 (53 ms) | 256 (339 ms) | 16* (59 ms) | 16* (227 ms) |
| mqtbench | draper_qft_adder | mapped | 4–128 | 32 (114 ms) | 32 (14.0 s) | 16* (404 ms) | 16* (260 ms) |
| mqtbench | draper_qft_adder | opt | 4–256 | 32 (113 ms) | 16 (109 ms) | 16* (239 ms) | 16* (239 ms) |
| mqtbench | ghz | mapped | 4–128 | 128 (35 ms) | 128 (22 ms) | 16* (44 ms) | 16* (232 ms) |
| mqtbench | ghz | opt | 4–256 | 256 (41 ms) | 256 (32 ms) | 16* (32 ms) | 16* (236 ms) |
| mqtbench | graphstate | mapped | 4–128 | 128 (86 ms) | 64 (2.9 s) | 16* (104 ms) | 16* (246 ms) |
| mqtbench | graphstate | opt | 4–256 | 64 (39 ms) | 32 (84 ms) | 16* (44 ms) | 16* (228 ms) |
| mqtbench | grover | mapped | 4–14 | 10 (33.3 s) | 10 (263 s) | 14* (262 s) | 14* (240 s) |
| mqtbench | grover | opt | 4–14 | 10 (199 s) | 8 (1.0 s) | 14* (90.5 s) | 14* (72.3 s) |
| mqtbench | hrs_cumulative_multiplier | mapped | 5–65 | 9 (65 ms) | 17 (1.7 s) | 17* (10.0 s) | 17* (604 ms) |
| mqtbench | hrs_cumulative_multiplier | opt | 5–129 | 5 (33 ms) | 17 (2.2 s) | 17* (8.1 s) | 17* (559 ms) |
| mqtbench | modular_adder | mapped | 4–128 | 128 (184 ms) | 128 (160 ms) | 16* (306 ms) | 16* (257 ms) |
| mqtbench | modular_adder | opt | 4–256 | 256 (391 ms) | 256 (381 ms) | 16* (126 ms) | 16* (225 ms) |
| mqtbench | multiplier | mapped | 4–64 | 16 (705 ms) | 16 (538 ms) | 16* (5.1 s) | 16* (533 ms) |
| mqtbench | multiplier | opt | 4–128 | 16 (774 ms) | 16 (677 ms) | 16* (2.0 s) | 16* (426 ms) |
| mqtbench | qaoa | mapped | 4–128 | 32 (183 ms) | 32 (1.5 s) | 16* (499 ms) | 16* (294 ms) |
| mqtbench | qaoa | opt | 4–256 | 64 (103 ms) | 64 (86 ms) | 16* (263 ms) | 16* (272 ms) |
| mqtbench | qft | mapped | 4–128 | 16 (76 ms) | 16 (129 ms) | 16* (438 ms) | 16* (271 ms) |
| mqtbench | qft | opt | 4–256 | 16 (39 ms) | 16 (248 ms) | 16* (303 ms) | 16* (262 ms) |
| mqtbench | qftentangled | mapped | 4–128 | 16 (76 ms) | 16 (355 ms) | 16* (433 ms) | 16* (265 ms) |
| mqtbench | qftentangled | opt | 4–256 | 16 (41 ms) | 16 (686 ms) | 16* (300 ms) | 16* (244 ms) |
| mqtbench | qnn | mapped | 4–128 | 128 (68 ms) | 128 (35 ms) | 16* (63 ms) | 16* (252 ms) |
| mqtbench | qnn | opt | 4–256 | 256 (59 ms) | 256 (50 ms) | 16* (71 ms) | 16* (245 ms) |
| mqtbench | qpeexact | mapped | 4–128 | 16 (48 ms) | 16 (217 ms) | 16* (452 ms) | 16* (278 ms) |
| mqtbench | qpeexact | opt | 4–256 | 16 (44 ms) | 16 (730 ms) | 16* (359 ms) | 16* (301 ms) |
| mqtbench | qpeinexact | mapped | 4–128 | 16 (46 ms) | 16 (222 ms) | 16* (497 ms) | 16* (314 ms) |
| mqtbench | qpeinexact | opt | 4–256 | 16 (60 ms) | 16 (736 ms) | 16* (311 ms) | 16* (259 ms) |
| mqtbench | qwalk | mapped | 4–16 | 16 (73.4 s) | 8 (3.8 s) | 16* (54.8 s) | 16* (20.6 s) |
| mqtbench | qwalk | opt | 4–16 | 16 (71.5 s) | 8 (383 ms) | 16* (23.6 s) | 16* (1.4 s) |
| mqtbench | vbe_ripple_carry_adder | mapped | 4–127 | 127 (438 ms) | 31 (73 ms) | 16* (267 ms) | 16* (270 ms) |
| mqtbench | vbe_ripple_carry_adder | opt | 4–127 | 127 (403 ms) | 31 (70 ms) | 16* (143 ms) | 16* (227 ms) |
| mqtbench | vqe_real_amp | mapped | 4–128 | 32 (35 ms) | 32 (33 ms) | 16* (101 ms) | 16* (242 ms) |
| mqtbench | vqe_real_amp | opt | 4–256 | 32 (38 ms) | 32 (35 ms) | 16* (108 ms) | 16* (279 ms) |
| mqtbench | vqe_su2 | mapped | 4–128 | 32 (31 ms) | 32 (32 ms) | 16* (126 ms) | 16* (299 ms) |
| mqtbench | vqe_su2 | opt | 4–256 | 32 (30 ms) | 32 (31 ms) | 16* (120 ms) | 16* (293 ms) |
| mqtbench | vqe_two_local | mapped | 4–128 | 32 (954 ms) | 32 (1.0 s) | 16* (595 ms) | 16* (274 ms) |
| mqtbench | vqe_two_local | opt | 4–256 | 32 (42 ms) | 32 (47 ms) | 16* (305 ms) | 16* (252 ms) |
| mqtbench | wstate | mapped | 4–128 | 128 (68 ms) | 128 (49 ms) | 16* (61 ms) | 16* (224 ms) |
| mqtbench | wstate | opt | 4–256 | 256 (171 ms) | 256 (133 ms) | 16* (70 ms) | 16* (236 ms) |
