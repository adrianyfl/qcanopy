## Outcomes

All 160 pairs: 40 random datasets, one per (qubits, gates) point, 4 pairs each, half of them equivalent.

| outcome | QCEC default | QCEC simulation checker | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|---:|
| correct, exact | 159 | 56 | 115 | 115 | 111 |
| correct, 2 random states | 0 | 0 | 32 | 34 | 38 |
| correct but only "probably" | 0 | 50 | 0 | 0 | 0 |
| "probably", pointing the wrong way | 0 | 2 | 0 | 0 | 0 |
| timeout (3600 s) | 1 | 51 | 2 | 0 | 0 |
| out of memory | 0 | 1 | 11 | 11 | 11 |
| **decided correctly** | **159** | **106** | **147** | **149** | **149** |
| total time | 3.0 h | 55.6 h | 6.1 h | 1.7 h | 0.3 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 147 | 28 (19%) | 0.28x | 0.14x | 371 ms | 44 ms |
| qcanopy CPU 1 thread | QCEC simulation checker | 102 | 71 (70%) | 5.96x | 5.78x | 57 ms | 306 ms |
| qcanopy CPU OpenMP | QCEC default | 149 | 37 (25%) | 0.34x | 0.24x | 151 ms | 44 ms |
| qcanopy CPU OpenMP | QCEC simulation checker | 102 | 75 (74%) | 5.82x | 8.72x | 47 ms | 306 ms |
| qcanopy CPU+GPU | QCEC default | 149 | 61 (41%) | 0.70x | 0.51x | 114 ms | 44 ms |
| qcanopy CPU+GPU | QCEC simulation checker | 102 | 88 (86%) | 11.33x | 14.88x | 26 ms | 306 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 147 | 110 (75%) | 1.37x | 1.82x | 60 | 2.88x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 147 | 137 (93%) | 2.35x | 3.77x | 60 | 8.10x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 149 | 136 (91%) | 1.91x | 2.12x | 51 | 3.18x |

## Median time per point

Rows: qubits. Columns: gates per circuit (both circuits of a pair have about that many). Each cell is the median time over the pairs the system decided correctly; `(3/4)` means it decided only some of the point's pairs. Where it decided none, the cell says what happened.

### QCEC default

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 5.2 ms | 9.6 ms | 16 ms | 51 ms | 135 ms |
| 8 | 6.5 ms | 9.1 ms | 17 ms | 44 ms | 143 ms |
| 12 | 7.4 ms | 11 ms | 16 ms | 46 ms | 143 ms |
| 16 | 9.6 ms | 20 ms | 38 ms | 55 ms | 142 ms |
| 20 | 10 ms | 32 ms | 79 ms | 538 ms | 270 ms |
| 24 | 8.1 ms | 244 ms | 1.7 s | 2.4 s | 722 ms |
| 28 | 6.9 ms | 70 ms | 5.1 s | 8.4 s | 36.0 s |
| 32 | 8.3 ms | 94.1 s | 156 s | 18 min | 122 s (3/4) |

### QCEC simulation checker

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 9.6 ms | 14 ms | 34 ms | 101 ms | 291 ms |
| 8 | 18 ms | 160 ms | 734 ms | 2.4 s | 5.5 s |
| 12 | 21 ms | 2.9 s | 10.5 s | 32.8 s | 147 s |
| 16 | 29 ms | 13.0 s | 584 s | 250 s (2/4) | 655 s (2/4) |
| 20 | 33 ms (3/4) | 32.9 s | 26 min (2/4) | timeout | timeout |
| 24 | 17 ms (3/4) | 18.1 s | timeout | timeout | timeout |
| 28 | 20 ms | 719 s (3/4) | timeout | timeout | timeout |
| 32 | 19 ms | 605 s (3/4) | timeout | timeout | timeout |

### qcanopy CPU 1 thread

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 15 ms | 16 ms | 20 ms | 30 ms | 52 ms |
| 8 | 53 ms | 19 ms | 22 ms | 31 ms | 72 ms |
| 12 | 17 ms | 22 ms | 36 ms | 72 ms | 299 ms |
| 16 | 44 ms | 103 ms | 533 ms | 1.2 s | 3.0 s |
| 20 | 591 ms | 1.2 s | 2.9 s | 8.7 s | 29.6 s |
| 24 | 3.8 s | 8.7 s | 31.9 s | 99.2 s | 436 s |
| 28 | 64.0 s | 253 s | 461 s | 30 min | 21 min (2/4) |
| 32 | 114 ms (2/4) | 145 ms (2/4) | 316 ms (2/4) | 787 ms (2/4) | 1.8 s (1/4) |

### qcanopy CPU OpenMP

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 16 ms | 19 ms | 29 ms | 71 ms |
| 8 | 28 ms | 30 ms | 16 ms | 32 ms | 63 ms |
| 12 | 16 ms | 20 ms | 33 ms | 53 ms | 116 ms |
| 16 | 25 ms | 36 ms | 92 ms | 211 ms | 622 ms |
| 20 | 293 ms | 472 ms | 986 ms | 2.1 s | 5.5 s |
| 24 | 2.0 s | 2.4 s | 6.7 s | 23.3 s | 61.9 s |
| 28 | 35.2 s | 79.8 s | 83.0 s | 290 s | 951 s |
| 32 | 112 ms (2/4) | 148 ms (2/4) | 301 ms (2/4) | 615 ms (2/4) | 1.8 s (1/4) |

