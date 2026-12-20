# EDA-Flip 使用指南

一个 `.eprj3` 工程 → 板级全景 / 引脚复用 / Linux 驱动骨架。

## 方式一：Web 界面（clone 即用，零依赖）

```bash
git clone <repo> && cd EDA-Flip
python3 web/server.py          # 默认 http://127.0.0.1:8787
```

浏览器填 `.eprj3` 工程目录路径，三个按钮：

| 按钮 | 产出 |
|---|---|
| ① 板级全景图 | RK3566 居中 + 外围真型号 + 接口实例（I²C0 等）SVG |
| ② 引脚复用配置 | 接口实例表：总线/信号/外设器件（I²C0→TCS4525、eMMC→SDINBDG4-8G…） |
| ③ Agent + skill | pi agent 自主执行 sch2netlist skill，出网表+拓扑图+日志 |

**输入**：嘉立创 EDA 专业版导出的 `.eprj3` 文件夹工程
（EDA 里：文件 → 另存为 → 本地工程文件夹格式，离线模式）。

## 方式二：命令行（确定性核，无需任何 Agent 宿主）

```bash
P=<path-to-*.eprj3-folder>

# ① 解析 → 网表（全工程或指定页）
python3 core/parser/parse_eprj3.py "$P" --page POWER -o netlist.json

# ② 板级全景图（主芯片 + 外围真型号 + 接口实例）
python3 core/parser/render_panorama.py "$P" -o panorama.html

# ③ 引脚复用配置 → pinmux.json
python3 skills/pinmux-gen/scripts/gen_pinmux.py "$P" -o pinmux.json

# ④ Linux BSP 骨架（设备树片段 + 驱动骨架，引脚号 TODO 待手册填充）
python3 skills/drv-gen/scripts/gen_bsp.py pinmux.json -o bsp/
```

## 方式三：Agent 宿主（自主执行，适合"一句话需求"）

### pi-coding-agent

```bash
# 1. skills 就位（工作目录放 .agents/skills 符号链接指向仓库 skills/）
mkdir -p work/.agents && ln -s <repo>/skills work/.agents/skills

# 2. 模型配置（首次）：编辑 ~/.pi/agent/models.json
#    OpenAI 兼容端点：baseUrl + apiKey + models[].id

# 3. 对话式使用
pi -p --provider deepseek --model deepseek-flash \
  "对工程 $P 做解析，生成板级全景图和引脚复用配置，产出驱动骨架"
```

### Claude Code / 其他 Agent Skills 宿主

本仓库 `skills/` 即标准 Agent Skills 格式，Claude Code 会自动发现，
直接在对话中让 agent 用 sch2netlist / pinmux-gen / drv-gen skill 即可。

## 标准工作流

```
.eprj3 → sch2netlist（解析）→ pinmux-gen（接口实例）
       → drv-gen（Linux BSP/驱动骨架）→ flash-via-relay（可选刷机）
```

## 刷机闭环（flash-via-relay）

自动探测 relay 刷机工具（VID 0x1209/PID 0x5821）：
- 检测到 → 自主控制继电器进入刷机模式并刷写；
- 未检测到 → 生成刷机操作说明，提示手动刷机（不报错）。

## 常见问题

- **解析失败**：确认路径是含 `*.eprj3` 清单 + `sch/` + `pcb/` 的目录；
- **全景图缺外设**：外设需有器件型号（器件库 META.title），无源件已滤除；
- **引脚号是 TODO**：需对照器件手册 pinmux 表填充（工具不给手册数据不编造）；
- **agent 无响应**：检查宿主模型凭证（pi：`~/.pi/agent/models.json`）。
