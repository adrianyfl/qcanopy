## Outcomes

All 160 pairs: 40 random datasets, one per (qubits, gates) point, 4 pairs each, half of them equivalent.

| outcome | QCEC simulation checker | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 60 | 90 | 88 | 102 |
| correct, 2 random states | 0 | 30 | 32 | 38 |
| correct but only "probably" | 62 | 0 | 0 | 0 |
| wrong verdict | 2 | 0 | 0 | 0 |
| out of memory | 17 | 40 | 40 | 20 |
| skipped (series cut off) | 19 | 0 | 0 | 0 |
| **decided correctly** | **122** | **120** | **120** | **140** |
| total time | 31.1 h | 0.3 h | 0.1 h | 0.3 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC simulation checker | 106 | 95 (90%) | 9.85x | 13.29x | 42 ms | 268 ms |
| qcanopy CPU OpenMP | QCEC simulation checker | 106 | 98 (92%) | 10.77x | 21.05x | 33 ms | 268 ms |
| qcanopy CPU+GPU | QCEC simulation checker | 114 | 98 (86%) | 4.60x | 11.90x | 65 ms | 268 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 120 | 99 (82%) | 1.48x | 1.61x | 32 | 2.21x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 120 | 83 (69%) | 1.30x | 1.49x | 32 | 3.97x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 120 | 54 (45%) | 0.99x | 0.92x | 26 | 2.03x |

## Median time per point

Rows: qubits. Columns: gates per circuit (both circuits of a pair have about that many). Each cell is the median time over the pairs the system decided correctly; `(3/4)` means it decided only some of the point's pairs. Where it decided none, the cell says what happened.

### QCEC simulation checker

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 35 ms | 36 ms | 35 ms | 85 ms | 158 ms |
| 8 | 35 ms | 43 ms | 83 ms | 239 ms | 634 ms |
| 12 | 36 ms | 213 ms | 960 ms | 4.2 s | 11.7 s |
| 16 | 40 ms | 956 ms | 40.9 s | 156 s | 519 s |
| 20 | 37 ms (3/4) | 7.6 s | 21 min | 92 min | 5.6 h |
| 24 | 35 ms (3/4) | 4.9 s | out of memory | out of memory | out of memory |
| 28 | 37 ms | 156 s | out of memory | skipped | skipped |
| 32 | 37 ms | 411 s | skipped | skipped | skipped |

### qcanopy CPU 1 thread

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 15 ms | 14 ms | 16 ms | 21 ms | 40 ms |
| 8 | 23 ms | 41 ms | 16 ms | 21 ms | 43 ms |
| 12 | 15 ms | 16 ms | 23 ms | 45 ms | 121 ms |
| 16 | 30 ms | 59 ms | 144 ms | 396 ms | 1.3 s |
| 20 | 299 ms | 733 ms | 2.0 s | 3.2 s | 10.4 s |
| 24 | 2.7 s | 5.0 s | 14.4 s | 45.1 s | 156 s |
| 28 | out of memory | out of memory | out of memory | out of memory | out of memory |
| 32 | out of memory | out of memory | out of memory | out of memory | out of memory |

### qcanopy CPU OpenMP

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 14 ms | 16 ms | 20 ms | 40 ms |
| 8 | 17 ms | 21 ms | 34 ms | 22 ms | 41 ms |
| 12 | 15 ms | 15 ms | 18 ms | 28 ms | 60 ms |
| 16 | 20 ms | 28 ms | 50 ms | 101 ms | 305 ms |
| 20 | 132 ms | 213 ms | 480 ms | 1.3 s | 3.1 s |
| 24 | 1.9 s | 2.9 s | 6.8 s | 18.4 s | 61.5 s |
| 28 | out of memory | out of memory | out of memory | out of memory | out of memory |
| 32 | out of memory | out of memory | out of memory | out of memory | out of memory |

### qcanopy CPU+GPU

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 14 ms | 16 ms | 20 ms | 39 ms |
| 8 | 17 ms | 21 ms | 35 ms | 20 ms | 93 ms |
| 12 | 60 ms | 63 ms | 66 ms | 84 ms | 110 ms |
| 16 | 21 ms | 28 ms | 45 ms | 102 ms | 400 ms |
| 20 | 130 ms | 356 ms | 439 ms | 654 ms | 1.4 s |
| 24 | 1.9 s | 2.2 s | 2.7 s | 3.9 s | 9.8 s |
| 28 | 21.6 s | 23.7 s | 28.3 s | 51.9 s | 143 s |
| 32 | out of memory | out of memory | out of memory | out of memory | out of memory |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster), against QCEC simulation checker. `–`: no pair both decided.

### qcanopy CPU 1 thread

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.4x | 2.5x | 2.2x | 4.2x | 3.9x |
| 8 | 1.6x | 1.1x | 5.3x | 11x | 15x |
| 12 | 2.5x | 14x | 40x | 92x | 110x |
| 16 | 1.4x | 14x | 317x | 436x | 439x |
| 20 | 0.11x | 12x | 644x | 2,331x | 2,469x |
| 24 | 0.011x | 0.7x | – | – | – |
| 28 | – | – | – | – | – |
| 32 | – | – | – | – | – |

### qcanopy CPU OpenMP

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.4x | 2.5x | 2.2x | 4.2x | 4.1x |
| 8 | 2.1x | 2.1x | 2.5x | 11x | 15x |
| 12 | 2.5x | 14x | 54x | 150x | 217x |
| 16 | 2x | 32x | 838x | 1,661x | 1,846x |
| 20 | 0.24x | 41x | 2,594x | 4,807x | 6,972x |
| 24 | 0.018x | 1.3x | – | – | – |
| 28 | – | – | – | – | – |
| 32 | – | – | – | – | – |

### qcanopy CPU+GPU

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.4x | 2.6x | 2.2x | 4.2x | 4.1x |
| 8 | 2.1x | 2.1x | 2.4x | 12x | 6.6x |
| 12 | 0.61x | 3.4x | 14x | 56x | 112x |
| 16 | 2x | 32x | 948x | 1,646x | 1,313x |
| 20 | 0.25x | 22x | 2,699x | 8,711x | 15,232x |
| 24 | 0.018x | 2x | – | – | – |
| 28 | 0.0018x | 6.6x | – | – | – |
| 32 | – | – | – | – | – |
