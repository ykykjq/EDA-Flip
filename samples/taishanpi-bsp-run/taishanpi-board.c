// SPDX-License-Identifier: GPL-2.0-only
/*
 * 立创·泰山派 RK3566 开发板（LCKFB Taishan Pi RK3566）板级支持驱动
 *
 * 板上硬件版本（HW revision）由 SARADC 通道 1 的分压电阻网络给出
 * （见原理图页 "RK3566_SARADCGPIO"：Channel 0 = Recovery 按键，
 *  Channel 1 = 硬件版本 ID）。本驱动作为 IIO 消费者读取该通道电压，
 * 按设备树给出的门限把电压映射成硬件版本，并通过 sysfs 暴露板卡
 * 身份信息与硬件版本，供用户态/其它驱动做版本相关的适配。
 *
 * sysfs 属性（/sys/devices/platform/.../）：
 *   hw_revision        当前硬件版本名（如 V1.0），门限未命中时为 "unknown"
 *   hw_revision_index  硬件版本序号（门限个数中第一个大于电压的位置，0 起）
 *   board_id_mv        SARADC 通道 1 的实测电压（mV）
 *   refresh            写入任意值重新采样一次
 *
 * 设备树节点示例：
 *
 *	board-info {
 *		compatible = "lckfb,taishanpi-board";
 *		io-channels = <&saradc 1>;
 *		io-channel-names = "hwrev";
 *		lckfb,hwrev-thresholds-mv = <250 750 1250>;
 *		lckfb,hwrev-names = "V1.0", "V1.1", "V1.2", "V1.3";
 *	};
 */

#include <linux/device.h>
#include <linux/err.h>
#include <linux/iio/consumer.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/sysfs.h>

#define TAISHANPI_MAX_THRESHOLDS	8
#define TAISHANPI_BOARD_NAME		"taishanpi-board"

struct taishanpi_board {
	struct device		*dev;
	struct iio_channel	*hwrev_ch;
	struct mutex		lock;		/* 保护下面三个缓存字段 */
	int			hwrev_index;
	int			hwrev_mv;
	bool			hwrev_valid;
	int			num_thresholds;
	u32			thresholds_mv[TAISHANPI_MAX_THRESHOLDS];
	int			num_names;
	const char		**names;
};

static int taishanpi_sample_locked(struct taishanpi_board *b)
{
	int mv, idx = 0, i, ret;

	ret = iio_read_channel_processed(b->hwrev_ch, &mv);
	if (ret) {
		dev_err(b->dev, "SARADC(hwrev) 采样失败: %d\n", ret);
		b->hwrev_valid = false;
		return ret;
	}

	/* 门限递增：落在第 i 个门限之上则版本序号 +1 */
	for (i = 0; i < b->num_thresholds; i++) {
		if (mv >= (int)b->thresholds_mv[i])
			idx = i + 1;
	}

	b->hwrev_mv = mv;
	b->hwrev_index = idx;
	b->hwrev_valid = true;

	return 0;
}

static const char *taishanpi_hwrev_name(struct taishanpi_board *b)
{
	if (!b->hwrev_valid)
		return "unavailable";
	if (b->hwrev_index < b->num_names)
		return b->names[b->hwrev_index];
	return "unknown";
}

static ssize_t hw_revision_show(struct device *dev,
				struct device_attribute *attr, char *buf)
{
	struct taishanpi_board *b = dev_get_drvdata(dev);
	const char *name;

	mutex_lock(&b->lock);
	name = taishanpi_hwrev_name(b);
	mutex_unlock(&b->lock);

	return sysfs_emit(buf, "%s\n", name);
}
static DEVICE_ATTR_RO(hw_revision);

static ssize_t hw_revision_index_show(struct device *dev,
				      struct device_attribute *attr, char *buf)
{
	struct taishanpi_board *b = dev_get_drvdata(dev);
	int idx;

	mutex_lock(&b->lock);
	idx = b->hwrev_valid ? b->hwrev_index : -1;
	mutex_unlock(&b->lock);

	return sysfs_emit(buf, "%d\n", idx);
}
static DEVICE_ATTR_RO(hw_revision_index);

static ssize_t board_id_mv_show(struct device *dev,
				struct device_attribute *attr, char *buf)
{
	struct taishanpi_board *b = dev_get_drvdata(dev);
	int mv;

	mutex_lock(&b->lock);
	mv = b->hwrev_valid ? b->hwrev_mv : -1;
	mutex_unlock(&b->lock);

