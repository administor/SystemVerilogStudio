---
description: Build and verify the frozen release exe, four-evidence gate and AXI4 release self-test
argument-hint: [--build] [--project PATH]
---
Use the `svstudio-release` skill.

任务：完成一次发布交付验证（$ARGUMENTS）。

步骤：
1. 如需重建：用 `.pyinstaller-tmp` 作为 TMP/TEMP 运行 PyInstaller `studio.spec`，
   复制到 `dist/SystemVerilogStudio.exe`，验证 `--version`。
2. 运行 `python scripts/verify_delivery.py --out deliverables/software-company/<today>`
   确认五项全 PASS。
3. 运行 `python scripts/release_selftest.py --project <path-to-your-axi4-verification-project>`
   确认 19/19 PASS，并运行 `dist/SystemVerilogStudio.exe --selftest` 确认 ALL GREEN。
4. 清理临时文件（`scripts/clean_temp.py --execute`，保留 deliverables/ 与 dist exe），
   检查 `git status`。
5. 汇报所有验证结果与产物路径；只有我明确要求时才 commit/push。
