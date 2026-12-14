#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""drv-gen 确定性核：pinmux.json → Linux BSP/驱动骨架（RK3566）。

产出：
- dts_snippets.ini 风格的设备树片段（pinctrl 节点结构 + compatible 占位）
- 每接口一个驱动骨架文件（I2C regmap / eMMC mmc / SDIO / UART…）

诚实原则：引脚号需要器件手册确认处标 TODO，不编造；
结构（节点/compatible/注册流程）确定性生成。

用法：
  python3 gen_bsp.py <pinmux.json> -o bsp/
"""
import argparse
import json
from pathlib import Path

# RK3566 pinctrl 节点模板（引脚号留 TODO，手册确认后填）
PINMUX_TODO = '/* TODO: 引脚号待 RK3566 手册 pinmux 表确认 */'

DTS_HEADER = """// 由 EDA-Flip drv-gen 自动生成（{project}）
// 结构确定；引脚号 TODO 项需对照 RK3566 参考手册填充
"""

# 接口 → 设备树节点模板（结构确定，参数来自 pinmux）
DTS_TEMPLATES = {
    'I2C': """&pinctrl {{
    {inst}_pins: {inst}-pins {{
        {todo}
        rockchip,i2c-pins
        rockchip,i2c0-mux
    }};
}};

&{inst} {{
    pinctrl-0 = <&{inst}_pins>;
    #address-cells = <1>;
    #size-cells = <0>;
    status = "okay";
    {external}@{{ADDR}} {{
        compatible = "vendor,{dev}-regmap";
        reg = <0x{{ADDR}}>;
        interrupt-parent = <&gpio0>;
        interrupts = <{{IRQ}}, FALLING;
    }};
}};""",
    'eMMC': """&pinctrl {{
    emmc_pins: emmc-pins {{
        {todo}
        rockchip,emmc-pins
    }};
}};

&emmc {{
    pinctrl-0 = <&emmc_pins>;
    bus-width = <8>;
    mmc-hs200-1_8v;
    non-removable;
    status = "okay";
}};""",
    'SDMMC': """&pinctrl {{
    sdmmc{idx}_pins: sd{idx}-pins {{
        {todo}
        rockchip,sdmmc{idx}-pins
    }};
}};

&sd{idx} {{
    pinctrl-0 = <&sd{idx}_pins>;
    bus-width = <4>;
    cap-sd-highspeed;
    sd-uhs-sdr104;
    status = "okay";
}};""",
    'UART': """&pinctrl {{
    uart{idx}_pins: uart{idx}-pins {{
        {todo}
        rockchip,uart{idx}-pins
    }};
}};

&uart{idx} {{
    pinctrl-0 = <&uart{idx}_pins>;
        status = "okay";
}};""",
    'I2S': """&pinctrl {{
    i2s{idx}_pins: i2s{idx}-pins {{
        {todo}
        rockchip,i2s{idx}-pins
    }};
}};

&i2s{idx} {{
    pinctrl-0 = <&i2s{idx}_pins>;
    status = "okay";
    /* 外设 {external} 经 I²S{idx} 连接，驱动按 audio codec 框架 */
}};""",
}


def gen_pinmux_dts(ifaces):
    """pinmux 接口清单 → 设备树片段（结构确定，引脚号 TODO）。"""
    out = []
    for i in ifaces:
        bus = i['bus']
        tpl = DTS_TEMPLATES.get(bus)
        if not tpl:
            out.append(f'// 接口 {bus} {i["instance"]}：暂无模板（{i["external"][:2]}）')
            continue
        inst = i['instance'].replace('MIPI_CSI', 'mipi_csi').replace('RGMII', 'rgmii')
        idx = ''.join(ch for ch in i['instance'] if ch.isdigit()) or '0'
        dev = (i['external'][0] or '?').split('-')[0]
        out.append(tpl.format(inst=inst, idx=idx, external=i['external'][0],
                              dev=dev, todo=PINMUX_TODO))
    return '\n\n'.join(out)


def gen_driver_skeletons(ifaces):
    """每接口一个驱动骨架文件名+注册要点（供工程师填充实现）。"""
    skeletons = []
    for i in ifaces:
        bus, inst = i['bus'], i['instance']
        if bus == 'I2C':
            skeletons.append(f"""// {bus}_{inst} 驱动骨架（外设: {', '.join(i['external'][:3])}）
// 注册: i2c_driver 注册 + regmap 初始化
// TODO: regmap 配置表（器件手册 DeviceName → 寄存器地址表）""")
        elif bus == 'eMMC':
            skeletons.append(f"""// eMMC 驱动配置（外设: {', '.join(i['external'][:3])}）
// 平台 mmc 子系统已支持；本骨架 = 板级适配确认清单
// TODO: 确认 eMMC 容量/速度档（{i['external'][0]} 数据手册）""")
        elif bus == 'SDMMC':
            skeletons.append(f"""// SDMMC{inst} 驱动骨架（外设: {', '.join(i['external'][:3])}）
// TODO: WiFi 固件加载路径与 SDIO 中断配置（AP6212 数据手册）""")
        else:
            skeletons.append(f"""// {bus} {inst} 驱动骨架（外设: {', '.join(i['external'][:3])}）
// TODO: 按 {bus} 框架填充（结构由本工具保证）""")
    return skeletons


def main():
    ap = argparse.ArgumentParser(description='pinmux → Linux BSP 骨架')
    ap.add_argument('pinmux')
    ap.add_argument('-o', '--output', default='bsp')
    args = ap.parse_args()
    data = json.loads(Path(args.pinmux).read_text(encoding='utf-8'))
    ifaces = data.get('interfaces', [])
    dts = gen_pinmux_dts(ifaces)
    skeletons = gen_driver_skeletons(ifaces)
    outdir = Path(args.output)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / 'dts_snippets.dtsi').write_text(DTS_HEADER.format(
        project=data.get('project', '')) + dts, encoding='utf-8')
    (outdir / 'driver_skeletons.c').write_text(
        '\n\n'.join(skeletons), encoding='utf-8')
    print(f'BSP 骨架已生成: {len(ifaces)} 接口 → {outdir}/')
    print('  dts_snippets.dtsi（设备树片段）')
    print('  driver_skeletons.c（驱动骨架）')
    for s in skeletons[:4]:
        print('  -', s.splitlines()[0][:60])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
