## Outcomes

All 88 pairs: 22 random datasets, one per (qubits, gates) point, 4 pairs each; 0 equivalent.

| outcome | QCEC default | qcanopy CPU 1 thread | qcanopy CPU OpenMP |
|---|---:|---:|---:|
| correct, exact | 61 | 80 | 88 |
| no verdict (gave up early) | 1 | 0 | 0 |
| timeout (3600 s) | 16 | 0 | 0 |
| out of memory | 10 | 0 | 0 |
| not run yet | 0 | 8 | 0 |
| **decided correctly** | **61** | **80** | **88** |
| total time | 25.0 h | 0.0 h | 0.2 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 60 | 46 (77%) | 17.27x | 13.14x | 86 ms | 943 ms |
| qcanopy CPU OpenMP | QCEC default | 61 | 41 (67%) | 16.86x | 16.80x | 51 ms | 1.0 s |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 80 | 49 (61%) | 1.07x | 1.26x | 25 | 1.33x |

## Median time per point

Rows: qubits. Columns: gates per circuit (both circuits of a pair have about that many). Each cell is the median time over the pairs the system decided correctly; `(3/4)` means it decided only some of the point's pairs. Where it decided none, the cell says what happened.

### QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 23 ms | 105 ms | 398 ms | 1.2 s |
| 12 | 16 ms | 1.7 s | 8.1 s | 25.5 s |
| 16 | 31 ms | 72.2 s (3/4) | 223 s | 864 s |
| 20 | 113 ms | 21 min | timeout | timeout |
| 24 | 416 ms | 864 ms (1/4) | out of memory | timeout |
| 28 |  | 9.5 s (1/4) |  | timeout |

### qcanopy CPU 1 thread

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 14 ms | 17 ms | 21 ms | 60 ms |
| 12 | 16 ms | 32 ms | 79 ms | 153 ms |
| 16 | 72 ms | 209 ms | 581 ms | 2.0 s |
| 20 | 317 ms | 442 ms | 847 ms | 2.5 s |
| 24 | 2.6 s | 2.8 s | 3.5 s | 5.0 s |
| 28 |  | not run |  | not run |

### qcanopy CPU OpenMP

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 31 ms | 30 ms | 27 ms | 63 ms |
| 12 | 19 ms | 22 ms | 43 ms | 119 ms |
| 16 | 34 ms | 57 ms | 135 ms | 409 ms |
| 20 | 277 ms | 489 ms | 1.4 s | 4.4 s |
| 24 | 2.5 s | 2.7 s | 3.3 s | 5.3 s |
| 28 |  | 42.0 s |  | 55.8 s |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster). `–`: no pair both decided.

### qcanopy CPU 1 thread vs QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 1.4x | 5.9x | 17x | 19x |
| 12 | 1x | 60x | 110x | 152x |
| 16 | 0.4x | 325x | 327x | 432x |
| 20 | 0.32x | 2,807x | – | – |
| 24 | 0.16x | 0.33x | – | – |
| 28 | – | – | – | – |

### qcanopy CPU OpenMP vs QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 0.72x | 4x | 15x | 19x |
| 12 | 0.81x | 85x | 190x | 233x |
| 16 | 0.8x | 1,242x | 1,740x | 2,156x |
| 20 | 0.39x | 2,197x | – | – |
| 24 | 0.15x | 0.38x | – | – |
| 28 | – | 0.23x | – | – |
