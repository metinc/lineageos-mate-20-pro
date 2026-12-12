// SPDX-License-Identifier: GPL-2.0-only
/* The LYA Huawei charger verifier uses the POWER_GENL direct-charge ABI. */
#include <linux/completion.h>
#include <linux/cred.h>
#include <linux/device.h>
#include <linux/jiffies.h>
#include <linux/mutex.h>
#include <linux/netlink.h>
#include <linux/of.h>
#include <linux/pid.h>
#include <linux/pid_namespace.h>
#include <linux/sched/signal.h>
#include <net/genetlink.h>

#include "lya-battery-providers.h"

#define LYA_SCP_AUTH_COMMAND	50
#define LYA_SCP_AUTH_DATA	2
#define LYA_SCP_AUTH_TIMEOUT_MS	1000
#define LYA_ANDROID_SYSTEM_UID	KUIDT_INIT(1000)

static DEFINE_MUTEX(lya_scp_auth_lock);
static DECLARE_COMPLETION(lya_scp_auth_reply);
static struct pid *lya_scp_auth_peer;
static u32 lya_scp_auth_port;
static bool lya_scp_auth_pending, lya_scp_auth_expired;
static int lya_scp_auth_result;

static ssize_t af_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(lya_scp_auth_port));
}

static ssize_t af_store(struct device *dev, struct device_attribute *attr,
			const char *buf, size_t count)
{
	u32 port;
	int ret = 0;

	if (!uid_eq(current_euid(), LYA_ANDROID_SYSTEM_UID) ||
	    task_active_pid_ns(current) != &init_pid_ns)
		return -EPERM;
	if (count != sizeof(port))
		return -EINVAL;
	memcpy(&port, buf, sizeof(port));
	if (!port)
		return -EINVAL;

	mutex_lock(&lya_scp_auth_lock);
	if (lya_scp_auth_peer) {
		if (lya_scp_auth_peer != task_tgid(current) || lya_scp_auth_port != port)
			ret = -EBUSY;
		else if (lya_scp_auth_expired)
			ret = -EKEYEXPIRED;
	} else {
		lya_scp_auth_peer = get_task_pid(current, PIDTYPE_TGID);
		WRITE_ONCE(lya_scp_auth_port, port);
		lya_scp_auth_expired = false;
	}
	mutex_unlock(&lya_scp_auth_lock);
	return ret ? ret : count;
}
/* Stock init gives the Android system verifier access to this attribute. */
static DEVICE_ATTR(af, 0660, af_show, af_store);

static struct attribute *lya_scp_auth_attrs[] = {
	&dev_attr_af.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_scp_auth);

static int lya_scp_auth_receive(struct sk_buff *skb, struct genl_info *info)
{
	struct nlattr *data = info->attrs[LYA_SCP_AUTH_DATA];
	int ret = 0;
	u8 verdict;

	if (!data || nla_len(data) != 1)
		return -EINVAL;
	verdict = nla_get_u8(data);
	if (verdict > 1)
		return -EINVAL;

	mutex_lock(&lya_scp_auth_lock);
	if (!uid_eq(NETLINK_CREDS(skb)->uid, LYA_ANDROID_SYSTEM_UID) ||
	    lya_scp_auth_peer != task_tgid(current) || info->snd_portid != lya_scp_auth_port) {
		ret = -EPERM;
	} else if (!lya_scp_auth_pending || lya_scp_auth_result != -EINPROGRESS) {
		ret = -ENOMSG;
	} else {
		lya_scp_auth_result = verdict ? 0 : -EKEYREJECTED;
		complete(&lya_scp_auth_reply);
	}
	mutex_unlock(&lya_scp_auth_lock);
	return ret;
}

static const struct nla_policy lya_scp_auth_policy[LYA_SCP_AUTH_DATA + 1] = {
	[LYA_SCP_AUTH_DATA] = { .type = NLA_U8 },
};

static const struct genl_ops lya_scp_auth_ops[] = {
	{ .cmd = LYA_SCP_AUTH_COMMAND, .doit = lya_scp_auth_receive },
};

static struct genl_family lya_scp_auth_family __ro_after_init = {
	.name = "POWER_GENL",
	.maxattr = LYA_SCP_AUTH_DATA,
	.policy = lya_scp_auth_policy,
	.ops = lya_scp_auth_ops,
	.n_ops = ARRAY_SIZE(lya_scp_auth_ops),
	.module = THIS_MODULE,
};

