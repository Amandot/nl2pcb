# NL2PCB Reference Circuits Validation Summary

**Baseline Definition:** Random placement (100 samples, mean)

| Topology | NLU (s) | Schem (s) | Opt (s) | Baseline EMI → Opt EMI | Baseline HPWL → Opt HPWL | Baseline Area → Opt Area | Routing | `kicad-cli` DRC | Geom Overlap / Bound |
|---|---:|---:|---:|---|---|---|----|---|---|
| `buck` | 4.583 | 0.001 | 2.809 | 72.79 → 43.64 (analytical_fallback) | 216.57mm → 81.69mm | 807.45mm² → 264.48mm² | unavailable | unavailable | 0.0 / 0.0 |
| `boost` | 0.582 | 0.0 | 1.043 | 71.35 → 44.85 (analytical_fallback) | 194.32mm → 73.34mm | 800.58mm² → 276.52mm² | unavailable | unavailable | 0.0 / 0.0 |
| `ldo` | 0.52 | 0.0 | 1.266 | 47.14 → 35.64 (analytical_fallback) | 133.83mm → 62.6mm | 529.67mm² → 192.4mm² | unavailable | unavailable | 0.0 / 0.0 |
| `opamp_filter` | 0.511 | 0.0 | 1.664 | 63.71 → 44.03 (analytical_fallback) | 207.87mm → 106.95mm | 654.16mm² → 223.5mm² | unavailable | unavailable | 0.0 / 0.0 |
| `mcu_board` | 0.598 | 0.0 | 2.322 | 76.89 → 48.19 (analytical_fallback) | 334.7mm → 118.26mm | 1018.0mm² → 347.36mm² | unavailable | unavailable | 0.0 / 0.0 |
