#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Correção temporária, somente na VM sem sensores, para os APKs 1.2.0.

Não modifica APKs, arquivos oficiais, regras de firewall ou rede.
Após aplicar: nethsecurity-temperature install; nethsecurity-network-health activate.
Para reverter: desative Network Health, execute rollback térmico, execute restore.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

INSTALLER = Path("/usr/lib/projeto-root-nethsecurity-temperature/installer.py")
STATE = Path("/mnt/data/nethsecurity-temperature/apk-gerencia")
BACKUP = STATE / "vm-compat-1.2.0" / "installer.original.py"
EXPECTED = "ff3693411ba7e32652cf4c80e30349f3734debe6bdc6b645af89b6e909129a6a"
# Predetermined input hash and exact replacement anchors. No generic bypass.
MARKER = "# PROJETO ROOT VM COMPAT 1.2.0"
PACKAGES = {
    "ns-ui": "2.33.2-r1",
    "projeto-root-nethsecurity-temperature": "1.0.11-r0",
    "projeto-root-nethsecurity-energy": "1.0.6-r0",
    "projeto-root-nethsecurity-network-health": "1.2.0-r0",
}
PROTECTED = (
    Path("/etc/telegraf.conf.d/projeto-root-energy.conf"),
    Path("/etc/telegraf.conf.d/projeto-root-network-health.conf"),
    Path("/etc/vmalert/rules/projeto-root-network-health.yaml"),
    Path("/etc/vmalert/rules/projeto-root-temperature.yaml"),
    STATE / "installed.json",
    STATE / "dashboard-upgrade-pending.json",
    STATE / "limits-pending.json",
    Path("/mnt/data/nethsecurity-temperature/gerencia/installed.json"),
)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def patch(raw):
    if digest(raw) != EXPECTED:
        raise RuntimeError("SHA-256 inesperado do instalador; nenhuma adaptação aplicada.")
    src = raw.decode("utf-8")
    def once(before, after):
        nonlocal src
        if src.count(before) != 1:
            raise RuntimeError("Trecho de instalação não corresponde à versão validada.")
        src = src.replace(before, after, 1)
    once('        if not sensors: raise RuntimeError("Nenhum sensor recente disponível.")',
         '        if not sensors: print("Modo VM: sensores térmicos indisponíveis; sem valores fictícios.")')
    once('        if not labels or not valid:\n            raise RuntimeError(f"RPC {key}: nenhum ponto térmico válido no histórico.")',
         '        if not labels or not valid:\n'
         '            if query("last_over_time("+SELECTOR+"[2m])"):\n'
         '                raise RuntimeError(f"RPC {key}: dados térmicos existentes, mas histórico vazio.")\n'
         '            print(f"RPC {key}: sem dados térmicos reais (modo VM).")')
    start = '    # Separate expected sensors: missing one is detectable even if others remain.\n'
    end = '    return ("# Projeto Root - regras independentes'
    if src.count(start) != 1 or src.count(end) != 1:
        raise RuntimeError("Regras térmicas não correspondem à versão validada.")
    begin = src.index(start)
    stop = src.index(end, begin)
    # Keep all four measured-value/hardware alarms. Disable only the six
    # fixed J1900 sensor-presence rules on this VM. No invented series.
    src = src[:begin] + '    # Modo VM: sensores físicos não são esperados; sem alertas de ausência.\n' + src[stop:]
    once('import argparse\n', MARKER + '\nimport argparse\n')
    compile(src, str(INSTALLER), "exec")
    return src.encode("utf-8")

def require_vm():
    evidence = []
    for p in ("/sys/class/dmi/id/sys_vendor", "/sys/class/dmi/id/product_name",
              "/sys/class/dmi/id/board_vendor", "/proc/cpuinfo"):
        try:
            value = Path(p).read_text(errors="replace").lower()
        except OSError:
            continue
        if any(x in value for x in ("qemu", "kvm", "bochs", "hypervisor")):
            evidence.append(p)
    if not evidence:
        raise RuntimeError("Não consegui confirmar virtualização QEMU/KVM. Não aplique em hardware físico.")

def shell(*args):
    subprocess.run(args, check=True, timeout=180)

