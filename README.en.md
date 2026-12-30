# Projeto Root | NethSecurity Monitoring

**Temperature 1.0.11 · Energy 1.0.6 · Network Health 1.2.0**

[Português (Brasil)](README.md) | English

Community-maintained extensions for the NethSecurity Dashboard and Monitoring > Metrics. Uses the native Telegraf, VictoriaMetrics and vmalert stack, without an external server.

![Thermal and energy dashboard in the previous release](images/Dashbord-Monitoramento.png)

*The screenshot shows the previously published Temperature and Energy interface. Network Health 1.2.0 adds WAN connectivity and network alert settings.*

## Modules and packages

| Package | Version | APK | SHA-256 |
|---|---|---|---|
| Temperature | 1.0.11-r0 | [Download](packages/projeto-root-nethsecurity-temperature-1.0.11-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-temperature-1.0.11-r0.apk.sha256) |
| Energy | 1.0.6-r0 | [Download](packages/projeto-root-nethsecurity-energy-1.0.6-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-energy-1.0.6-r0.apk.sha256) |
| Network Health | 1.2.0-r0 | [Download](packages/projeto-root-nethsecurity-network-health-1.2.0-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-network-health-1.2.0-r0.apk.sha256) |

[Current release checksums](packages/SHA256SUMS) | [Releases](https://github.com/projetoroot/nethsecurity-monitoring/releases)

- **Temperature:** average/max CPU, SoC and hardware-critical limit, individual-sensor history, configurable temperature alerts.
- **Energy:** CPU package/core Intel RAPL readings, power in W and interval energy in Wh. The core domain is included in the package and must not be added to it. RAPL is not whole-appliance electricity consumption or a utility bill estimate.
- **Network Health:** NIC link and health counters, VLAN/bridge/bond topology, LACP member details, IPv4 WAN connectivity, gateway reachability when eligible, RTT, ICMP loss, external DNS checks, estimated availability and configurable vmalert alerts. No LACP is required.

## Compatibility and installation

Reference: NethSecurity 8.9.0, x86_64, ns-ui 2.33.2-r1 (exact checked file hashes), apk-tools 3.0.5, customized Telegraf 1.40.4, VictoriaMetrics, vmalert, Python 3, mounted /mnt/data and compatible temperature sensors. Energy additionally requires Intel RAPL. Operators confirmed 1.2.0 working on the Intel Celeron J1900 reference appliance. Other builds/hardware and all outage scenarios are not fully qualified. APKs are unsigned; only allow explicitly verified local packages from a trusted channel.

Back up configuration and keep SSH from LAN open. Upgrade the three installed packages together. The optional Energy and Network Health packages depend exactly on Temperature 1.0.11-r0.

Run on NethSecurity as root after the updated source files have been published:

    uname -m
    apk --version
    apk info -L ns-ui | head -1
    grep ' /mnt/data ' /proc/mounts
    apk add lm-sensors
    sensors

    mkdir -p /mnt/data/projeto-root-monitoring-1.2.0 &&
    cd /mnt/data/projeto-root-monitoring-1.2.0 &&
    BASE="https://raw.githubusercontent.com/projetoroot/nethsecurity-monitoring/main/packages" &&
    wget -O SHA256SUMS "$BASE/SHA256SUMS" &&
    wget -O projeto-root-nethsecurity-temperature-1.0.11-r0.apk "$BASE/projeto-root-nethsecurity-temperature-1.0.11-r0.apk" &&
    wget -O projeto-root-nethsecurity-energy-1.0.6-r0.apk "$BASE/projeto-root-nethsecurity-energy-1.0.6-r0.apk" &&
    wget -O projeto-root-nethsecurity-network-health-1.2.0-r0.apk "$BASE/projeto-root-nethsecurity-network-health-1.2.0-r0.apk" &&
    sha256sum -c SHA256SUMS &&
    apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk ./projeto-root-nethsecurity-energy-1.0.6-r0.apk ./projeto-root-nethsecurity-network-health-1.2.0-r0.apk

    sleep 35
    nethsecurity-temperature status
    nethsecurity-energy status
    nethsecurity-network-health status
    nethsecurity-network-health alerts

For a partial installation, fetch each selected APK and its individual checksum, verify locally and install the compatible packages together. Do not use the all-package checksum list for a subset of files. Existing add-ons must be upgraded together or explicitly removed before changing the base. rpcd may be restarted once (web login may expire); Telegraf may restart if collection is not confirmed. No network configuration or firewall rules are changed. Reopen the web UI with Ctrl+F5.

## Usage

| Page | Information |
|---|---|
| Dashboard | Compact thermal, energy and network/WAN summaries |
| Monitoring > Metrics > Charts | Sensor, RAPL, link and WAN history |
| Monitoring > Metrics > Network Health | Interfaces, topology, bonds, gateways, current IPv4 WAN tests, availability estimates (24h/7d/30d) |
| Monitoring > Metrics > Configuração térmica | Superuser temperature threshold settings |
| Monitoring > Metrics > Configuração de rede | Superuser network threshold settings |
| Monitoring > Metrics > Alerts | Currently firing alerts from vmalert; external notification depends on the system's existing notifier |

WAN monitoring issues ICMP probes and a DNS A query for google.com via UDP/53 to 1.1.1.1 and 8.8.8.8 per eligible IPv4 WAN, about every 30 seconds. A source address is selected and the kernel route must use the expected interface. Unverified routing or execution errors are unknown, not proof of failure. A WAN is considered reachable if either protocol obtains a valid response; both protocols and both targets must fail to infer external unreachability, or physical link must be down. DNS interception may affect results. It does not test all applications, local DNS, DoH/DoT or HTTPS. Four WANs and four gateways maximum are probed. WAN tests are enabled by default; disable with:

    nethsecurity-network-health set-alerts --wan-enabled 0

Default network alerts: physical link and LACP 60 s; 10 CRC errors/5 min; 3 link drops/10 min; gateway 90 s (optional, enable only for normally responding gateways); WAN unreachability 60 s; average ICMP loss >20% for 120 s; RTT >100 ms for 120 s; external DNS failure 60 s; inconclusive probes 90 s (applicable conditions). Evaluation runs every 30 s; ingestion and detection add delay. In a switch-to-modem outage, firewall NICs or LACP can remain up while WAN reachability fails.

Availability is an estimate from valid observations, with coverage and attempt counts. Periods without samples are not counted as healthy. An observed return means successive known observations changed from down to reachable, not an exact recovery timestamp. Data retention follows the native VictoriaMetrics configuration.

## Removal

To remove Network Health only:

    nethsecurity-network-health deactivate && apk del projeto-root-nethsecurity-network-health

To remove all modules (skip non-installed add-ons):

    nethsecurity-network-health deactivate && apk del projeto-root-nethsecurity-network-health &&
    nethsecurity-energy deactivate && apk del projeto-root-nethsecurity-energy &&
    nethsecurity-temperature rollback && apk del projeto-root-nethsecurity-temperature

Stop if any step fails. Do not force removal or bypass hash guards. Backups and collected history are retained according to the system's existing retention. Remove add-ons and restore the base before an official firmware upgrade; do not assume compatibility with a new UI build.

## Documentation and source

- [Portuguese guide with full configuration and troubleshooting](README.md)
- [Temperature](temperature/README.md), [Energy](energy/README.md), [Network Health](network-health/README.md)
- [Architecture](docs/ARQUITETURA.md), [Build and publication](docs/PUBLICACAO.md), [Validation](docs/VALIDACAO.md)
- [Changelog](CHANGELOG.md), [Contributing](CONTRIBUTING.md), [Licenses](LICENSE.md)

Diego Costa | Projeto Root. Unofficial community project, not affiliated with Nethesis. Own code GPL-3.0-or-later; NethSecurity backend integration fragments GPL-2.0-only as indicated.
