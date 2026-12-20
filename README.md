# EDA-Flip

> **一句话定义**：从嘉立创EDA 原理图与器件手册，到鸿蒙/Linux 可编译固件的可验证自动生成管线。
>
> 参赛话题：`#嘉立创EDA AI生态热身赛`（AI Agent 赛道）

## 场景与痛点

面向嵌入式开发中"原理图 → 可运行固件"的人工转译环节。工程师拿到一块新板后，需要手工阅读原理图网络表与器件数据手册，逐脚录入引脚复用（pinmux/外设使能）配置，编写板级支持包（BSP）、初始化外设并驱动上层业务代码；当目标是鸿蒙（HarmonyOS Connect / OpenHarmony）或 Linux 平台时，还需手工适配平台框架与组件，跨平台迁移时重新核对引脚用例与时钟差异。该环节重复劳动多、易错（引脚张冠李戴、时钟树漂移往往到上板才暴露）、换型迁移成本高，是嵌入式产品迭代的主要效率瓶颈。

## 核心功能

直接解析嘉立创 EDA 原理图网络连接与器件手册，不依赖人工手录，端到端生成两类平台固件：**鸿蒙**（HarmonyOS Connect / OpenHarmony 生态 MCU）与 **Linux**（STM32MP1 级 Cortex-A SoC），包含：

1. **自动引脚复用配置**：由网络表 + 器件手册推导 pinmux / 外设使能参数；
2. **板级支持包（BSP）与平台适配层**：按目标平台框架生成初始化与移植层代码；
3. **外设驱动骨架与业务固件骨架**：核心外设固定集（LED / UART / GPIO / I²C / SPI / ADC）；
4. **可编译、可在板运行的固件**：打通自动编译与静态检查闭环。

主控或外设跨平台换型后，自动追踪并输出受影响范围（时钟树、DMA/中断分配、RTOS 任务时序差异），生成迁移后的固件，通过自动化测试验证硬实时响应、故障自恢复与总线抗干扰。

**差异点**：现有工具止步于"生成引脚配置表/模板"，本作品把它前移为"解析原理图 + 器件手册 → 直接生成可编译固件"，并追加跨平台迁移影响追踪与闭环验证。

## 技术架构

```
.eprj3 原理图 ─┐
              ├─► 解析层 ─► 网络表 + 器件清单 + 引脚映射
器件手册片段 ──┘        │
                       ▼
              模型生成层（引脚配置 / BSP / 驱动模板填充）
                       ▼
              编译闭环（自动编译 + 静态检查）─► 固件产物
                       ▼
              换型追踪 ─► 迁移影响清单 + 增量改写
```

- **解析层**：离线解析 .eprj3（可解压的 JSON 源码格式），不依赖实时 EDA 在线；
- **生成层**：模型调用点集中于模板填充（模板）负责参数注入与异常分支；
- **接入层**：嘉立创 EDA CLI API（在线桥接端口 49620，降级为交互预览/调试模式）。

## 目标验收表

| # | 验收项 | 输入 | 预期输出 | 验证方式 |
|---|---|---|---|---|
| 1 | 原理图解析 | 真实 .eprj3 原理图 | 网络表 + 器件清单 + 引脚映射 | 与人工核对一致 |
| 2 | 鸿蒙固件生成 | LED 呼吸灯板原理图 | 可编译 HarmonyOS Connect 固件，LED 按亮度曲线呼吸 | 编译通过 + 板载演示 |
| 3 | Linux 固件生成 | 同上（STM32MP1） | 可编译 Linux BSP + 驱动，固件运行 | 编译通过 + 板载演示 |
| 4 | 换型影响追踪 | 换外设型号/晶振 | 时钟树/中断差异清单 + 迁移后代码 | 清单与实测比对 |
| 5 | 编译与静态检查闭环 | 任意生成产物 | 0 错误静态检查报告 + 通过编译 | CI 自动执行 |

## 安装与运行

解析器（纯 Python 3，无第三方依赖）：

```bash
# 解析指定页（页名 = 文件名，如 POWER）
python3 core/parser/parse_eprj3.py <path-to-*.eprj3-folder> --page POWER -o netlist.json

# 解析全部页
python3 core/parser/parse_eprj3.py <path-to-*.eprj3-folder> -o netlist.json
```

输入为嘉立创 EDA 专业版导出/另存的 `.eprj3` folder 工程（离线解析，无需打开 EDA）：
清单 JSON + `sch/<图>/<页>.esch2`（元件/引脚/导线）+ `pcb/PCB.epcb2`（PAD_NET 焊盘↔网络）。

