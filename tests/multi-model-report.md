# 多模型验证记录

- **作品版本**：EDA-Flip main（本仓库 HEAD）
- **测试样例**：立创·泰山派RK3566开发板_copy（同一份 .eprj3 工程，同一提示词）
- **预期结果**：pi 退出码 0；产物包含 netlist.json、pinmux.json；日志含工具调用记录
- **判定**：标准样例（json 事件流模式）实测通过 **1 / 2** 家

| 厂商 | 模型 | 标准样例结果 | 补充实测 | 备注 |
|---|---|---|---|---|
| DeepSeek 官方 | deepseek-flash | ✅ 通过（9.0s） | BSP 源码树全链路通过（Image/dtb/ko 产出） | 大 agent 请求偶发零输出挂起，重试即过 |
| 七牛云 qnaigc | deepseek-flash（转发） | ❌ 超时×2（240s） | **文本模式实测完成**：agent 任务跑通，netlist.json 产出（遇 429 RPM 限流，pi 内置重试恢复） | 免费端点 RPM 限流影响长 agent 任务；API 层 function calling 支持正常 |
| 七牛云 qnaigc | qiniu/conatus-free | —（不可用于 agent） | curl 验证：带 tools 请求返回空 | **不支持 function calling**，仅文本对话/流式正常 |

复现：配置 `tests/models.json` 后
`python3 tests/multi_model_validation.py <工程目录>`。

> 兼容性结论（如实）：agent 模式要求模型支持 function calling 且吞吐稳定；
> DeepSeek 官方端点满足；qnaigc 转发端点功能支持但免费限流（RPM）会影响
> 长 agent 任务，付费档位预期可稳定通过。
