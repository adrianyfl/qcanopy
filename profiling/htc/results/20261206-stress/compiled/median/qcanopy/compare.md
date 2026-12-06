## Outcomes

All 88 pairs: 22 random datasets, one per (qubits, gates) point, 4 pairs each; 44 equivalent.

| outcome | QCEC default | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 56 | 40 | 47 | 48 |
| correct, 2 random states | 0 | 39 | 38 | 39 |
| wrong verdict | 0 | 1 | 1 | 1 |
| no verdict (gave up early) | 7 | 0 | 0 | 0 |
| timeout (3600 s) | 25 | 0 | 2 | 0 |
| not run yet | 0 | 8 | 0 | 0 |
| **decided correctly** | **56** | **79** | **85** | **87** |
| total time | 28.5 h | 2.0 h | 3.8 h | 0.4 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC default | 52 | 40 (77%) | 4.64x | 5.41x | 140 ms | 1.7 s |
| qcanopy CPU OpenMP | QCEC default | 56 | 39 (70%) | 7.22x | 9.36x | 76 ms | 2.3 s |
| qcanopy CPU+GPU | QCEC default | 56 | 48 (86%) | 29.01x | 21.47x | 29 ms | 2.3 s |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 79 | 68 (86%) | 3.90x | 2.73x | 36 | 6.16x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 79 | 73 (92%) | 7.92x | 7.43x | 36 | 26.21x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 85 | 83 (98%) | 2.31x | 2.95x | 29 | 7.24x |

## Median time per point

Rows: qubits. Columns: gates per circuit (both circuits of a pair have about that many). Each cell is the median time over the pairs the system decided correctly; `(3/4)` means it decided only some of the point's pairs. Where it decided none, the cell says what happened.

### QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 23 ms | 83 ms | 627 ms (2/4) | 2.2 s (3/4) |
| 12 | 42 ms | 2.0 s | 10.5 s (2/4) | 39.7 s (2/4) |
| 16 | 36 ms | 11.5 s | 401 s (2/4) | 18 min (2/4) |
| 20 | 86 ms | 289 s | timeout | timeout |
| 24 | 1.9 s | 362 s (3/4) | timeout | timeout |
| 28 |  | 266 s |  | timeout |

### qcanopy CPU 1 thread

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 14 ms | 16 ms | 25 ms | 68 ms |
| 12 | 21 ms | 31 ms | 73 ms | 237 ms |
| 16 | 140 ms | 328 ms | 794 ms | 2.8 s |
| 20 | 2.4 s | 6.6 s | 17.9 s | 46.3 s (3/4) |
| 24 | 38.4 s | 133 s | 419 s | 17 min |
| 28 |  | not run |  | not run |

### qcanopy CPU OpenMP

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 32 ms | 32 ms | 28 ms | 64 ms |
| 12 | 18 ms | 24 ms | 53 ms | 164 ms |
| 16 | 41 ms | 101 ms | 174 ms | 465 ms |
| 20 | 393 ms | 686 ms | 1.6 s | 4.7 s (3/4) |
| 24 | 11.7 s | 27.3 s | 74.9 s | 184 s |
| 28 |  | 411 s |  | 27 min (2/4) |

### qcanopy CPU+GPU

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 12 ms | 23 ms | 14 ms | 29 ms |
| 12 | 12 ms | 16 ms | 31 ms | 82 ms |
| 16 | 21 ms | 35 ms | 80 ms | 246 ms |
| 20 | 291 ms | 318 ms | 384 ms | 507 ms (3/4) |
| 24 | 2.9 s | 4.0 s | 6.6 s | 16.3 s |
| 28 |  | 60.0 s |  | 227 s |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster). `–`: no pair both decided.

### qcanopy CPU 1 thread vs QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 1.6x | 5.3x | 21x | 44x |
| 12 | 1.9x | 75x | 196x | 245x |
| 16 | 0.26x | 34x | 743x | 631x |
| 20 | 0.046x | 93x | – | – |
| 24 | 0.069x | 3.4x | – | – |
| 28 | – | – | – | – |

### qcanopy CPU OpenMP vs QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 0.79x | 3.2x | 19x | 42x |
| 12 | 2.4x | 94x | 234x | 332x |
| 16 | 1x | 144x | 3,130x | 3,505x |
| 20 | 0.24x | 673x | – | – |
| 24 | 0.26x | 20x | – | – |
| 28 | – | 0.43x | – | – |

### qcanopy CPU+GPU vs QCEC default

| qubits | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|
| 8 | 1.8x | 3.8x | 44x | 76x |
| 12 | 3.6x | 136x | 438x | 642x |
| 16 | 1.5x | 311x | 6,489x | 4,628x |
| 20 | 0.3x | 981x | – | – |
| 24 | 0.87x | 131x | – | – |
| 28 | – | 3.3x | – | – |