## 测试案例

**案例 1（前半）· 原理图解析**：

```bash
python3 tests/test_parser_power.py <path-to-*.eprj3-folder>
```

预期输出：`OK: POWER 页 58 元件, 16 网络, GND 10 引脚`（样例工程：立创·泰山派RK3566，29 页全工程 984 元件 / 136 网络）。

**案例 1（后半）· 板级全景 + 引脚复用**：

```bash
python3 core/parser/render_panorama.py <path-to-*.eprj3-folder> -o panorama.html
python3 skills/pinmux-gen/scripts/gen_pinmux.py <path-to-*.eprj3-folder> -o pinmux.json
```

预期：全景图 RK3566 居中 + 外围真型号（RK809-5/AP6212/SDINBDG4-8G…）；pinmux 16 个接口实例（I²C0→TCS4525、eMMC→SDINBDG4-8G、SDMMC1→AP6212…）。

**案例 2 · 驱动骨架（drv-gen）**：

```bash
python3 skills/drv-gen/scripts/gen_bsp.py pinmux.json -o bsp/
```

预期：`bsp/dts_snippets.dtsi`（pinctrl 节点结构确定，引脚号 TODO 占位）+ `bsp/driver_skeletons.c`（16 个驱动骨架）。

**案例 3 · 多系统自主适配（agent，实测）**：

Web 选择目标系统为 OpenHarmony 后启动 agent，实测（deepseek-flash）自主生成
26 个文件的完整 OH 板级目录树（样例存档 `samples/taishan-openharmony/`）：

- `device/board/taishanpi/rk3566/drivers/` — 16 个 HDF 驱动，按真实器件命名
  （hdf_i2c_tcs4525_pmic.c、hdf_mmc_emmc_sdinbdg4.c、hdf_sdio_ap6212_wifi.c…）
- `kernel/dts/rk3566_taishanpi_pinctrl.dtsi` — pinctrl 片段（引脚号 TODO 诚实占位）
- `hdf_config/khdf/config/*.hcs` — HCS 平台配置（基址/中断 TODO）
- `bundle.json` / `BUILD.gn` — OH 构建配置

即 Linux 深挖 + 其它系统 agent 自主适配的设计得到实测验证。

**案例 4 · 多模型验证（自动报告）**：

```bash
cp tests/models.example.json tests/models.json   # 填入各厂商 url/key/model
python3 tests/multi_model_validation.py <path-to-*.eprj3-folder>
```

预期：`tests/multi-model-report.md` 自动生成（同一作品版本 + 同一测试样例
逐厂商实测，判定通过标准：exit 0 且产物含 netlist.json 与 pinmux.json）。
实测记录：DeepSeek（deepseek-flash）通过，9.0s。
演示视频分镜见 `docs/演示脚本.md`。

**案例 5 · BSP 适配助手端到端（真驱动 + 固件编译，实测）**：

Web 选择 Linux + 填内核源码树路径（主线 Linux v6.12），agent 自主完成：
把真实驱动代码（drivers/misc/taishanpi-board.c）与板级设备树
（arch/arm64/boot/dts/rockchip/rk3566-taishanpi-bsp.dts）写进源码树，
用 aarch64 交叉工具链编译出 **Image（ARM64）/ dtb / 驱动模块 .ko**。
证据归档 `samples/taishanpi-bsp-run/`（代码 + kernel-changes.patch +
固件 manifest + sha256）。详见该目录 firmware-manifest.md。

**Web 演示**（clone 即用，零依赖）：

```bash
python3 web/server.py
# 浏览器打开 http://127.0.0.1:8787
# ① 板级全景 ② 引脚复用配置 ③ Agent+skill（自主解析出拓扑）
```

**Agent 模式模型配置**：web 的 agent 端点默认走 DeepSeek（`PI_PROVIDER`/`PI_MODEL`
环境变量可换）；pi 宿主模型凭证配置见 `~/.pi/agent/models.json`
（OpenAI 兼容端点：`baseUrl` + `apiKey` + `models[].id`）。实测通过：
DeepSeek-flash 自主加载 sch2netlist skill → 解析 .eprj3 → 生成拓扑图 → 如实汇报。

## 开发记录

| 日期 | 里程碑 | 提交记录 |
|---|---|---|
| 2026-12-14 | 立项落地：仓库初始化、README 发布 | 首次提交 |

---
本项目为 **嘉立创EDA AI驱动硬件开发工具生态热身赛** 参赛作品（AI Agent 赛道），以嘉立创 EDA CLI 与 .eprj3 工程文件为起点。
