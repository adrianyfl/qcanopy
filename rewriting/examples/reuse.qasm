OPENQASM 3.0;
include "stdgates.inc";
qubit[4] q;
gphase(0.2);
// Two identical A blocks followed by different local continuations.
// A on q[0], q[1]
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
h q[0]; cx q[0],q[1]; t q[1]; cz q[0],q[1];
x q[0];
// A on q[2], q[3]
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
h q[2]; cx q[2],q[3]; t q[3]; cz q[2],q[3];
y q[2];
// Restore this final output permutation after SWAP-free execution.
swap q[0],q[3];
