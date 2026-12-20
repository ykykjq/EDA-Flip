# OpenHarmony 板级适配产物说明（立创·泰山派 RK3566）

本目录由 EDA-Flip `drv-gen` 针对**目标系统 = OpenHarmony** 生成，输入为
`pinmux.json`（16 个接口实例）与 `netlist.json`。

## 为什么不是直接调用 gen_bsp.py

`gen_bsp.py` 输出的是 **Linux 设备树片段 + Linux 内核驱动骨架**。
本次目标系统是 OpenHarmony，因此按 OpenHarmony 的板级驱动框架 **HDF
(Hardware Driver Foundation)** 生成等价板级适配文件：

- 平台控制器与外设实例用 **HCS 配置**（`device_info.hcs` + `config/*.hcs`）描述；
- 每个外设接口生成一个实现 `HdfDriverEntry` 的 **HDF 驱动骨架**（Bind/Init/Release +
  `HDF_INIT`）；
- OpenHarmony 标准系统（RK3566 为 ARM64 应用处理器）底层仍使用 Linux 内核，
  因此额外提供内核 pinctrl/控制器设备树片段占位
  `kernel/dts/rk3566_taishanpi_pinctrl.dtsi`，结构同 `gen_bsp.py`，引脚号保持 TODO。

## 目录结构

```
openharmony/device/board/taishanpi/rk3566/
├── hdf_config/khdf/
│   ├── device_info/device_info.hcs        # HDF 设备信息：平台总线控制器 + 板级外设节点
│   └── config/
│       ├── i2c_config.hcs                 # I2C0~I2C3 平台控制器配置（寄存器/引脚 TODO）
│       ├── uart_config.hcs                # UART0/UART1/UART3 平台控制器配置
│       ├── spi_config.hcs                 # SPI3 平台控制器配置
│       ├── mmc_config.hcs                 # SDMMC0/SDMMC1/eMMC 平台控制器配置
│       └── peripheral_config.hcs          # 16 个接口实例的外设配置（match_attr 对应驱动）
├── drivers/
│   ├── BUILD.gn                           # HDF 驱动共享库构建脚本
│   ├── bundle.json                        # 板级组件描述
│   └── hdf_*.c                            # 16 个 HdfDriverEntry 驱动骨架
└── kernel/dts/rk3566_taishanpi_pinctrl.dtsi  # 内核 pinctrl/控制器节点占位
```

## 接口实例 → HDF 节点/驱动映射（来自 pinmux.json）

| 总线实例 | pinmux 外设型号 | HDF moduleName | 驱动骨架 |
|---|---|---|---|
| I2C0 | TCS4525_WT | HDF_DRIVER_TCS4525_PMIC | hdf_i2c_tcs4525_pmic.c |
| I2C1 | AFC01-S06FCC-00 | HDF_DRIVER_I2C_AFC01 | hdf_i2c_afc01_client.c |
| I2C2 | 0402WGF2201TCE（无源电阻占位） | HDF_DRIVER_I2C2_PLACEHOLDER | hdf_i2c_i2c2_placeholder.c |
| I2C3 | PZ254-2-20-S | HDF_DRIVER_I2C3_HEADER | hdf_i2c_header_client.c |
| I2S1 | RK809-5 | HDF_DRIVER_AUDIO_RK809 | hdf_audio_rk809_codec.c |
| I2S2 | AP6212 | HDF_DRIVER_AUDIO_AP6212 | hdf_audio_ap6212_bt.c |
| PDM0 | RK809-5 | HDF_DRIVER_PDM_RK809 | hdf_audio_pdm_rk809.c |
| eMMC | SDINBDG4-8G | HDF_DRIVER_EMMC_SDINBDG4 | hdf_mmc_emmc_sdinbdg4.c |
| SDMMC0 | KLXES15AAA1 | HDF_DRIVER_SDMMC0_SDCARD | hdf_mmc_sdmmc0_sdcard.c |
| SDMMC1 | AP6212 | HDF_DRIVER_SDIO_AP6212 | hdf_sdio_ap6212_wifi.c |
| UART0 | AFE03-S39FMA-1H | HDF_DRIVER_UART0_CONSOLE | hdf_uart0_console.c |
| UART1 | AP6212 | HDF_DRIVER_UART1_AP6212_BT | hdf_uart1_ap6212_bt.c |
| UART3 | PZ254-2-20-S | HDF_DRIVER_UART3_HEADER | hdf_uart3_header.c |
| SPI3 | PZ254-2-20-S | HDF_DRIVER_SPI3_HEADER | hdf_spi3_header_client.c |
| RGMII | AFE03-S39FMA-1H | HDF_DRIVER_ETHERNET_RGMII | hdf_ethernet_rgmii.c |
| MIPI_CSI | FPC-05F-30PH20 | HDF_DRIVER_CAMERA_MIPI_CSI | hdf_camera_mipi_csi.c |

## 诚实的占位项（未编造）

以下参数 pinmux/netlist 中不存在，全部在配置文件中标为 TODO，需按 RK3566 参考手册
与对应外设手册填写：

- 引脚号、pinctrl 复用选择；
- SoC 控制器寄存器物理基址/大小、中断号、时钟频率；
- I²C 从机地址、GPIO 中断号、SPI CS、SDIO 中断、PHY 地址等；
- 音频采样率/位宽/通道数、eMMC 速度档等。

另外 `I2C2` 在 pinmux 中外设成员为电阻 `0402WGF2201TCE`（无源件），实际外设待确认，
因此只生成占位配置与骨架；`SDMMC0/SDMMC1` 同时检出上拉电阻与真实外设
（KLXES15AAA1 / AP6212），按真实外设生成驱动。

## 集成到 OpenHarmony 源码树

1. 将 `device/board/taishanpi/rk3566/` 复制到 OpenHarmony 源码树对应路径；
2. 在 `vendor` 的板级配置中引用 `hdf_config/khdf/device_info/device_info.hcs` 与
   `config/*.hcs`（路径以所选 OpenHarmony 版本构建系统为准）；
3. 将 `drivers` 组件加入产品 `BUILD.gn`（`bundle.json` 已给出 sub_component）；
4. 按 RK3566 手册补齐 HCS 与 dtsi 中所有 TODO 参数后编译。

> 说明：HDF 平台模块名（如 `HDF_PLATFORM_MMC`）与配置键名可能随 OpenHarmony 版本
> 略有差异，合入时请以所用版本 `drivers/hdf_core` 与 vendor 示例为准。
