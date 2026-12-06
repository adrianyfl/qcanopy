## Outcomes

All 56 pairs: 14 random datasets, one per (qubits, gates) point, 4 pairs each; 28 equivalent.

| outcome | QCEC default | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 56 | 28 | 32 | 35 |
| correct, 2 random states | 0 | 18 | 19 | 21 |
| timeout (3600 s) | 0 | 2 | 5 | 0 |
| not run yet | 0 | 8 | 0 | 0 |
| **decided correctly** | **56** | **46** | **51** | **56** |
| total time | 0.2 h | 4.9 h | 6.9 h | 1.1 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 46 | 20 (43%) | 0.71x | 0.30x | 3.2 s | 2.0 s |
| qcanopy CPU OpenMP | QCEC default | 51 | 25 (49%) | 0.71x | 0.51x | 1.8 s | 2.1 s |
| qcanopy CPU+GPU | QCEC default | 56 | 35 (62%) | 1.80x | 1.38x | 906 ms | 2.1 s |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 46 | 37 (80%) | 1.78x | 2.22x | 26 | 3.70x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 46 | 46 (100%) | 3.26x | 7.72x | 26 | 22.74x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 51 | 51 (100%) | 2.33x | 3.61x | 31 | 5.95x |

## Median time per point

Rows: qubits. Columns: gates per circuit (both circuits of a pair have about that many). Each cell is the median time over the pairs the system decided correctly; `(3/4)` means it decided only some of the point's pairs. Where it decided none, the cell says what happened.

### QCEC default

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 722 ms | 2.7 s |
| 8 | 997 ms | 2.6 s |
| 12 | 616 ms | 2.1 s |
| 16 | 677 ms | 2.5 s |
| 20 | 1.0 s | 2.9 s |
| 24 | 4.2 s | 3.3 s |
| 28 | 74.4 s | 26.7 s |

### qcanopy CPU 1 thread

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 134 ms | 339 ms |
| 8 | 170 ms | 448 ms |
| 12 | 608 ms | 2.4 s |
| 16 | 8.4 s | 28.7 s |
| 20 | 81.9 s | 290 s |
| 24 | 22 min | 37 min (2/4) |
| 28 | not run | not run |

### qcanopy CPU OpenMP

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 116 ms | 420 ms |
| 8 | 153 ms | 453 ms |
| 12 | 335 ms | 1.2 s |
| 16 | 1.5 s | 4.3 s |
| 20 | 18.8 s | 69.2 s |
| 24 | 278 s | 524 s |
| 28 | 20 min (2/4) | 65.4 s (1/4) |

### qcanopy CPU+GPU

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 79 ms | 213 ms |
| 8 | 82 ms | 263 ms |
| 12 | 259 ms | 851 ms |
| 16 | 409 ms | 944 ms |
| 20 | 1.4 s | 4.1 s |
| 24 | 20.5 s | 66.2 s |
| 28 | 232 s | 741 s |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster). `–`: no pair both decided.

### qcanopy CPU 1 thread vs QCEC default

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 5.4x | 8.3x |
| 8 | 5.9x | 5.8x |
| 12 | 0.99x | 0.87x |
| 16 | 0.083x | 0.095x |
| 20 | 0.012x | 0.012x |
| 24 | 0.005x | 0.0015x |
| 28 | – | – |

### qcanopy CPU OpenMP vs QCEC default

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 5.5x | 7.8x |
| 8 | 6.3x | 5.6x |
| 12 | 1.7x | 1.8x |
| 16 | 0.44x | 0.55x |
| 20 | 0.053x | 0.046x |
| 24 | 0.034x | 0.0051x |
| 28 | 0.1x | 0.42x |

### qcanopy CPU+GPU vs QCEC default

| qubits | 30,000 gates | 100,000 gates |
|---:|---:|---:|
| 4 | 9.1x | 13x |
| 8 | 12x | 10x |
| 12 | 2.4x | 2.7x |
| 16 | 1.6x | 2.7x |
| 20 | 0.69x | 0.77x |
| 24 | 0.27x | 0.067x |
| 28 | 0.21x | 0.051x |
