# M32 — Runtime consumer provenance (2.0.1)

Accepted Hub database: [CI 46111183591](https://github.com/969981/PokemonResourceHub/actions/runs/46111183591), 629/629 source OIDs have PNG paths, 307/378 reference portraits have PNGs.

## StaticScreenLayoutTextures

M31.1 proves generic enumerator main+0x1FE4FA0 dispatches +0x18 at 0x1FE4FDC, class property handlers DD1B48 and CE854C. M31 bounded tables 33135C8 / 32F0EE0 are not complete vtables; no direct B/BL to 23 surveyed targets was found. M31.5 proves 628 source->wrapper->G1T/TEXINFO chains, not gameplay selection. M32 scans original class global/table addresses and candidate references, exact direct branch edges, and broader consumer windows. A nonadjacent ADRP use is a candidate, not register liveness proof. Existing GDB M30 read-only witness captures property enumeration only; runtime icon selection still needs a trace of a real game entity through lookup to source OID.

## 00983 item table

Verified source 4600*68 + 64 bytes, name index +0x22. M12 confirms +0x30 indirect dispatch then returned pointer +8 then field +0x26 at E5AA60/10289F4; +0x39 at 1028A38, +0x3A at ABBB64/ABBBD4. M20 wrapper 2F1F0 uses registry global 35618F0, candidate slot C7, virtual +0x38 and +0x30, but the class and actual table provenance remain unbound. M22 proved the separate descriptor index 983 belongs to OpenSSL NID md_gost12_512; exclude it from LINKDATA evidence. M32 adds exact source record witnesses (IDs 6,101,302,532,1291), expanded windows and literal count/stride co-occurrence candidates. M23 GDB capture already records dynamic V1/V2 targets and returned record bytes; use controlled offline runs to compare complete 68-byte records and original code, not only field values. No real guest runtime access in GitHub Actions. No official material enum inferred from 48 raw group-16 entries or 50 reference materials.

CI outputs reports only; no raw NSO or game images uploaded. The accepted resource branch and Hub database are unchanged.
