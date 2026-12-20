# 第三方组件与引用声明 / Third-Party Notices

SystemVerilogStudio（版权所有 © 2026 Simon，All Rights Reserved By Simon）在实现过程中
引用、借鉴或内置了若干第三方开源仓库/组件。本协议**仅覆盖本项目自有代码**；下列第三方
组件各自遵守其原始许可协议，本项目的非商用限制不延伸适用于它们。我们尊重其版权与许可，
并在此明确标注来源，避免侵权。

> 本项目由 AI 辅助开发，目前仍处于开发中（开发未完成）。

---

## 1. 内置（vendored）组件

| 组件 | 来源仓库 | 许可 | 说明 / 位置 |
|------|----------|------|-------------|
| UVM 1.1d / 1.2 | Accellera / IEEE（verilog_src/uvm） | Apache-2.0 | `svstudio/vendor/uvm/`，见各目录 `LICENSE.txt` / `NOTICE.txt` |
| UVM 兼容层（uvm_compat） | [10x-Engineers/uvm-verilator](https://github.com/10x-Engineers/uvm-verilator.git) | 见原仓库许可 | `svstudio/selftest/fixtures/*/uvm_compat/`，保留原始 LICENSE/NOTICE |
| Verilator include 头 / 运行库 | [verilator/verilator](https://github.com/verilator/verilator) | LGPL-3.0 | `svstudio/tools/win/include/`、`verilator_bin.exe`，见 `svstudio/tools/win/NOTICE.txt` |
| GTKWave FST 库 | GTKWave（fstapi/lz4/fastlz） | GPL / BSD / MIT | `svstudio/tools/win/include/gtkwave/`，第三方子进程使用，不静态链接 |
| z3 SMT 求解器 | [Z3Prover/z3](https://github.com/Z3Prover/z3) | MIT | `svstudio/vendor/z3/z3.exe`，独立子进程调用 |
| Monaco Editor | [microsoft/monaco-editor](https://github.com/microsoft/monaco-editor) | MIT | `svstudio/web/vendor/monaco-vs/` |
| vis-network | [visjs/vis-network](https://github.com/visjs/vis-network) | MIT | `svstudio/web/vendor/vis-network.min.js`，文件头保留原许可 |
| Codicons | [microsoft/vscode](https://github.com/microsoft/vscode) | MIT | `svstudio/web/vendor/codicons/`，文件头保留原许可 |
| lz4 / fastlz | [lz4/lz4](https://github.com/lz4/lz4) | BSD-2 / MIT | `svstudio/tools/win/include/gtkwave/` |

---

## 2. 仅作参考 / 外部依赖（未内联其源码）

| 项目 | 来源仓库 | 许可 | 用途 |
|------|----------|------|------|
| slang | [MikePopoloski/slang](https://github.com/MikePopoloski/slang) | MIT | 语义后端设计参考；可选 `pyslang` 依赖，非内置 |
| Vide | [pascal-lab/vide](https://github.com/pascal-lab/vide) | 见原仓库 | 自动重构架构参考 |
| verible | [chipsalliance/verible](https://github.com/chipsalliance/verible) | Apache-2.0 | `verible-verilog-format` 作为外部格式化/ lint 工具调用 |
| tree-sitter / tree-sitter-systemverilog | tree-sitter 社区 | MIT | Python 解析依赖 |
| pygls | openlawlibrary/pygls | Apache-2.0 | LSP 服务依赖 |
| PyInstaller / pywebview | 各自社区 | GPL-2.0-with-exception / BSD | 打包与原生窗口依赖 |
| antmicro tuttest | [antmicro/tuttest](https://github.com/antmicro/tuttest) | 见原仓库 | 测试夹具来源（保留原 LICENSE） |
| UART UVM 示例 | [Yashas2801/UART-Verification-using-UVM](https://github.com/Yashas2801/UART-Verification-using-UVM) | 见原仓库 | 测试夹具来源 |

---

## 3. 许可证合规原则

1. **GPL/LGPL 组件**（Verilator、GTKWave 等）：仅以**独立子进程**方式调用，不静态链接、
   不内联进本项目的闭源发行物；本项目 IDE 本身不分发这些二进制的核心逻辑。
2. **保留声明**：所有第三方 vendored 文件均保留其原始 LICENSE / NOTICE 与文件头注释，
   未被统一文件头覆盖（统一文件头只应用于本项目自有源码）。
3. **测试夹具**：`svstudio/selftest/fixtures/` 下的 UVM 示例来自上述开源仓库，保留其原始许可。
4. 若您发现任何标注遗漏或许可冲突，请通过 QQ 1470240938 联系，我们将及时更正。
