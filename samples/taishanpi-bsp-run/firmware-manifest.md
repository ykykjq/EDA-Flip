# BSP 适配助手端到端实测记录（2026-12-20）

输入：立创·泰山派RK3566开发板_copy.eprj3 + 主线 Linux v6.12 源码树
模型：DeepSeek deepseek-flash（pi 宿主 + prompts/bsp_engineer.md 系统提示词）

## 固件产物（file 验证 + sha256 见 firmware.sha256）

| 文件 | 大小 | 格式验证 |
|---|---|---|
| Image | 43.6M | Linux kernel ARM64 boot executable Image, little-endian |
| rk3566-taishanpi-bsp.dtb | 54.8K | Device Tree Blob version 17, boot CPU=0 |
| taishanpi-board.ko | 12.4K | ELF 64-bit LSB relocatable, ARM aarch64 |
| taishanai-bsp.config | 293.5K | 内核配置 |

## 内核树改动（kernel-changes.patch 完整记录）

- 新增 `arch/arm64/boot/dts/rockchip/rk3566-taishanpi-bsp.dts`（板级设备树）
- 新增 `drivers/misc/taishanpi-board.c`（SARADC 硬件版本识别平台驱动，IIO 消费者）
- 新增 `Documentation/devicetree/bindings/misc/lckfb,taishanpi-board.yaml`（DT 绑定）
- 挂接 `dts Makefile` / `drivers/misc Kconfig+Makefile`

## 过程数据

- 阶段：parse → pinmux → driver → build → done 全部走完
- 自愈：2 次（v6.12 API 兼容问题，agent 自行读错误日志修复）
- 遗留 TODO（诚实原则）：GPIO 球号→编号映射需查 RK3566 datasheet；
  FPC 外接器件（PHY/触摸/摄像头）工程内无型号，未编造
