// SPDX-License-Identifier: GPL-2.0-only
/* Stock EMUI fingerprinthub_ud userspace interface. */
#define LYA_FHB_START	_IOW(0xb1, 0xd1, short)
#define LYA_FHB_STOP	_IOW(0xb1, 0xd2, short)
#define LYA_FHB_CANCEL	_IOW(0xb1, 0xd3, short)

#define IOMCU_FP_OPEN		0x01
#define IOMCU_FP_CLOSE		0x03
#define IOMCU_FP_APP_OPEN	0x20
#define IOMCU_FP_APP_CLOSE	0x21
#define IOMCU_FP_APP_DATA	0x22

static void lya_fhb_reset_events(struct lya_iomcu_boot *boot)
{
	unsigned long flags;

	spin_lock_irqsave(&boot->event_lock, flags);
	kfifo_reset(&boot->events);
	spin_unlock_irqrestore(&boot->event_lock, flags);
}

static int lya_fhb_sensor_open(struct lya_iomcu_boot *boot)
{
	const u8 config[16] = { IOMCU_FP_APP_OPEN };
	int ret;

	lya_fhb_reset_events(boot);
	ret = lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_FP_OPEN,
				NULL, 0, false);
	if (ret)
		return ret;

	ret = lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_CONFIG_REQ,
				config, sizeof(config), true);
	if (ret)
		lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_FP_CLOSE,
				  NULL, 0, false);
	return ret;
}

static int lya_fhb_sensor_close(struct lya_iomcu_boot *boot)
{
	const u8 config[16] = { IOMCU_FP_APP_CLOSE };
	int close, ret;

	ret = lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_CONFIG_REQ,
				config, sizeof(config), true);
	close = lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_FP_CLOSE,
				  NULL, 0, false);
	return ret ?: close;
}

static int lya_fhb_open(struct inode *inode, struct file *file)
{
	struct lya_iomcu_boot *boot = container_of(file->private_data,
						 struct lya_iomcu_boot, fingerprinthub);

	guard(mutex)(&boot->lock);
	if (boot->opened)
		return -EBUSY;
	boot->opened = true;
	file->private_data = boot;
	return stream_open(inode, file);
}

static int lya_fhb_release(struct inode *inode, struct file *file)
{
	struct lya_iomcu_boot *boot = file->private_data;
	int ret;

	guard(mutex)(&boot->lock);
	if (boot->active_types) {
		ret = lya_fhb_sensor_close(boot);
		if (ret)
			dev_warn(boot->client.dev, "failed to close fingerprint hub: %d\n", ret);
		WRITE_ONCE(boot->active_types, 0);
	}
	lya_fhb_reset_events(boot);
	boot->opened = false;
	return 0;
}

static long lya_fhb_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct lya_iomcu_boot *boot = file->private_data;
	unsigned int type, next;
	int ret = 0;

	if (cmd != LYA_FHB_START && cmd != LYA_FHB_STOP && cmd != LYA_FHB_CANCEL)
		return -ENOTTY;
	/* The ioctl number encodes short, but EMUI transfers a 32-bit type. */
	if (get_user(type, (u32 __user *)arg))
		return -EFAULT;
	if (type > 1)
		return -EINVAL;

	guard(mutex)(&boot->lock);
	switch (cmd) {
	case LYA_FHB_START:
		if (!boot->active_types)
			ret = lya_fhb_sensor_open(boot);
		if (!ret)
			WRITE_ONCE(boot->active_types, boot->active_types | BIT(type));
		break;
	case LYA_FHB_STOP:
		next = boot->active_types & ~BIT(type);
		if (boot->active_types && !next)
			ret = lya_fhb_sensor_close(boot);
		if (!ret)
			WRITE_ONCE(boot->active_types, next);
		break;
	case LYA_FHB_CANCEL:
		lya_iomcu_queue_event(boot, 0, true);
		break;
	}
	return ret;
}

static ssize_t lya_fhb_write(struct file *file, const char __user *data,
			     size_t size, loff_t *pos)
{
	struct lya_iomcu_boot *boot = file->private_data;
	struct {
		__le32 command;
		u8 data[7];
		u8 size;
	} request = { .command = cpu_to_le32(IOMCU_FP_APP_DATA), .size = size };
	int ret;

	if (!size)
		return 0;
	if (size > sizeof(request.data))
		return -EINVAL;
	if (copy_from_user(request.data, data, size))
		return -EFAULT;

	guard(mutex)(&boot->lock);
	ret = lya_iomcu_request(boot, boot->tx, IOMCU_TAG_FP_UD, IOMCU_CONFIG_REQ,
				&request, sizeof(request), false);
	return ret ? ret : size;
}

static ssize_t lya_fhb_read(struct file *file, char __user *data,
			    size_t size, loff_t *pos)
{
	struct lya_iomcu_boot *boot = file->private_data;
	struct lya_iomcu_fp_event event;
	int ret;

	if (!size)
		return 0;
	if (size < sizeof(event))
		return -EINVAL;
	while (!kfifo_out_spinlocked(&boot->events, &event, 1, &boot->event_lock)) {
		if (file->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(boot->event_wait,
				!kfifo_is_empty_spinlocked(&boot->events, &boot->event_lock));
		if (ret)
			return ret;
	}
	if (copy_to_user(data, &event, sizeof(event)))
		return -EFAULT;
	return sizeof(event);
}

static __poll_t lya_fhb_poll(struct file *file, poll_table *wait)
{
	struct lya_iomcu_boot *boot = file->private_data;

	poll_wait(file, &boot->event_wait, wait);
	return kfifo_is_empty_spinlocked(&boot->events, &boot->event_lock) ?
		0 : EPOLLIN | EPOLLRDNORM;
}

static const struct file_operations lya_fhb_fops = {
	.owner = THIS_MODULE,
	.open = lya_fhb_open,
	.release = lya_fhb_release,
	.read = lya_fhb_read,
	.write = lya_fhb_write,
	.poll = lya_fhb_poll,
	.unlocked_ioctl = lya_fhb_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
};
