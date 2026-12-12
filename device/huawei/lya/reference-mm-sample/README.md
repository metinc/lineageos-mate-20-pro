# Read-only MMU reference measurement for Huawei 4.9

This temporary module targets reference kernel `8a541816a60a…`. Root can read
`/proc/lya_reference_mm` (`0400`) to obtain the current MM, table base,
software context and EL1 registers. The module performs no MMU writes. It
disables preemption during scalar capture and formats the values afterward.

The files here match byte for byte the set built and tested on November 10.
To repeat the test, copy them into the designated working directory.

```bash
mkdir -p work/kernel-ack-6.18/reference-mm-sample
cp device/huawei/lya/reference-mm-sample/{Makefile,*.c,*.h,*.py} \
  work/kernel-ack-6.18/reference-mm-sample/
python3 work/kernel-ack-6.18/reference-mm-sample/build.py
python3 work/kernel-ack-6.18/reference-mm-sample/test_sampler.py
```

The builder checks the reference image, configuration, compiler plugins,
import CRCs, signature and the integrity of the original sources and build
outputs. It uses separate copies of the generated build data and leaves
module loading to the runner. `run-device.py` records the historical device
run with the explicit boot ID and both partition hashes. Establish the
device identity again before a new run. The runner unloads the module in
the same root shell session, then checks Android and the partitions.

Four reader processes on CPU0/1 returned ASIDs `04f2/04f5/04f8/04fb`, each
matching TTBR1. TCR and SCTLR matched the ACK trial. The trial's ASIDs 2/4
were absent from the reference readings. The allocator can reuse addresses
across successive MM objects. Loading the module raised the persistent taint
from 512 to 4608 and logged two known Huawei loader diagnostics. The records
confirm successful sampling and unloading.

[Build and signature evidence](../../../../reports/kernel-ack-reference-mm-build.json),
[Host checks](../../../../reports/kernel-ack-reference-mm-host-tests.json),
[Independent review](../../../../reports/kernel-ack-reference-mm-review.json),
[Device measurement](../../../../reports/kernel-ack-reference-mm-runtime.json).
