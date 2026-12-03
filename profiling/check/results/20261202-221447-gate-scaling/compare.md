## Outcomes

All 160 pairs: 40 random datasets, one per (qubits, gates) point, 4 pairs each, half of them equivalent.

| outcome | QCEC simulation checker | qcanopy CPU 1 thread | qcanopy CPU OpenMP | qcanopy CPU+GPU |
|---|---:|---:|---:|---:|
| correct, exact | 60 | 105 | 104 | 109 |
| correct, 2 random states | 0 | 32 | 34 | 40 |
| correct but only "probably" | 62 | 0 | 0 | 0 |
| wrong verdict | 2 | 0 | 0 | 0 |
| timeout (3600 s) | 0 | 1 | 0 | 0 |
| out of memory | 17 | 22 | 22 | 11 |
| skipped (series cut off) | 19 | 0 | 0 | 0 |
| **decided correctly** | **122** | **137** | **138** | **149** |
| total time | 31.1 h | 2.2 h | 1.0 h | 0.3 h |

"Decided correctly" counts QCEC's matching "probably" verdicts: its simulation checker never proves equivalence, so they are its counterpart of qcanopy's 2-random-state verdicts.

## Runtime, head to head

On the pairs both sides decided correctly. Speed-up = QCEC time / qcanopy time (> 1: qcanopy faster). QCEC time is loading + verify(); qcanopy time is the whole `qcanopy check` process.

| qcanopy | vs | pairs | qcanopy faster | median speed-up | geometric mean | qcanopy median | QCEC median |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU 1 thread | QCEC simulation checker | 114 | 92 (81%) | 3.62x | 8.30x | 68 ms | 268 ms |
| qcanopy CPU OpenMP | QCEC simulation checker | 114 | 101 (89%) | 7.13x | 16.08x | 36 ms | 268 ms |
| qcanopy CPU+GPU | QCEC simulation checker | 118 | 104 (88%) | 7.47x | 14.41x | 41 ms | 268 ms |

## qcanopy configurations, head to head

On the pairs both configurations decided correctly. Speed-up = time of the second / time of the first (> 1: the first is faster). "from 1 s": only pairs where the second took at least 1 s, where threads and the GPU have work to speed up.

| configuration | vs | pairs | faster on | median speed-up | geometric mean | from 1 s: pairs | from 1 s: geometric mean |
|---|---|---:|---:|---:|---:|---:|---:|
| qcanopy CPU OpenMP | qcanopy CPU 1 thread | 137 | 129 (94%) | 1.88x | 1.89x | 40 | 1.99x |
| qcanopy CPU+GPU | qcanopy CPU 1 thread | 137 | 118 (86%) | 1.93x | 2.25x | 40 | 4.19x |
| qcanopy CPU+GPU | qcanopy CPU OpenMP | 138 | 84 (61%) | 1.01x | 1.21x | 36 | 2.34x |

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
| 4 | 25 ms | 26 ms | 29 ms | 35 ms | 61 ms |
| 8 | 37 ms | 55 ms | 28 ms | 37 ms | 69 ms |
| 12 | 23 ms | 27 ms | 35 ms | 59 ms | 141 ms |
| 16 | 40 ms | 68 ms | 158 ms | 417 ms | 1.3 s |
| 20 | 307 ms | 572 ms | 1.2 s | 3.1 s | 10.5 s |
| 24 | 2.3 s | 4.6 s | 14.0 s | 45.3 s | 154 s |
| 28 | 53.9 s (2/4) | 128 s (2/4) | 397 s (2/4) | 20 min (2/4) | out of memory |
| 32 | 335 ms (2/4) | 343 ms (2/4) | 390 ms (2/4) | 586 ms (2/4) | 1.2 s (1/4) |

### qcanopy CPU OpenMP

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 15 ms | 16 ms | 21 ms | 41 ms |
| 8 | 18 ms | 22 ms | 34 ms | 22 ms | 42 ms |
| 12 | 15 ms | 15 ms | 19 ms | 28 ms | 63 ms |
| 16 | 21 ms | 27 ms | 46 ms | 108 ms | 302 ms |
| 20 | 135 ms | 217 ms | 483 ms | 1.3 s | 3.1 s |
| 24 | 1.6 s | 2.6 s | 6.5 s | 18.5 s | 62.1 s |
| 28 | 28.9 s (2/4) | 58.8 s (2/4) | 165 s (2/4) | 479 s (2/4) | 27 min (1/4) |
| 32 | 318 ms (2/4) | 327 ms (2/4) | 388 ms (2/4) | 546 ms (2/4) | 1.6 s (1/4) |

### qcanopy CPU+GPU

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 14 ms | 15 ms | 16 ms | 21 ms | 41 ms |
| 8 | 19 ms | 22 ms | 34 ms | 22 ms | 42 ms |
| 12 | 14 ms | 15 ms | 18 ms | 28 ms | 63 ms |
| 16 | 20 ms | 25 ms | 55 ms | 106 ms | 361 ms |
| 20 | 136 ms | 321 ms | 389 ms | 606 ms | 1.3 s |
| 24 | 1.7 s | 2.1 s | 2.2 s | 3.8 s | 10.2 s |
| 28 | 19.9 s | 20.9 s | 29.1 s | 53.2 s | 146 s |
| 32 | 517 ms (2/4) | 557 ms (2/4) | 643 ms (2/4) | 786 ms (2/4) | 1.5 s (1/4) |

## Speed-up over QCEC per point

Median of QCEC time / qcanopy time over the point's pairs both decided (> 1: qcanopy faster), against QCEC simulation checker. `–`: no pair both decided.

### qcanopy CPU 1 thread

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 1.4x | 1.4x | 1.2x | 2.3x | 2.6x |
| 8 | 0.96x | 0.78x | 3x | 6.6x | 9.2x |
| 12 | 1.6x | 8x | 27x | 70x | 94x |
| 16 | 1x | 13x | 288x | 417x | 431x |
| 20 | 0.1x | 18x | 1,336x | 2,346x | 2,405x |
| 24 | 0.011x | 0.72x | – | – | – |
| 28 | 0.00068x | 0.69x | – | – | – |
| 32 | 0.11x | 531x | – | – | – |

### qcanopy CPU OpenMP

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.5x | 2.4x | 2.2x | 4.1x | 3.8x |
| 8 | 1.9x | 2x | 2.4x | 11x | 15x |
| 12 | 2.5x | 14x | 49x | 151x | 207x |
| 16 | 1.9x | 32x | 963x | 1,510x | 1,850x |
| 20 | 0.24x | 40x | 2,661x | 4,857x | 6,907x |
| 24 | 0.02x | 1.4x | – | – | – |
| 28 | 0.0013x | 1.5x | – | – | – |
| 32 | 0.12x | 559x | – | – | – |

### qcanopy CPU+GPU

| qubits | 100 gates | 300 gates | 1,000 gates | 3,000 gates | 10,000 gates |
|---:|---:|---:|---:|---:|---:|
| 4 | 2.5x | 2.5x | 2.2x | 4x | 3.8x |
| 8 | 1.8x | 2x | 2.5x | 11x | 15x |
| 12 | 2.5x | 14x | 54x | 153x | 203x |
| 16 | 2.1x | 37x | 766x | 1,517x | 1,442x |
| 20 | 0.23x | 24x | 3,052x | 9,487x | 15,636x |
| 24 | 0.019x | 2.1x | – | – | – |
| 28 | 0.002x | 7.5x | – | – | – |
| 32 | 0.071x | 353x | – | – | – |
