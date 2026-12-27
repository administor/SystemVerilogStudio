---
description: 重建冻结 exe、执行五证交付闸门并确保 GitHub CI all-checks 全绿
argument-hint: [--build] [--tag vX.Y.Z]
---
使用 `systemverilog-studio` skill。

任务：完成一次发布交付验证（$ARGUMENTS）。

步骤：
1. 改代码后必须重建 exe：`TMP="$PWD/.pyinstaller-tmp" TEMP="$PWD/.pyinstaller-tmp" python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --distpath packaging/pyinstaller/out`，复制到 `dist/SystemVerilogStudio.exe`，验 `--version` / `--doctor`。
2. `python scripts/verify_delivery.py --out deliverables/software-company/<YYYY-MM-DD>`：五证（standalone/tests/selftest/VCD waveform/log）全 PASS。
3. `make e2e` 与 `python -m svstudio.selftest` 复验真 UVM 链路；`python scripts/clean_temp.py --execute` 清临时产物（保留 deliverables/dist/.git/thirdparty）。
4. 英文 commit message，`Simon <1470240938@qq.com>`；推送后查 GitHub Actions `all-checks`（12 必需 job 全 success，无 "Some checks were not successful"）。
5. 打 `v*` tag 触发三平台 `build-exe`/`build-vsix` + `release`。
