# ITVR Asset Management

Self-hosted IT asset register with finance, warranty/expiry tracking, users and roles, and automatic backups.

## Install (no Python needed)

Installers are attached to each release on GitHub.

- **Windows:** run `ITVR-Asset-Management-Setup-<version>.exe`, start **ITVR Asset Management** from the Start menu and open
  http://localhost:5051. The one-time admin password is shown in the program window. Settings go in `itvr-assets.env`
  in the install folder (Start menu: *ITVR Asset Management settings*). Data is in the `data` folder next to the program.
- **RHEL / Rocky / Alma / Fedora:** `sudo dnf install ./itvr-assets-<version>-1.x86_64.rpm`
- **Debian / Ubuntu:** `sudo apt install ./itvr-assets_<version>_amd64.deb`

The Linux packages install a systemd service that starts straight away. Find the one-time admin password with
`sudo journalctl -u itvr-assets | grep -A3 "First run"`. Settings are in `/etc/itvr-assets/itvr-assets.conf`
(apply with `sudo systemctl restart itvr-assets`). Data is in `/var/lib/itvr-assets` and is kept when you remove the package.

By default only the same computer can connect. To open it to others, set `BIND`, `CERT_FILE` and `KEY_FILE` (HTTPS),
or put a reverse proxy in front and set `TRUST_PROXY=true`.

Recovery tools (Linux): `sudo itvr-assets-manage reset-password <username>`, also `unlock`, `backup`, `restore`.
Windows: `itvr-assets.exe reset-password <username>`.

## Run from source

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python app.py        # http://localhost:5051 (development server)
```

For production use `gunicorn -c gunicorn.conf.py wsgi:application` with ONE worker.

## Build the installers

See `installer/` and `.github/workflows/build-installers.yml`. Push a tag such as `v1.0.0` to build and publish a release.
