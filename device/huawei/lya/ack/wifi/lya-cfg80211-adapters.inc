/* SPDX-License-Identifier: GPL-2.0-only */
/* ACK 6.18 cfg80211 adapters for Huawei's single-link HI1103 driver. */
static bool lya_valid_link(int link_id)
{
	return link_id == -1 || link_id == 0;
}

static int lya_add_key(struct wiphy *w, struct wireless_dev *wd, int link,
		       u8 idx, bool pairwise, const u8 *mac, struct key_params *p)
{
	if (!lya_valid_link(link) || !wd || !wd->netdev)
		return -EINVAL;
	return wal_cfg80211_add_key(w, wd->netdev, idx, pairwise, mac, p);
}

static int lya_get_key(struct wiphy *w, struct wireless_dev *wd, int link,
		       u8 idx, bool pairwise, const u8 *mac, void *cookie,
		       void (*callback)(void *, struct key_params *))
{
	if (!lya_valid_link(link) || !wd || !wd->netdev)
		return -EINVAL;
	return wal_cfg80211_get_key(w, wd->netdev, idx, pairwise, mac, cookie, callback);
}

static int lya_del_key(struct wiphy *w, struct wireless_dev *wd, int link,
		       u8 idx, bool pairwise, const u8 *mac)
{
	if (!lya_valid_link(link) || !wd || !wd->netdev)
		return -EINVAL;
	return wal_cfg80211_remove_key(w, wd->netdev, idx, pairwise, mac);
}

static int lya_default_key(struct wiphy *w, struct net_device *dev, int link,
			   u8 idx, bool unicast, bool multicast)
{
	if (!lya_valid_link(link) || !dev)
		return -EINVAL;
	return wal_cfg80211_set_default_key(w, dev, idx, unicast, multicast);
}

static int lya_default_mgmt_key(struct wiphy *w, struct wireless_dev *wd,
				int link, u8 idx)
{
	if (!lya_valid_link(link) || !wd || !wd->netdev)
		return -EINVAL;
	return wal_cfg80211_set_default_mgmt_key(w, wd->netdev, idx);
}

static int lya_wiphy_params(struct wiphy *w, int radio_idx, u32 changed)
{
	if (radio_idx != -1 && radio_idx != 0)
		return -EINVAL;
	return wal_cfg80211_set_wiphy_params(w, changed);
}

static int lya_change_beacon(struct wiphy *w, struct net_device *dev,
			     struct cfg80211_ap_update *update)
{
	return wal_cfg80211_change_beacon(w, dev, &update->beacon);
}

static int lya_stop_ap(struct wiphy *w, struct net_device *dev, unsigned int link)
{
	if (link != 0)
		return -EINVAL;
	return wal_cfg80211_stop_ap(w, dev);
}

static int lya_add_station(struct wiphy *w, struct wireless_dev *wd, const u8 *mac,
			   struct station_parameters *p)
{
	return wd && wd->netdev ? wal_cfg80211_add_station(w, wd->netdev, mac, p) : -EINVAL;
}

static int lya_del_station(struct wiphy *w, struct wireless_dev *wd,
			   struct station_del_parameters *p)
{
	return wd && wd->netdev ? wal_cfg80211_del_station(w, wd->netdev, p) : -EINVAL;
}

static int lya_change_station(struct wiphy *w, struct wireless_dev *wd, const u8 *mac,
			      struct station_parameters *p)
{
	return wd && wd->netdev ? wal_cfg80211_change_station(w, wd->netdev, mac, p) : -EINVAL;
}

static int lya_get_station(struct wiphy *w, struct wireless_dev *wd, const u8 *mac,
			   struct station_info *info)
{
	return wd && wd->netdev ? wal_cfg80211_get_station(w, wd->netdev, mac, info) : -EINVAL;
}

static int lya_dump_station(struct wiphy *w, struct wireless_dev *wd, int idx,
			    u8 *mac, struct station_info *info)
{
	return wd && wd->netdev ? wal_cfg80211_dump_station(w, wd->netdev, idx, mac, info) : -EINVAL;
}

static int lya_remain_on_channel(struct wiphy *w, struct wireless_dev *wd,
				 struct ieee80211_channel *chan, unsigned int duration,
				 u64 *cookie, const u8 *peer)
{
	if (peer)
		return -EOPNOTSUPP;
	return wal_cfg80211_remain_on_channel(w, wd, chan, duration, cookie);
}

static int lya_set_bitrate_mask(struct wiphy *w, struct net_device *dev,
				unsigned int link, const u8 *peer,
				const struct cfg80211_bitrate_mask *mask)
{
	if (link != 0)
		return -EINVAL;
	return wal_cfg80211_set_bitrate_mask(w, dev, peer, mask);
}

static void lya_mgmt_registrations(struct wiphy *w, struct wireless_dev *wd,
				   struct mgmt_frame_regs *upd)
{
	/* Huawei's original management registration callback was a no-op. */
}
