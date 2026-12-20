# SVStudio Performance Benchmark

- **Generated lines:** 1,031,565
- **Files:** 50
- **Parser backend:** treesitter
- **Machine:** win32
- **Date (UTC):** 2026-07-22T13:31:26Z

| Stage | Files | Lines | Seconds | ms/kLOC | SLA ms/kLOC | Status |
|---|---|---|---|---|---|---|
| parse | 50 | 1,031,565 | 20.3458 | 19.723 | 25.0 | PASS |
| metrics(list_definitions) | 50 | 1,031,565 | 47.8566 | 46.392 | 50.0 | PASS |
| index(SymbolIndex) | 50 | 1,031,565 | 54.9787 | 53.296 | 70.0 | PASS |
| search(cross-file grep) | 50 | 1,031,565 | 0.0198 | 0.019 | 0.5 | PASS |

All SLA targets met.