### qcanopy CPU+GPU

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 6.2 ms | 7.0 ms | 9.2 ms | 13 ms | 32 ms |
| 8 | 11 ms | 15 ms | 25 ms | 16 ms | 34 ms |
| 12 | 9.7 ms | 11 ms | 16 ms | 33 ms | 90 ms |
| 16 | 16 ms | 22 ms | 39 ms | 88 ms | 267 ms |
| 20 | 138 ms | 302 ms | 329 ms | 404 ms | 676 ms |
| 24 | 2.1 s | 1.7 s | 2.1 s | 3.2 s | 7.3 s |
| 28 | 24.1 s | 25.3 s | 29.5 s | 42.1 s | 93.9 s |
| 32 | 271 ms (2/4) | 292 ms (2/4) | 360 ms (2/4) | 603 ms (2/4) | 1.5 s (1/4) |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster). `–`: no pair both decided.

### qcanopy CPU 1 thread vs QCEC default

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 0.32x | 0.64x | 0.89x | 1.8x | 2.6x |
| 8 | 0.13x | 0.5x | 0.84x | 1.6x | 2.6x |
| 12 | 0.48x | 0.56x | 0.47x | 0.74x | 0.63x |
| 16 | 0.23x | 0.22x | 0.078x | 0.043x | 0.048x |
| 20 | 0.021x | 0.022x | 0.084x | 0.062x | 0.04x |
| 24 | 0.0029x | 0.11x | 0.32x | 0.013x | 0.02x |
| 28 | 0.00015x | 0.00049x | 0.061x | 0.011x | 1.3x |
| 32 | 0.049x | 20x | 43x | 1,769x | 69x |

### qcanopy CPU OpenMP vs QCEC default

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 0.36x | 0.64x | 0.96x | 1.8x | 2x |
| 8 | 0.23x | 0.32x | 1.2x | 1.4x | 2.5x |
| 12 | 0.56x | 0.53x | 0.46x | 1x | 1.3x |
| 16 | 0.39x | 0.54x | 0.34x | 0.27x | 0.28x |
| 20 | 0.04x | 0.06x | 0.11x | 0.25x | 0.08x |
| 24 | 0.0042x | 0.11x | 0.4x | 0.073x | 0.03x |
| 28 | 0.00021x | 0.00087x | 0.072x | 0.059x | 0.037x |
| 32 | 0.05x | 19x | 44x | 1,886x | 68x |

### qcanopy CPU+GPU vs QCEC default

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 0.84x | 1.4x | 1.8x | 3.9x | 4.2x |
| 8 | 0.64x | 0.61x | 0.69x | 2.7x | 4.1x |
| 12 | 0.72x | 1x | 1x | 1.4x | 1.7x |
| 16 | 0.58x | 0.91x | 0.8x | 0.7x | 0.58x |
| 20 | 0.077x | 0.1x | 0.25x | 1.3x | 0.49x |
| 24 | 0.0039x | 0.13x | 0.84x | 0.65x | 0.11x |
| 28 | 0.00029x | 0.0031x | 0.17x | 0.2x | 0.32x |
| 32 | 0.021x | 10x | 36x | 1,819x | 80x |

### qcanopy CPU 1 thread vs QCEC simulation checker

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 0.65x | 0.97x | 1.8x | 3.3x | 5.3x |
| 8 | 0.52x | 10x | 33x | 62x | 91x |
| 12 | 1.2x | 106x | 279x | 389x | 356x |
| 16 | 0.58x | 103x | 913x | 237x | 302x |
| 20 | 0.044x | 41x | 2,276x | – | – |
| 24 | 0.0031x | 4.5x | – | – | – |
| 28 | 0.00028x | 7.2x | – | – | – |
| 32 | 0.25x | 3,389x | – | – | – |

### qcanopy CPU OpenMP vs QCEC simulation checker

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 0.76x | 1x | 2.1x | 3.3x | 4x |
| 8 | 0.66x | 4.8x | 26x | 66x | 110x |
| 12 | 1.4x | 143x | 341x | 626x | 1,098x |
| 16 | 1.2x | 378x | 5,590x | 1,440x | 1,560x |
| 20 | 0.11x | 73x | 2,148x | – | – |
| 24 | 0.0093x | 8.3x | – | – | – |
| 28 | 0.00055x | 7.4x | – | – | – |
| 32 | 0.25x | 3,331x | – | – | – |

### qcanopy CPU+GPU vs QCEC simulation checker

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 1.6x | 2.2x | 4x | 7.1x | 8.9x |
| 8 | 1.7x | 11x | 29x | 147x | 155x |
| 12 | 2.1x | 242x | 592x | 795x | 1,368x |
| 16 | 1.8x | 550x | 12,816x | 3,915x | 2,671x |
| 20 | 0.22x | 109x | 5,028x | – | – |
| 24 | 0.0078x | 9.6x | – | – | – |
| 28 | 0.00097x | 34x | – | – | – |
| 32 | 0.1x | 1,655x | – | – | – |
