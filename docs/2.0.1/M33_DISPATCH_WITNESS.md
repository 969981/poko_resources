# M33 — Class registration and dynamic dispatch witness
M32 accepted CI 46111654433. Actual artifact contains three class-cell reads each, all in BB8558/BE19B4, one table-cell read each. Both initializers install the vptr via table-cell value +0x10, and both tail-call 1FDC1E0 (two sites each). These are registration paths, not gameplay icon selectors. M33 reads the exact original initialized data pointers, validates installed vptr, enumerates direct branches to the shared target and exports a bounded disassembly window. M32's zero count/stride co-occurrences were from a narrow literal scan, not proof of absence of a loader.

Item wrapper: 2F238 BLR X8 (slot +38, W1=0); 2F23C returns V2 candidate in X0; 2F258 BR X2 (slot +30, W1=original ID). Inline loops A/B have independently verified matching call patterns; the return object +8 record pointer is sampled before classification. No function name or runtime ID assigned without witness. Probe only samples selected IDs 6,101,302,532,1291.

Run original static CI first, download runtime-probe-plan.json. On your own local GDB-connected guest, verify process build and actual base independently. Hardware breakpoints are target-dependent; may stop or affect timing; no game data writes. Use separate captures:
```
source Scripts/gdb/m33_dispatch_witness.py
pokopia-m33-start 0xACTUAL_BASE /path/runtime-probe-plan.json wrapper wrapper.jsonl 30000
continue
pokopia-m33-stop
pokopia-m33-start 0xACTUAL_BASE /path/runtime-probe-plan.json loop_b loop-b.jsonl 30000
continue
pokopia-m33-stop
```
Open inventory/crafting normally while sampling; labels are not official UI evidence. Existing file output is refused. On the original source checkout:
```
python -m Scripts.resources.m33_dispatch_witness --trace loop-b.jsonl --out build/m33-runtime
```
Validator rechecks original opcode and 128-byte target code against NSO text, verifies target register equals observed vtable slot, groups same-thread observations and compares linked return pointer with original complete 68-byte record. Pointer-base clusters are candidate backing storage only, not proof of file loader. Hardware probe not executed in CI; CI validates static plan and Python syntax. Do not publish runtime traces with process memory outside intended evidence. No changes to accepted ResourceHub database or resource baseline.
