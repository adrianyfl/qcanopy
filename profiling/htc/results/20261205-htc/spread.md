# HTC jobs: how much the repeats vary

Relative spread = (slowest − fastest) / median repeat, over pairs decided correctly in every repeat. "Outcome differs": pairs whose repeats didn't all end the same way (e.g. a timeout in one repeat).

## structured

| system | pairs with ≥ 2 repeats | outcome differs | decided in every repeat | median relative spread | 90th percentile |
|---|---:|---:|---:|---:|---:|
| QCEC default | 1134 | 15 | 902 | 28.1% | 107.2% |
| QCEC no-ZX | 1134 | 11 | 886 | 29.1% | 107.6% |
| qcanopy CPU 1 thread | 1134 | 10 | 636 | 26.4% | 144.3% |
| qcanopy CPU OpenMP | 1134 | 9 | 648 | 34.9% | 112.6% |
| qcanopy CPU+GPU | 1134 | 0 | 670 | 9.7% | 29.6% |

## gate-scaling

| system | pairs with ≥ 2 repeats | outcome differs | decided in every repeat | median relative spread | 90th percentile |
|---|---:|---:|---:|---:|---:|
| QCEC default | 0 | 0 | – | – | – |
| QCEC simulation checker | 0 | 0 | – | – | – |
| qcanopy CPU 1 thread | 0 | 0 | – | – | – |
| qcanopy CPU OpenMP | 0 | 0 | – | – | – |
| qcanopy CPU+GPU | 160 | 0 | 149 | 4.6% | 16.3% |

