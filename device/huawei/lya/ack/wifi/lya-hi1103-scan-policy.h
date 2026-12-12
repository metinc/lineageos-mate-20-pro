/* SPDX-License-Identifier: GPL-2.0-only */
/* The legacy HI1103 wire request has one scan mode for all channels. */
#ifndef LYA_HI1103_SCAN_POLICY_H
#define LYA_HI1103_SCAN_POLICY_H

static bool lya_hi1103_scan_passive(const oal_cfg80211_scan_request_stru *request)
{
    unsigned int i;

    /* cfg80211 specifies zero SSIDs as a passive request. */
    if (!request->n_ssids)
        return true;
    /* There is no per-channel passive bit in the legacy firmware request.
     * Do not transmit probes on any restricted channel in a mixed request. */
    for (i = 0; i < request->n_channels; i++) {
        if (!request->channels[i] ||
            (request->channels[i]->flags & IEEE80211_CHAN_NO_IR))
            return true;
    }
    return false;
}
#endif
