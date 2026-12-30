# Projeto Root | NethSecurity Monitoring

CPU temperature and Intel RAPL power/energy telemetry directly in the NethSecurity Dashboard and Monitoring > Metrics.

[Português (Brasil)](README.md) | **English**

This unofficial community extension uses NethSecurity's existing Telegraf, VictoriaMetrics and vmalert stack. It does not require an external monitoring server or Grafana.

- Official NethSecurity website: <https://www.nethsecurity.org/>
- Official NethSecurity repository: <https://github.com/NethServer/nethsecurity>
- Projeto Root: <https://github.com/projetoroot>

## Packages and compatibility

| Package | Version | APK | SHA-256 |
| --- | --- | --- | --- |
| Temperature | 1.0.6-r0 | [Download](packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256) |
| Energy | 1.0.1-r0 | [Download](packages/projeto-root-nethsecurity-energy-1.0.1-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256) |

Validated on **NethSecurity 8.9.0, ns-ui 2.33.2-r1, x86_64, apk-tools 3.0.5**, using a customized Telegraf 1.40.4 build and an Intel Celeron J1900 (kernel 6.12.112). Hash checks restrict installation to the specific verified UI build; other versions and sensor layouts are not supported by this release. Python 3, ubus, VictoriaMetrics, vmalert and a mounted persistent `/mnt/data` are required.

Temperature provides a compact summary, thermal charts, alerts and editable limits. Energy is optional and depends on active Temperature 1.0.6-r0. It shows package and core power in watts and historical package energy per completed time interval in Wh. The core domain is included in the package domain: **do not add them together**. RAPL does not measure whole-appliance wall power or electricity cost.

## Installation

Run the commands as root over SSH. Keep a separate SSH session and a current firewall configuration backup. An installation may reload rpcd, vmalert and/or Telegraf, temporarily interrupting web administration. No new listening ports or firewall rules are required.

Check compatibility and sensors:

```sh
uname -m
apk --version
apk info -L ns-ui | head -1
grep ' /mnt/data ' /proc/mounts
apk add lm-sensors
sensors
```

Ensure recent sensor metrics are available in VictoriaMetrics. For Energy, verify that the RAPL package counter is readable:

```sh
cat /sys/class/powercap/intel-rapl:0/name
cat /sys/class/powercap/intel-rapl:0/energy_uj
cat /sys/class/powercap/intel-rapl:0/max_energy_range_uj
```

Download both APKs and SHA-256 files from the table and copy them to `/mnt/data` via SSH/SCP/SFTP.

> [!WARNING]
> These release APKs are unsigned. Verify the file hashes against a trusted source. A checksum is not a cryptographic publisher signature. Use `--allow-untrusted` only for the specific verified local APKs; keep repository signature verification enabled.

### Temperature first

```sh
cd /mnt/data
sha256sum -c projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256 && \
apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.6-r0.apk && \
nethsecurity-temperature status
```

Do not continue if installation or status reports an error. Refresh the web browser using Ctrl+F5.

### Optional Energy

```sh
sha256sum -c projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256 && \
apk add --allow-untrusted ./projeto-root-nethsecurity-energy-1.0.1-r0.apk && \
nethsecurity-energy status
```

The activation tests the local RAPL counter and supported parsers before installing the Telegraf fragment. The verified target selected `json_v2`. It waits for recent metrics to reach VictoriaMetrics and restarts Telegraf only when needed. Refresh the web interface and wait for historical samples to accumulate.

## Usage

- **Dashboard > System**: compact temperature summary and, when Energy is active, package/core power.
- **Monitoring > Metrics > Charts**: sensor temperatures, mean/maximum CPU and SoC temperature, average power and interval energy. Use the built-in time selector (up to 7 days). Hover over the lines to see series labels and values; there is no permanent colored legend.
- **Monitoring > Metrics > Alerts**: native pending/firing alert list. Default thresholds are attention 70 °C for 5 min, critical 80 °C for 2 min and emergency 90 °C for 30 s. The reference sensor availability and hardware alarm rules are also evaluated.
- **Monitoring > Metrics > Configuração térmica**: authorized superusers can edit strictly increasing integer thresholds between 40 and 105 °C. Save to apply; the defaults button merely loads the default values into the form.

Temperature thresholds are preventive settings, not CPU manufacturer limits. External alert delivery depends on existing notifier configuration. Energy samples are collected every 10 seconds; missing intervals are not replaced with zeros or extrapolated. Interval Wh can be partial when samples are missing.

```sh
nethsecurity-temperature
nethsecurity-temperature status
nethsecurity-temperature check
nethsecurity-temperature temperatures
nethsecurity-temperature history
nethsecurity-temperature backup
nethsecurity-temperature limits --warning 70 --critical 80 --emergency 90

nethsecurity-energy status
nethsecurity-energy probe
nethsecurity-energy diagnose
nethsecurity-energy deactivate
nethsecurity-energy activate
```

## Upgrade

If an intact Temperature APK version 1.0.2 through 1.0.5 is active, use the Temperature installation command to migrate directly to 1.0.6, preserving prior backups, limits and history. For older versions or legacy ZIP installations, use the previous installer to roll back first.

If Energy 1.0.0 is installed or registered after a failed post-install, apply Energy 1.0.1 directly (no Temperature reinstall if 1.0.6 is already active). It corrects the missing input parser in the customized Telegraf build using JSON/JSON v2 preflight checks.

An APK may be registered even if activation failed. Always verify status. After correcting the cause, use the relevant `nethsecurity-temperature install`, `nethsecurity-temperature upgrade` or `nethsecurity-energy activate` command.

## Uninstallation

Uninstall only Energy, preserving Temperature:

```sh
nethsecurity-energy deactivate && \
apk del projeto-root-nethsecurity-energy && \
nethsecurity-temperature status
```

To remove both packages, remove Energy first as above. Then restore the original files explicitly before removing Temperature:

```sh
nethsecurity-temperature rollback && \
apk del projeto-root-nethsecurity-temperature
```

Stop on errors; do not force a rollback over unknown file hashes, or remove package dependencies forcibly. If Temperature never activated, confirm that no patched state remains before removing the inactive package without rollback. Existing VictoriaMetrics history follows native retention. Backups are preserved at `/mnt/data/nethsecurity-temperature/apk-gerencia/backups/`.

Remove both extensions in this order before upgrading NethSecurity or ns-ui.

## Source, testing and contribution

See [Temperature source and documentation](temperature/README.md), [Energy source and documentation](energy/README.md), [architecture](docs/ARQUITETURA.md), [build/publication guide](docs/PUBLICACAO.md), [validation](docs/VALIDACAO.md) and [changelog](CHANGELOG.md). These detailed documents are in Brazilian Portuguese. Original complete vendor UI files are not redistributed.

The user confirmed that the combined extensions worked on the reference firewall, including Energy 1.0.1 with JSON v2. Offline tests do not establish compatibility with other hardware or firmware builds.

## License and author

**Diego Costa | Projeto Root**. Own code: GPL-3.0-or-later; thermal backend integration fragments: GPL-2.0-only. See [license details](LICENSE.md). NethSecurity is a separate project; this extension is not endorsed by Nethesis.

Use repository Issues for feedback. Include relevant sanitized diagnostics and version details; never publish credentials or sensitive infrastructure data.
