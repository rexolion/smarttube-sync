# SmartTube Sync

Follow playback from SmartTube on an Android TV or Chromecast with Google TV in a desktop browser or Home Assistant dashboard.

SmartTube Sync reads playback metadata over ADB and plays the same YouTube video independently using the YouTube IFrame API. It does not capture the TV screen, transcode video, or require go2rtc.

## Features

- Automatic video switching, pause/resume, seeking and playback speed synchronization
- Periodic drift correction and configurable playback offset
- Video-only, muted autoplay mode for Home Assistant
- Background-tab pause and resynchronization on return
- Local video ID cache and persistent logcat listener with polling fallback
- Best-effort wireless ADB reconnection via mDNS

## Requirements

- Android TV / Google TV running SmartTube stable (`org.smarttube.stable`)
- Python 3 on a Linux host (e.g. Raspberry Pi)
- Working modern ADB connection to the TV, including wireless debugging pairing if required
- Browser with access to YouTube and the sync server

Tested by the project owner on Chromecast with Google TV HD and Raspberry Pi 5. No third-party Python packages are required.

## Installation

Enable wireless debugging on the TV, pair and connect using the addresses and ports displayed by Android:

```sh
adb pair TV_IP:PAIRING_PORT
adb connect TV_IP:DEBUGGING_PORT
adb devices
```

The pairing and debugging ports are different and may change. Confirm SmartTube is playing and ADB can read its media session and logs:

```sh
adb shell dumpsys media_session
adb logcat -d | grep 'video_id:' | tail
```

Clone and run:

```sh
git clone https://github.com/rexolion/smarttube-sync.git
cd smarttube-sync
ADB="$(command -v adb)" CHROMECAST_HOST=TV_IP python3 server.py
```

Replace TV_IP with the actual TV address. The default ADB executable is `~/bin/adb-modern`, so users with an existing wrapper can simply run `python3 server.py`. The default Chromecast host is 192.168.1.18.

Open `http://SERVER_IP:8095/` and click **Start following TV**.

### Docker-based ADB

If ADB runs inside an existing container named modern-adb, a wrapper can be used:

```sh
mkdir -p ~/bin
cat > ~/bin/adb-modern <<'EOF'
#!/bin/sh
exec docker exec -i modern-adb adb "$@"
EOF
chmod +x ~/bin/adb-modern
```

The container must already have a working ADB installation, persistent pairing keys and network access to the TV.

## Home Assistant

Add a Manual dashboard card with the following YAML, replacing SERVER_IP with the sync server address:

```yaml
type: iframe
url: http://SERVER_IP:8095/?embed=1&offset=0
aspect_ratio: 56.25%
```

Embedded mode hides the standalone interface and starts muted. YouTube controls remain available. If autoplay is blocked, use the retry control. HTTPS dashboards may require an HTTPS reverse proxy for the player.

Positive offsets advance browser playback relative to the TV; negative offsets delay it. The supported range is -30 to +30 seconds.

## Run as a systemd service

Create `/etc/systemd/system/smarttube-sync.service` (replace USER, SERVER_PATH, ADB_PATH and TV_IP):

```ini
[Unit]
Description=SmartTube Sync
After=network-online.target
Wants=network-online.target

[Service]
User=USER
WorkingDirectory=SERVER_PATH
Environment=ADB=ADB_PATH
Environment=CHROMECAST_HOST=TV_IP
ExecStart=/usr/bin/python3 SERVER_PATH/server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

For Docker-based ADB, add `After=docker.service` and ensure the service user can access Docker.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now smarttube-sync
```

## Updates

```sh
cd ~/smarttube-sync
git pull --ff-only
sudo systemctl restart smarttube-sync
```

For manual execution, stop and restart the Python process instead.

## How it works

The Python server reads Android MediaSession state and SmartTube's SabrStream log messages. It exposes playback metadata at `/state`. The browser polls this endpoint and uses the YouTube IFrame API to follow the TV. The TV remains the master player; browser controls do not control the TV.

## Troubleshooting

```sh
curl -s http://localhost:8095/state | python3 -m json.tool
journalctl -u smarttube-sync -f
```

- **Waiting for video ID:** switch videos on the TV to generate fresh SabrStream logs.
- **ADB disconnected:** check wireless debugging, pairing and the current connection port. Automatic reconnection depends on mDNS discovery and existing authorization.
- **Black screen or playback error:** try the standalone player, disable interfering browser extensions temporarily, and check whether the video permits embedding.
- **Autoplay blocked:** click the retry control; browsers may restrict autoplay inside nested iframes.
- **Stale video:** switch videos to refresh the ID. The local cache is best-effort and can be removed from the project directory (`.last-video.json`) while the service is stopped.

## Limitations and security

This is synchronized independent playback, not frame-perfect mirroring. It uses a second internet video stream. YouTube ads, embedding restrictions, buffering and browser policies can affect synchronization. Video identification depends on SmartTube's logging behavior and may not work for every stream. Wireless debugging reconnection is best-effort.

The HTTP service listens on port 8095 on all interfaces and has no authentication. Use it only on a trusted local network; do not expose it directly to the internet. Keep ADB pairing keys and the local video cache private.

## License

Released under the [MIT License](LICENSE).
