# Testbench results

One directory per published run of [`run.sh`](../run.sh). Each holds `report.md` (generated
tables), the CSVs, `env.txt`, the logs, and, if written, a `README.md` that explains the
results.

| Run | Machine | Summary |
|---|---|---|
| [`Adrian-20261129-025433`](Adrian-20261129-025433/README.md) | Ryzen 7 9700X + RTX 4070 (Docker/WSL2) | All candidate defaults correct on all 56 pairs. Suggests tol 1e-9, 2 Haar states (no product/basis), Choi for ≤ 8 qubits on the GPU, and the rewriter only for slow (~18+ qubit CPU) checks: ~3× faster than today on the CPU, ~15× on the GPU |
