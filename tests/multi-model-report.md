# 多模型验证记录（自动生成）

- **作品版本**：EDA-Flip main（本仓库 HEAD）
- **测试样例**：/tmp/eda-upload-2tbi6ih3/立创·泰山派RK3566开发板_copy（同一份 .eprj3 工程，同一提示词）
- **预期结果**：pi 退出码 0；产物包含 netlist.json、pinmux.json 与拓扑图 HTML；日志含 STEP 级工具调用记录。
- **判定**：实测通过 1 /
  1 家

| 厂商 | 模型 | 结果 | 耗时 | 备注 |
|---|---|---|---|---|
| DeepSeek | deepseek-flash | ✅ 通过 | 9.0s | exit=0  |

> 运行命令见各条 `run_command`（JSON 报告含完整字段）。
> 复现：配置 `tests/models.json` 后运行
> `python3 tests/multi_model_validation.py <工程目录>`。
