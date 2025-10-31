# VPN Watchdog System Documentation

This system is designed to ensure reliable, continuous access to [https://www.courts.mo.gov/cnet/welcome.do](https://www.courts.mo.gov/cnet/welcome.do) by:

* Connecting to Mullvad VPN using WireGuard
* Routing only Missouri courts traffic through the VPN (split-tunnel)
* Automatically rotating VPN profiles if the court site is unreachable
* Sending an email alert via Brevo if all profiles fail
* Running this check every 5 minutes using systemd timer

---

## Directory Structure & File Roles

### `/etc/wireguard/profiles/`

**Contains WireGuard config files** from Mullvad:

* `us-txc-wg-001.conf`
* `us-txc-wg-002.conf`
* `us-atl-wg-001.conf`
* `us-atl-wg-002.conf`

Each file:

* Is patched to contain: `AllowedIPs = 168.166.59.0/24`
* Defines connection to a specific Mullvad server

---

### `/etc/wireguard/pia.conf`

**The active WireGuard config.**

* Created by copying one of the staged profiles during connection.
* Used by `wg-quick up pia` and `wg-quick down pia`.

---

### `/usr/local/bin/connect_vpn.sh`

**VPN profile activation helper.**

Runs:

* `wg-quick down pia`
* Copies the selected config file to `/etc/wireguard/pia.conf`
* `wg-quick up pia`

Usage:

```bash
sudo /usr/local/bin/connect_vpn.sh us-txc-wg-002.conf
```

---

### `/usr/local/bin/vpn_watchdog.sh`

**Main watchdog script.**

Responsibilities:

1. Test access to the court site.
2. Retry current VPN config.
3. If failed, rotate to fallback configs.
4. Save working config in `/var/run/vpn_current`
5. Send alert via Brevo if none succeed.

Uses:

* Python, `requests`, `dotenv` for Brevo integration

Runs automatically every 5 minutes via systemd timer.

---

### `/var/run/vpn_current`

**Stores the name of the current working VPN config.**

* Read by watchdog on each run.
* Updated only when a new profile is successfully connected.

---

### `~/api/.env`

**Environment variables for email alerts**:

```env
BREVO_API_KEY=xkeysib-...
SMTP_FROM_EMAIL=spencer@casemomonitor.com
```

---

### `/etc/systemd/system/court-monitor.service`

**Systemd service to run the watchdog script**:

```ini
[Service]
Type=oneshot
ExecStart=/usr/local/bin/vpn_watchdog.sh
```

---

### `/etc/systemd/system/court-monitor.timer`

**Systemd timer to run the service every 5 minutes**:

```ini
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
```

---

## Purpose of the System

* Maintain uninterrupted access to Missouri court records.
* Avoid VPN bans or IP blocks by rotating regions.
* Keep scraping and automation scripts running without manual VPN resets.

---

## How to Monitor

Check if the watchdog ran:

```bash
journalctl -u court-monitor.service --since "10 minutes ago"
```

Check next run time:

```bash
systemctl list-timers | grep court-monitor
```

---

## How to Manually Rotate Profiles

To change the current profile:

```bash
echo "us-atl-wg-002.conf" | sudo tee /var/run/vpn_current
sudo /usr/local/bin/vpn_watchdog.sh
```

---

## How to Test Email Alerts

Force a failure:

```bash
echo "bad-profile.conf" | sudo tee /var/run/vpn_current
sudo /usr/local/bin/vpn_watchdog.sh
```

This should trigger fallback attempts and then a Brevo alert to `darrendavidspencer@gmail.com`.

---

## Common Issues

### VPN drops connection

* Check journal: `journalctl -u court-monitor.service`
* Manually restart: `sudo /usr/local/bin/vpn_watchdog.sh`

### Email not sent

* Check that `~/api/.env` exists and has correct Brevo credentials
* Ensure `python3`, `requests`, and `python-dotenv` are installed

### Court site inaccessible

* Check VPN routing: `sudo wg show pia`
* Verify `AllowedIPs = 168.166.59.0/24` is in the active config

---

## Reset and Recover

To reset to a known-good profile:

```bash
echo "us-txc-wg-002.conf" | sudo tee /var/run/vpn_current
sudo /usr/local/bin/connect_vpn.sh us-txc-wg-002.conf
```

Then verify:

```bash
curl -I https://www.courts.mo.gov/cnet/welcome.do
```

---
