# .eprj3 / .esch2 格式验证笔记（P1 技术验证结论）

> 验证环境：lceda-pro 4.1.128.eafc08c8（HALF_OFFLINE），样例工程 立创·泰山派RK3566（POWER 页，58 元件/99 引脚/36 导线）
> 验证日期：2026-12-14。结论以本机 `lceda-pro doc format` 输出为准（格式随版本漂移）。

## 文件布局（folder 格式工程）

```
<Project>.eprj3                     # JSON 清单：boards/schematics/sheets/pcbs 的 UUID 表
sch/<SchematicName>/<PageName>.esch2  # 原理图页源码（DOCHEAD 记录流，真实数据）
sch/<SchematicName>/<SchematicName>.ecfg
pcb/…  panel/…                       # PCB/面板同构
```

- `.eprj3` 清单字段：`profile.schematics.*.uuid`、`profile.sheets.*.uuid`（页定位链）、
  `default_sheet`、`config.defaultSheet`；
- 页文件由清单 UUID 直接定位，无需打开编辑器即可读取（离线解析成立）。

## .esch2 记录流格式

- 每行一条记录：`{"type":"<TYPE>","ticket":N,"id":"..."}||{"payload"}|`（管道分隔，顺序即文件顺序）；
- 记录类型常量：`DOCHEAD` / `META` / `TABLE` / `COMPONENT` / `ATTR` / `WIRE` / `LINE` / `PIN` /
  `PAD_NET` / `TEXT` / `RECT` 等；每条记录 jack 解析即可，无嵌套跨行结构。

## P1 解析层只需要 4 类记录

| 记录 | 内容 | 用途 |
|---|---|---|
| `COMPONENT` | 元件实例（attrs：DeviceName/Devices/SymbolName/Symbols/FootprintName/Footprints，均为逐键 JSON 字符串） | 器件清单 + 位号 |
| `ATTR` | 键值属性（位号、器件 uuid、网络名、引脚名……），`parentId` 挂父图元 | 属性/位号/网络名 |
| `PAD_NET` | 焊盘↔网络映射表：id 为键式数组串 `["PAD_NET", 元件id, 焊盘号, 局部id]`，载荷 `padNet`/`padLen`/`propagationDelay` | **网表核心**：元件焊盘→网络 |
| `WIRE`+`LINE` | 导线组：group id + 成员 LINE（lineGroup 指向组），组级 ATTR 挂网络名 | 网络连通（WIRE/LINE 可选，netlist 主要靠 PAD_NET） |

## 关键结论

1. **网表直接从 PAD_NET + ATTR 读**，不需要从导线几何还原连通性（在线 Canvas API 踩过的坑在文件层不存在）；
2. 生成端注意【联动增删】：COMPONENT 与 ATTR、PAD_NET 同生命周期（写盘必须成组）；
3. 坐标系：eprj3 本地文件 Y 轴向上（`yAxisDirection:"up"`，笛卡尔），与 Canvas API 的屏幕系（Y 向下）互为相反数——跨层换算时注意；
4. 解析流程：清单 → 页 .esch2 → 按 type 过滤 4 类记录 → 重组 (元件, 引脚, 网络) 三元组 → 器件手册匹配（外部输入）。

## 本地打包格式 .epro2（用户"另存为"得到的实际格式，2026-12-14 验证）

云端工程另存到本地 → 得到 `<名>.epro2`（**Zip 包**，非 folder 式 .eprj3）：

```
ProPrj_<名>_<日期>.epro2  (zip)
├── <名>.epru          # 全工程 DOCHEAD 记录流（17.7 万行，内含全部文档）
├── project2.json      # 工程元数据
└── IMAGE/…           # 文档图片
```

- `.epru` 记录流按 DOCHEAD 分文档：29×`SCH_PAGE` + FOOTPRINT×549 + SYMBOL×299 +
  DEVICE×295 + PCB×1 等，**原理图数据完整在内**；
- 网表直接躺在文件里：`PAD_NET` 2360 条，id 为键式数组 `["PAD_NET",<元件id>,<焊盘号>,<局部id>]`，
  载荷 `padNet`（如 `"GND"`）——**无需几何重建、无需 Canvas API**，离线可解析；
- 对比：folder 式 `.eprj3`（清单 JSON + `sch/<页>.esch2`）与打包式 `.epro2`（zip + `.epru`）
  是同一份数据的两种落盘形态。core/parser 两条本地路径都支持，优先 .epro2（用户导出最顺手）。

## 云端工程读取路径（泰山派验证结论，2026-12-14）

云端工程（无本地 .eprj3）实测：

1. **Canvas API 读取链路可行**：`sch_PrimitiveComponent.getAll()` +
   `getAllPinsByPrimitiveId()` + `sch_PrimitiveWire.getAll()`（需页激活，
   `dmt_EditorControl.openDocument(pageUuid)` 激活后读取）；
2. **⚠️ 引脚 `net` 字段读出为空**：`waitForAllDocsConsistent` 后重读仍空，
   `getNetlistFile` 返回 undefined —— 画布读模型的 pin.net 不填充；
3. **拓扑用几何重建**：引脚坐标落在导线线段（水平/垂直，容差 0.3 单位）上即归属
   该导线的 `net`（WIRE 组语义）。实测 99/99 引脚命中，重建出 6 个网络
   （GND 42 脚 / VCC5V0_SYS 11 / VCC3V3_SYS 7 / VCC12V_DCIN 6 / +12V 3）；
4. 本地 folder 工程走 .esch2 文件解析（离线、CI 可跑）；云端工程走 Canvas API
   读取 + 几何重建。core/parser 两条路径都要支持。

## 开发命令备忘

```bash
lceda-pro doc format --search <kw>          # 找类型名
lceda-pro doc format --class-name <Type>    # 字段定义
lceda-pro format validate --file page.esch2 # 生成后校验（校验 DOCHEAD 流，不是 .eprj3 清单）
```