static int lya_scp_auth_port_closed(struct notifier_block *nb, unsigned long event, void *data)
{
	const struct netlink_notify *closed = data;

	if (event != NETLINK_URELEASE || closed->protocol != NETLINK_GENERIC ||
	    closed->net != &init_net)
		return NOTIFY_DONE;

	mutex_lock(&lya_scp_auth_lock);
	if (closed->portid == lya_scp_auth_port) {
		put_pid(lya_scp_auth_peer);
		lya_scp_auth_peer = NULL;
		WRITE_ONCE(lya_scp_auth_port, 0);
		if (lya_scp_auth_pending && lya_scp_auth_result == -EINPROGRESS) {
			lya_scp_auth_result = -ENOTCONN;
			complete(&lya_scp_auth_reply);
		}
	}
	mutex_unlock(&lya_scp_auth_lock);
	return NOTIFY_DONE;
}

static struct notifier_block lya_scp_auth_close_notifier = {
	.notifier_call = lya_scp_auth_port_closed,
};

bool lya_scp_auth_available(void)
{
	bool available;

	mutex_lock(&lya_scp_auth_lock);
	available = lya_scp_auth_peer && !lya_scp_auth_expired && !lya_scp_auth_pending;
	mutex_unlock(&lya_scp_auth_lock);
	return available;
}

int lya_scp_auth_verify(const u8 challenge[LYA_SCP_AUTH_LENGTH])
{
	struct sk_buff *skb;
	unsigned long remaining;
	void *header;
	int ret;

	mutex_lock(&lya_scp_auth_lock);
	if (!lya_scp_auth_peer || lya_scp_auth_expired) {
		ret = -ENOTCONN;
		goto unlock;
	}
	if (lya_scp_auth_pending) {
		ret = -EBUSY;
		goto unlock;
	}
	skb = genlmsg_new(nla_total_size(LYA_SCP_AUTH_LENGTH), GFP_KERNEL);
	if (!skb) {
		ret = -ENOMEM;
		goto unlock;
	}
	header = genlmsg_put(skb, 0, 0, &lya_scp_auth_family, 0, LYA_SCP_AUTH_COMMAND);
	if (!header || nla_put(skb, LYA_SCP_AUTH_DATA, LYA_SCP_AUTH_LENGTH, challenge)) {
		nlmsg_free(skb);
		ret = -EMSGSIZE;
		goto unlock;
	}
	genlmsg_end(skb, header);
	ret = genlmsg_unicast(&init_net, skb, lya_scp_auth_port);
	if (ret)
		goto unlock;
	lya_scp_auth_result = -EINPROGRESS;
	lya_scp_auth_pending = true;
	reinit_completion(&lya_scp_auth_reply);
	mutex_unlock(&lya_scp_auth_lock);

	remaining = wait_for_completion_timeout(&lya_scp_auth_reply,
						msecs_to_jiffies(LYA_SCP_AUTH_TIMEOUT_MS));
	mutex_lock(&lya_scp_auth_lock);
	ret = lya_scp_auth_result;
	if (ret == -EINPROGRESS) {
		/* The stock reply has no request ID. Retire a timed-out socket. */
		lya_scp_auth_expired = true;
	}
	if (!remaining)
		ret = -ETIMEDOUT;
	lya_scp_auth_pending = false;
unlock:
	mutex_unlock(&lya_scp_auth_lock);
	return ret;
}

static int __init lya_scp_auth_init(void)
{
	struct class *power;
	struct device *dev;
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return 0;
	ret = netlink_register_notifier(&lya_scp_auth_close_notifier);
	if (ret)
		return ret;
	ret = genl_register_family(&lya_scp_auth_family);
	if (ret)
		goto unregister_notifier;
	power = class_create("hw_power");
	if (IS_ERR(power)) {
		ret = PTR_ERR(power);
		goto unregister_family;
	}
	dev = device_create_with_groups(power, NULL, 0, NULL, lya_scp_auth_groups, "power_mesg");
	if (!IS_ERR(dev))
		return 0;
	ret = PTR_ERR(dev);
	class_destroy(power);
unregister_family:
	genl_unregister_family(&lya_scp_auth_family);
unregister_notifier:
	netlink_unregister_notifier(&lya_scp_auth_close_notifier);
	return ret;
}
device_initcall(lya_scp_auth_init);
