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
| Verilator 5.030（核心仿真器） | [verilator/verilator](https://github.com/verilator/verilator) | LGPL-3.0 / Artistic-2.0 | `svstudio/tools/win/verilator_bin.exe` + `include/`；含本地补丁，详见下文 §4 与 `svstudio/tools/win/NOTICE.txt` |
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
4. 若您发现任何标注遗漏或许可冲突，请通过邮箱 1470240938@qq.com 联系，我们将及时更正。

---

## 4. 核心仿真器 Verilator：版本与本地改造

本项目默认仿真器为 **Verilator 5.030**（发布标签 `v5.030`，构建日期 2024-10-27），
版权归 Wilson Snyder 及 Verilator 贡献者，许可为 **LGPL-3.0 或 Artistic-2.0**（双许可）。
二进制内置于 `svstudio/tools/win/verilator_bin.exe`（Cygwin 构建），以**独立子进程**方式调用，
不静态链接进本项目。原始源码见 https://github.com/verilator/verilator 。

### 为什么需要改造
上游 Verilator 对若干 SystemVerilog / UVM 常用语法报 `BBUNSUP`（unsupported）而中止 elaboration，
导致真实 UVM 测试平台跑不起来。本项目在 5.030 源码上打了 **5 个补丁**，让这些语法能 elaboration：
补丁以统一 diff 形式保存在 `svstudio/thirdparty/verilator/patches/`（0001–0005），可复现。

| # | 补丁 | 解决的问题 | 涉及文件 |
|---|------|-----------|----------|
| 0001 | `svstudio-fork-version` | 版本号标识为本项目 fork | 版本宏 |
| 0002 | `modport-clocking` | modport 重导出 clocking block（IEEE 1800-2017 §25.7）原先 BBUNSUP | `V3AstNodeOther.h`、`verilog.y`、`V3AstNodes.cpp` |
| 0003 | `default-disable-iff` | 模块级 `default disable iff (expr);`（§16.15）原先 BBUNSUP | `V3AstNodeOther.h`、`verilog.y`、`V3Width.cpp`、`V3AssertPre.cpp` |
| 0004 | `covergroup-stub-lowering` | `covergroup` 降级为惰性 stub 类（§19），使代码能 elaboration；**覆盖率恒为 0** | `verilog.y`、`V3LinkParse.cpp` |
| 0005 | `sformatf-concatenated-format` | `$sformatf({"a","b"}, ...)` 拼接格式串：原先当数字参数打印，输出错误 | `V3LinkResolve.cpp` |

### 语义与合规注意
- **补丁 0004 改变语义**：`covergroup` 仅保证能编译运行，覆盖率统计恒为 0，
  **不可用于 sign-off**（功能覆盖率验收）。
- 仍不支持：格式串存于变量再传给 `$sformatf`（`string f = {...}; $sformatf(f, x)`）。
- UVM 侧另有一套适配补丁（`svstudio/selftest/fixtures/*/uvm_compat/PATCHES.md`，16 改 + 2 增），
  用于让 Accellera UVM 在 Verilator 上 elaboration；二者配合才能跑通真实 UVM 用例。
- 完整改造细节见 `svstudio/tools/win/NOTICE.txt`；补丁账本见 `svstudio/thirdparty/verilator/patches/`。

### 配套工具
- **z3 4.13.0**（MIT）：Verilator 把受约束随机化委托给外部 SMT 求解器，缺失时仿真会静默挂起，
  故内置 `svstudio/vendor/z3/z3.exe`，以独立子进程调用。