	return sysfs_emit(buf, "%d\n", mv);
}
static DEVICE_ATTR_RO(board_id_mv);

static ssize_t refresh_store(struct device *dev, struct device_attribute *attr,
			     const char *buf, size_t count)
{
	struct taishanpi_board *b = dev_get_drvdata(dev);

	mutex_lock(&b->lock);
	taishanpi_sample_locked(b);
	mutex_unlock(&b->lock);

	return count;
}
static DEVICE_ATTR_WO(refresh);

static struct attribute *taishanpi_board_attrs[] = {
	&dev_attr_hw_revision.attr,
	&dev_attr_hw_revision_index.attr,
	&dev_attr_board_id_mv.attr,
	&dev_attr_refresh.attr,
	NULL,
};
ATTRIBUTE_GROUPS(taishanpi_board);

static int taishanpi_board_parse_dt(struct taishanpi_board *b)
{
	struct device *dev = b->dev;
	int n, ret, i;

	n = device_property_count_u32(dev, "lckfb,hwrev-thresholds-mv");
	if (n < 0) {
		dev_err(dev, "缺少 lckfb,hwrev-thresholds-mv 属性: %d\n", n);
		return n;
	}
	if (n > TAISHANPI_MAX_THRESHOLDS) {
		dev_err(dev, "hwrev 门限过多(%d > %d)\n", n,
			TAISHANPI_MAX_THRESHOLDS);
		return -EINVAL;
	}

	ret = device_property_read_u32_array(dev, "lckfb,hwrev-thresholds-mv",
					     b->thresholds_mv, n);
	if (ret)
		return ret;

	for (i = 1; i < n; i++) {
		if (b->thresholds_mv[i] <= b->thresholds_mv[i - 1]) {
			dev_err(dev, "hwrev 门限必须严格递增\n");
			return -EINVAL;
		}
	}
	b->num_thresholds = n;

	n = device_property_string_array_count(dev, "lckfb,hwrev-names");
	if (n < 0) {
		dev_err(dev, "缺少 lckfb,hwrev-names 属性: %d\n", n);
		return n;
	}
	if (n > TAISHANPI_MAX_THRESHOLDS + 1) {
		dev_err(dev, "hwrev 名称过多(%d)\n", n);
		return -EINVAL;
	}

	b->names = devm_kcalloc(dev, n, sizeof(*b->names), GFP_KERNEL);
	if (!b->names)
		return -ENOMEM;

	ret = device_property_read_string_array(dev, "lckfb,hwrev-names",
						b->names, n);
	if (ret < 0)
		return ret;
	b->num_names = n;

	return 0;
}

static int taishanpi_board_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct taishanpi_board *b;
	int ret;

	b = devm_kzalloc(dev, sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;

	b->dev = dev;
	mutex_init(&b->lock);

	ret = taishanpi_board_parse_dt(b);
	if (ret)
		return ret;

	b->hwrev_ch = devm_iio_channel_get(dev, "hwrev");
	if (IS_ERR(b->hwrev_ch)) {
		ret = PTR_ERR(b->hwrev_ch);
		if (ret != -EPROBE_DEFER)
			dev_err(dev, "获取 SARADC hwrev 通道失败: %d\n", ret);
		return ret;
	}

	ret = taishanpi_sample_locked(b);
	if (ret)
		return ret;

	platform_set_drvdata(pdev, b);

	dev_info(dev, "立创·泰山派 RK3566 板级驱动已加载: 硬件版本 %s (ADC %d mV)\n",
		 taishanpi_hwrev_name(b), b->hwrev_mv);

	return 0;
}

static const struct of_device_id taishanpi_board_of_match[] = {
	{ .compatible = "lckfb,taishanpi-board" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, taishanpi_board_of_match);

static struct platform_driver taishanpi_board_driver = {
	.driver = {
		.name		= TAISHANPI_BOARD_NAME,
		.of_match_table	= taishanpi_board_of_match,
		.dev_groups	= taishanpi_board_groups,
	},
	.probe	= taishanpi_board_probe,
};
module_platform_driver(taishanpi_board_driver);

MODULE_AUTHOR("BSP 适配助手 <bsp@lckfb.local>");
MODULE_DESCRIPTION("LCKFB Taishan Pi RK3566 板级信息/硬件版本驱动");
MODULE_LICENSE("GPL");
MODULE_ALIAS("platform:" TAISHANPI_BOARD_NAME);
