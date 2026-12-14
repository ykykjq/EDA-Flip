---
name: sch2netlist
description: Parse a JLCEDA Pro .eprj3 project into a netlist and render its network topology. Use when the user gives an .eprj3 folder/project and wants its components, nets, or topology visualization.
---

# sch2netlist — 原理图解析 → 网表 + 拓扑图

## 输入

- 用户给一个 `.eprj3` 工程目录（folder 式：清单 JSON + `sch/<图>/<页>.esch2` + `pcb/PCB.epcb2`），
  或者一个具体页名；工程也可来自网页上传的 zip（含 `.epru` 时按发布格式解包）。
- 目标：输出该工程（或指定页）的 **网表 JSON** 与 **拓扑图**。

## 步骤

1. **定位工程**：确认传入路径是含 `*.eprj3` 清单的目录。
   若用户只给了工程名，在常见位置搜索：
   `~/Documents/LCEDA-Pro/projects/`、`./workspace/`、`./`（当前目录）。

2. **调解析器**（确定性核，脚本在本 skill 的 `scripts/` 下，
   相对于 skill 目录运行；工程绝对路径作为参数）：

   ```bash
   python3 <skill-dir>/scripts/parse_eprj3.py <工程目录> --page <页名> -o netlist.json
   # 不指定 --page 则解析全部页
   ```

   退出码非 0 或输出 `parsed: 0 components` → 停止，向用户报告错误，
   不要自行猜数据。

3. **校验网表**（结构契约）：
   `netlist.json = {project, pages:[{page, components, nets:{网络名:[{comp,pad}]}}], totals}`。
   检查 `components > 0` 且 GND 网络存在。

4. **产出拓扑图**：读 `netlist.json`，按网络聚合
   （`网络 → 元件列表`），生成 HTML/SVG 拓扑可视化：
   - 每个网络一条记录：网络名 + 引脚数 + 元件清单；
   - 按引脚数降序排列；
   - 写到 `<工程名>_topology.html`，并向用户报告路径。
   - 渲染代码参考 `web/render_topology.js` 的聚合逻辑（同样的算法）。

5. **汇报**：页数、元件数、网络数、GND 等关键网络的引脚数，
   拓扑图文件路径。

## 约束

- 只读工程文件，不修改它；
- 解析失败必须显式报错，禁止编造网络；
- 大型工程（>1000 元件）可先只解析前几页 + 汇报总数；
- 网络名形如 `$19N6497` 的是自动网络名，如实保留。