def preflight():
    if os.geteuid() != 0:
        raise RuntimeError("Execute como root.")
    if not any(len(line.split()) > 1 and line.split()[1] == "/mnt/data"
               for line in Path("/proc/mounts").read_text().splitlines()):
        raise RuntimeError("/mnt/data não está montado.")
    require_vm()
    for p in (STATE, BACKUP.parent, INSTALLER.parent, INSTALLER):
        if p.is_symlink():
            raise RuntimeError("Link simbólico inesperado: "+str(p))
    for name, version in PACKAGES.items():
        output = subprocess.check_output(["apk", "info", "-L", name], text=True, timeout=30)
        if f"{name}-{version} contains:" not in output.splitlines():
            raise RuntimeError(f"Versão instalada diferente: {name} (esperada {version}).")

def inactive():
    present = [str(p) for p in PROTECTED if p.exists() or p.is_symlink()]
    if present:
        raise RuntimeError("Integração ativa ou estado pendente; não sobrescrevendo: "+", ".join(present))

def check_no_sensors():
    expr = 'last_over_time(sensors_temp_input{db="os-metrics",chip=~"coretemp.*|soc_dts.*"}[2m])'
    url = "http://127.0.0.1:8428/api/v1/query?" + urllib.parse.urlencode({"query":expr})
    with urllib.request.urlopen(url, timeout=10) as response:
        result = json.load(response)
    # Error/no data are not interchangeable: require a successful empty vector.
    if result.get("status") != "success" or result.get("data",{}).get("resultType") != "vector":
        raise RuntimeError("Consulta térmica inconclusiva. Verifique VictoriaMetrics.")
    if result["data"].get("result") != []:
        raise RuntimeError("Há sensores térmicos expostos; use o instalador original.")

def read_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise RuntimeError("Arquivo não regular, não pertence a root ou gravável por terceiros: "+str(path))
        return f.read()

def atomic(path, raw):
    old = path.stat()
    fd, name = tempfile.mkstemp(prefix=".pr-vm-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), stat.S_IMODE(old.st_mode))
            os.fchown(f.fileno(), old.st_uid, old.st_gid)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(name): os.unlink(name)

def apply():
    preflight()
    inactive()
    current = read_regular(INSTALLER)
    candidate = patch(current)
    # The original CLI validates the official version, hashes and guards.
    shell("nethsecurity-temperature", "check")
    check_no_sensors()
    BACKUP.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if BACKUP.parent.stat().st_uid != 0 or BACKUP.parent.stat().st_mode & 0o077:
        raise RuntimeError("Diretório de backup com permissões inesperadas.")
    if BACKUP.exists() or BACKUP.is_symlink():
        if read_regular(BACKUP) != current:
            raise RuntimeError("Backup existente divergente; não sobrescrevendo.")
    else:
        fd = os.open(BACKUP, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(current); f.flush(); os.fsync(f.fileno())
    if read_regular(INSTALLER) != current:
        raise RuntimeError("Instalador mudou durante o preparo.")
    atomic(INSTALLER, candidate)
    try:
        shell("nethsecurity-temperature", "check")
    except BaseException:
        if read_regular(INSTALLER)==candidate:
            atomic(INSTALLER, current)
        raise
    print("Adaptação VM aplicada. Backup:", BACKUP)
    print("Agora execute: nethsecurity-temperature install")
    print("Se concluir: nethsecurity-network-health activate")
    print("Energy permanece inativo. Antes de qualquer upgrade, execute rollback e restore.")

def restore():
    preflight()
    inactive()
    original = read_regular(BACKUP)
    expected_patched = patch(original)
    current = read_regular(INSTALLER)
    if current == original:
        print("Instalador original já presente.")
        return
    if current != expected_patched:
        raise RuntimeError("Instalador atual não corresponde à adaptação; não sobrescrevendo.")
    atomic(INSTALLER, original)
    shell("nethsecurity-temperature", "check")
    print("Instalador original restaurado. Backup preservado:", BACKUP)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("apply","restore"))
    a = p.parse_args()
    try:
        {"apply":apply,"restore":restore}[a.action]()
    except Exception as e:
        print("Projeto Root VM: ERRO:", e, file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
