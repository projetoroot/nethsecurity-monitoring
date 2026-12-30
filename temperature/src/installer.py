#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Projeto Root. Instalador local para a compilação fornecida de ns-ui 2.33.2-r1."""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import math
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE/"patches"))
from build import patch
MANIFEST = json.loads((BASE/"manifest.json").read_text())
PREVIOUS = json.loads((BASE/"manifest-1.0.2.json").read_text())
AUTH_PREVIOUS = json.loads((BASE/"manifest-1.0.4.json").read_text())
ENERGY_PREVIOUS = json.loads((BASE/"manifest-1.0.5.json").read_text())
NETWORK_PREVIOUS = json.loads((BASE/"manifest-1.0.6.json").read_text())
VLAN_PREVIOUS = json.loads((BASE/"manifest-1.0.7.json").read_text())
FIX_PREVIOUS = json.loads((BASE/"manifest-1.0.8.json").read_text())
ALERT_PREVIOUS = json.loads((BASE/"manifest-1.0.9.json").read_text())
WAN_PREVIOUS = json.loads((BASE/"manifest-1.0.10.json").read_text())
ROOT = Path("/")
STATE = Path("/mnt/data/nethsecurity-temperature/apk-gerencia")
RULE = "etc/vmalert/rules/projeto-root-temperature.yaml"
RPC_PATH = "usr/libexec/rpcd/ns.telegraf"
RPC_NATIVE = {"get-configuration","set-hosts","metrics-history","list-alerts"}
RPC_THERMAL = {"pr-temperature-get","pr-temperature-set"}
RPC_NETWORK_OLD = {"pr-network-get","pr-network-set"}
RPC_NETWORK = RPC_NETWORK_OLD | {"pr-network-availability"}
RPC_WAIT_SECONDS = 90
VM = "http://127.0.0.1:8428"
ALERT = "http://127.0.0.1:8082"
SELECTOR = 'sensors_temp_input{db="os-metrics",chip=~"coretemp.*|soc_dts.*"}'
CPU = 'max(sensors_temp_input{db="os-metrics",chip=~"coretemp.*",feature=~"core_.*"})'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def sha(path):
    return digest(path.read_bytes()) if path.is_file() else None

def run(*args, timeout=45, env=None, input=None):
    out = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, timeout=timeout, env=env, input=input)
    if out.returncode:
        raise RuntimeError(f"{args[0]} falhou ({out.returncode}): {out.stderr[-1000:]} {out.stdout[-1000:]}")
    return out.stdout

def query(expr, span=None):
    if span is None:
        url = VM+"/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    else:
        end = int(time.time())
        url = VM+"/api/v1/query_range?" + urllib.parse.urlencode(
            {"query": expr, "start":end-span,"end":end,"step":max(10,span//120)})
    with urllib.request.urlopen(url, timeout=10) as resp:
        payload = json.loads(resp.read(4*1024*1024))
    if payload.get("status") != "success":
        raise RuntimeError("VictoriaMetrics: consulta sem sucesso")
    return payload["data"]["result"]

def atomic(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".pr-temp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        # Commit directory entry where supported.
        try:
            dfd = os.open(path.parent, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        except OSError: pass
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def write_json(path, obj):
    atomic(path, (json.dumps(obj, indent=2)+"\n").encode(), 0o600)

def require_root():
    if os.geteuid() != 0:
        raise RuntimeError("Execute como root no NethSecurity.")
    with open("/proc/mounts") as f:
        if not any(line.split()[1] == "/mnt/data" for line in f if len(line.split())>1):
            raise RuntimeError("/mnt/data não está montado. Nenhuma alteração foi feita.")
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE.chmod(0o700)

@contextlib.contextmanager
def lock():
    require_root()
    with open(STATE/"lock","a") as f:
        fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def load_state():
    p = STATE/"installed.json"
    return json.loads(p.read_text()) if p.exists() else None

def version():
    out = run("apk","info","-L","ns-ui")
    if not any(line.strip() == MANIFEST["version"]+" contains:" for line in out.splitlines()):
        raise RuntimeError("Versão ns-ui não é a compilação validada: "+out.splitlines()[0])

def check_guards():
    version()
    for p, expected in MANIFEST["guards"].items():
        if sha(ROOT/p) != expected:
            raise RuntimeError("Arquivo de referência incompatível: /"+p)

def compatibility():
    check_guards()
    kinds=[]
    for p, hashes in MANIFEST["files"].items():
        if (ROOT/p).is_symlink():
            raise RuntimeError("Link simbólico inesperado: /"+p)
        got=sha(ROOT/p)
        kind=next((k for k,v in hashes.items() if v==got),"desconhecido")
        if kind=="desconhecido" and got in (PREVIOUS["files"][p]["patched"],AUTH_PREVIOUS["files"][p]["patched"],ENERGY_PREVIOUS["files"][p]["patched"],NETWORK_PREVIOUS["files"][p]["patched"],VLAN_PREVIOUS["files"][p]["patched"],FIX_PREVIOUS["files"][p]["patched"],ALERT_PREVIOUS["files"][p]["patched"]):
            kind="anterior"
        print(f"{kind:14} /{p}")
        kinds.append(kind)
    if any(k=="desconhecido" for k in kinds):
        raise RuntimeError("Arquivo alterado ou atualizado. Não será sobrescrito.")
    return kinds

def validate_rules(path):
    run("vmalert","-dryRun","-rule="+str(path),timeout=30)

class LimitsConflict(RuntimeError):
    pass


def valid_limits(values):
    return (isinstance(values, (list, tuple)) and len(values)==3
            and all(type(v) is int for v in values)
            and 40 <= values[0] < values[1] < values[2] <= 105)


def make_rules(warn, crit, emergency):
    if not valid_limits([warn, crit, emergency]):
        raise ValueError("Use 40 <= atenção < crítico < emergência <= 105 °C.")
    # JSON quoted strings are valid YAML scalars. Fixed queries, no user PromQL.
    groups=[]
    def add(name, expr, dur, sev, pt, en, desc, desc_en):
        groups.extend([
            f"      - alert: {name}", "        expr: "+json.dumps(expr),
            f'        for: "{dur}"', "        labels:",
            f"          severity: {sev}", "          service: host",
            "        annotations:", "          summary_pt: "+json.dumps(pt,ensure_ascii=False),
            "          summary_en: "+json.dumps(en),
            "          description_pt: "+json.dumps(desc,ensure_ascii=False),
            "          description_en: "+json.dumps(desc_en)])
    add("PRHighCpuTemperature",f"({CPU} >= {warn}) and ({CPU} < {crit})","5m","warning",
        "Temperatura elevada da CPU","High CPU temperature",
        "Núcleo mais quente: {{ $value }} °C","Hottest core: {{ $value }} C")
    add("PRCriticalCpuTemperature",f"({CPU} >= {crit}) and ({CPU} < {emergency})","2m","critical",
        "Temperatura crítica da CPU","Critical CPU temperature",
        "Núcleo mais quente: {{ $value }} °C","Hottest core: {{ $value }} C")
    add("PREmergencyCpuTemperature",f"{CPU} >= {emergency}","30s","critical",
        "Emergência térmica da CPU","CPU thermal emergency",
        "Núcleo mais quente: {{ $value }} °C","Hottest core: {{ $value }} C")
    add("PRHardwareThermalAlarm",'sensors_temp_crit_alarm{db="os-metrics",chip=~"coretemp.*"} > 0',"0s","critical",
        "Alarme térmico físico","Hardware thermal alarm",
        "Sensor {{ $labels.feature }} sinalizou alarme.","Sensor {{ $labels.feature }} raised an alarm.")
    # Separate expected sensors: missing one is detectable even if others remain.
    for chip, feature in [("coretemp-isa-0000",f"core_{i}") for i in range(4)]+[
            ("soc_dts0-virtual-0","temp1"),("soc_dts1-virtual-0","temp1")]:
        key = feature if feature.startswith("core_") else chip.split("-")[0]
        expr = f'absent_over_time(sensors_temp_input{{db="os-metrics",chip="{chip}",feature="{feature}"}}[5m])'
        add("PRTemperatureSensorUnavailable_"+key,expr,"0s","warning",
            "Sensor térmico sem dados","Temperature sensor unavailable",
            f"Sem dados há 5 minutos: {key}.",f"No samples for 5 minutes: {key}.")
    return ("# Projeto Root - regras independentes\ngroups:\n  - name: projeto_root_temperature\n"
            '    interval: "30s"\n    eval_alignment: false\n    rules:\n'+"\n".join(groups)+"\n").encode()

def reload_alerts(expected, *, limits=None):
    # On this build, -help explicitly advertises SIGHUP to re-read the glob.
    pid = int(run("pidof","vmalert").split()[0])
    cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0]
    if not cmd.endswith(b"/vmalert"):
        raise RuntimeError("PID não é vmalert.")
    wanted = {}
    if limits is not None:
        # make_rules is our own generated YAML. The expressions are JSON scalars.
        for line in make_rules(*limits).decode().splitlines():
            if line.startswith("      - alert: "):
                name=line.split(": ",1)[1]
            elif line.startswith("        expr: "):
                wanted[name]=json.loads(line.split(": ",1)[1])
    os.kill(pid, signal.SIGHUP)
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        try:
            with urllib.request.urlopen(ALERT+"/api/v1/rules",timeout=3) as r:
                payload=json.loads(r.read())
            groups=[g for g in payload.get("data",{}).get("groups",[]) if g.get("name")=="projeto_root_temperature"]
            if payload.get("status")=="success" and bool(groups)==expected:
                if wanted:
                    observed={r.get("name"):r.get("query",r.get("expr","")) for g in groups for r in g.get("rules",[])}
                    # Match every generated rule expression, allowing whitespace only.
                    normalize=lambda x: "".join(x.split()) if isinstance(x,str) else None
                    if any(normalize(observed.get(n))!=normalize(q) for n,q in wanted.items()):
                        time.sleep(1)
                        continue
                print("vmalert: grupo confirmado pela API.")
                return
        except Exception:
            pass
        time.sleep(1)
    # Some builds return an empty body for /rules; check process, do not claim rules loaded.
    if wanted:
        raise RuntimeError("vmalert não confirmou as novas expressões; alteração rejeitada.")
    run("/etc/init.d/vmalert","status")
    print("AVISO: vmalert ativo, mas a API /api/v1/rules não confirmou o grupo. Confira a aba Alerts/API.")

def archive(paths):
    key=datetime.datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid())+"-"+str(time.time_ns()%1000000)
    folder=STATE/"backups"/key
    folder.mkdir(parents=True,mode=0o700)
    items={}
    for p in paths:
        src=ROOT/p
        if src.is_symlink():
            raise RuntimeError("Recusado link simbólico: /"+p)
        if src.exists():
            raw=src.read_bytes(); mode=stat.S_IMODE(src.stat().st_mode)
            dest=folder/p
            dest.parent.mkdir(parents=True,exist_ok=True)
            atomic(dest,raw,0o600)
            items[p]={"sha":digest(raw),"mode":mode}
        else:
            items[p]=None
    write_json(folder/"backup.json",items)
    print("Backup:",folder)
    return folder,items

def restore(folder, items, expected):
    # Never restore over unknown changes, including upgraded files.
    for p, old in items.items():
        current=sha(ROOT/p)
        if current not in (expected.get(p), old["sha"] if old else None):
            raise RuntimeError("Rollback bloqueado; arquivo modificado externamente: /"+p)
        if old and sha(folder/p)!=old["sha"]:
            raise RuntimeError("Backup corrompido: "+p)
    for p, old in items.items():
        if old:
            atomic(ROOT/p,(folder/p).read_bytes(),old["mode"])
        else:
            (ROOT/p).unlink(missing_ok=True)

def check_auth_helper():
    # Read-only invocation in a child process with a test identity. This does
    # not change the authenticated identity in a live API request.
    env=os.environ.copy()
    env["NS_API_USER"]="root"
    run("python3","-c",
        "from euci import EUci; from nethsec.users import caller_is_superuser; "
        "raise SystemExit(0 if caller_is_superuser(EUci()) else 1)",
        timeout=15,env=env)


def preflight_thermal_rpc(raw):
    """Validate the actual generated script before touching the live rpcd."""
    check_auth_helper()
    with tempfile.TemporaryDirectory() as tmp:
        candidate=Path(tmp)/"ns.telegraf"
        candidate.write_bytes(raw)
        candidate.chmod(0o700)
        signature=json.loads(run(str(candidate),"list",timeout=15))
    if not isinstance(signature,dict) or not (RPC_NATIVE|RPC_THERMAL|RPC_NETWORK)<=set(signature):
        raise RuntimeError("O script candidato não anunciou os métodos esperados.")
    if signature["pr-temperature-get"]!={} or signature["pr-temperature-set"]!={"warning":0,"critical":0,"emergency":0,"previous":[]}:
        raise RuntimeError("Assinatura do RPC térmico incompatível.")
    if signature["pr-network-get"]!={} or signature["pr-network-availability"]!={} or signature["pr-network-set"]!={"settings":[],"previous":[]}:
        raise RuntimeError("Assinatura do RPC de rede incompatível.")
    print("RPC candidato: métodos e autorização nativa validados.",flush=True)


def registered_rpc_methods(timeout=6):
    import re
    signature=run("ubus","-v","list","ns.telegraf",timeout=timeout)
    return set(re.findall(r'^\s*"([^"]+)":',signature,re.MULTILINE))


def network_registration(methods,expect_network):
    wanted=RPC_NETWORK_OLD if expect_network=="legacy" else RPC_NETWORK if expect_network else set()
    return (methods & RPC_NETWORK)==wanted

def has_thermal_registration(expect_network=True):
    try:
        methods=registered_rpc_methods()
        return (RPC_NATIVE|RPC_THERMAL)<=methods and network_registration(methods,expect_network)
    except Exception:
        return False


def wait_rpcd(expect_thermal, *, timeout=RPC_WAIT_SECONDS, expect_network=None):
    if expect_network is None: expect_network=expect_thermal
    """rpcd may scan dozens of executable plugins on a low-power CPU."""
    start=time.monotonic()
    deadline=start+timeout
    next_log=start
    last="objeto ns.telegraf ainda indisponível"
    while time.monotonic()<deadline:
        try:
            methods=registered_rpc_methods(timeout=max(.1,min(6,deadline-time.monotonic())))
            wanted=RPC_NATIVE | (RPC_THERMAL if expect_thermal else set()) | (RPC_NETWORK_OLD if expect_network=="legacy" else RPC_NETWORK if expect_network else set())
            if wanted<=methods and (expect_thermal or not (RPC_THERMAL & methods)) and network_registration(methods,expect_network):
                print(f"rpcd: métodos confirmados após {time.monotonic()-start:.1f} s.",flush=True)
                return
            last="métodos pendentes: "+", ".join(sorted(wanted-methods))
            if not expect_thermal and RPC_THERMAL & methods:
                last="a assinatura anterior ainda contém os métodos térmicos"
        except Exception as exc:
            last=str(exc).strip()[-300:] or type(exc).__name__
        now=time.monotonic()
        if now>=next_log:
            print(f"Aguardando registro de ns.telegraf: {int(now-start)}/{timeout} s.",flush=True)
            next_log=now+10
        remaining=deadline-now
        if remaining>0: time.sleep(min(2,remaining))
    raise RuntimeError(f"rpcd não confirmou os métodos após {timeout} s: {last}")


def refresh_rpcd(expect_thermal, *, expect_network=None):
    print("Reiniciando rpcd uma vez; aguarde o registro dos RPCs.",flush=True)
    # The procd restart itself may need time. No restart loop.
    run("/etc/init.d/rpcd","restart",timeout=60)
    if expect_network is None: wait_rpcd(expect_thermal)
    else: wait_rpcd(expect_thermal,expect_network=expect_network)


def check_thermal_rpc():
    check_auth_helper()
    if not (RPC_NATIVE|RPC_THERMAL|RPC_NETWORK)<=registered_rpc_methods():
        raise RuntimeError("Métodos de configuração térmica não registrados.")


def check_thermal_readback(state):
    # Call after the installer transaction releases its lock.
    data=json.loads(run("ubus","call","ns.telegraf","pr-temperature-get","{}",timeout=15))
    if data.get("limits")!=state["limits"]:
        raise RuntimeError("RPC pr-temperature-get não confirmou os limites armazenados.")
    print("RPC pr-temperature-get: limites confirmados:",data["limits"])


def check_authorization_readback(state):
    # Only GET is used, and the identity applies only to this test child.
    # In the real web request the API owns NS_API_USER; never accept it from JSON.
    for identity,allow in (("root",True),(None,False)):
        env=os.environ.copy()
        if identity is None: env.pop("NS_API_USER",None)
        else: env["NS_API_USER"]=identity
        data=json.loads(run(str(ROOT/RPC_PATH),"call","pr-temperature-get",
                            timeout=15,env=env,input="{}"))
        if data.get("limits")!=state["limits"] or data.get("can_edit") is not allow:
            raise RuntimeError("RPC não confirmou a autorização de leitura para "+("root" if identity else "sem identidade"))
    print("Autorização do RPC confirmada: root autorizado; sem identidade bloqueado.")


def check_rpc():
    end=int(time.time())
    data=json.loads(run("ubus","call","ns.telegraf","metrics-history",json.dumps(
        {"start":end-300,"end":end,"step":30}),timeout=50))
    for k in ("cpu","memory","traffic","temperature","temperature_summary"):
        if k not in data:
            raise RuntimeError(f"RPC metrics-history sem {k}")
    for key in ("temperature", "temperature_summary"):
        chart=data[key]
        labels=chart.get("labels", [])
        datasets=chart.get("datasets", [])
        valid=0
        for dataset in datasets:
            values=dataset.get("data", [])
            if len(values)!=len(labels):
                raise RuntimeError(f"RPC {key}: tamanho das séries diverge dos timestamps.")
            valid += sum(isinstance(v,(int,float)) and math.isfinite(v) for v in values)
        if not labels or not valid:
            raise RuntimeError(f"RPC {key}: nenhum ponto térmico válido no histórico.")
        print(f"RPC {key}: {len(datasets)} séries, {valid} pontos numéricos válidos.")
    print("RPC metrics-history: gráficos nativos e térmicos disponíveis.")
    # dashboard-v2 has other existing service probes that may take time; test system-info.
    data=json.loads(run("ubus","call","ns.dashboard","system-info","{}",timeout=25))
    # system-info returns result wrapper.
    sysinfo=data.get("result",data)
    if "temperature" not in sysinfo or "memory" not in sysinfo:
        raise RuntimeError("RPC system-info não contém os campos esperados")
    if sysinfo["temperature"] and sysinfo["temperature"].get("sensors"):
        print("RPC system-info: temperaturas disponíveis.")
    else:
        print("AVISO: RPC sem temperaturas recentes.")
    
def install(warn,crit,emergency):
    with lock():
        if load_state():
            raise RuntimeError("Já existe instalação gerenciada. Use verificar, limites ou rollback.")
        if compatibility()!=["original"]*len(MANIFEST["files"]):
            raise RuntimeError("Os arquivos não estão todos no estado original.")
        if (ROOT/RULE).exists():
            raise RuntimeError("Já existe regra com o nome reservado.")
        # Verify real query, disk, manifest before writing anything to the system.
        sensors=query('last_over_time('+SELECTOR+'[2m])')
        if not sensors: raise RuntimeError("Nenhum sensor recente disponível.")
        print(f"VictoriaMetrics: {len(sensors)} séries de temperatura.")
        new={}
        for p, hashes in MANIFEST["files"].items():
            raw=patch("/"+p,(ROOT/p).read_bytes())
            if digest(raw)!=hashes["patched"]:
                raise RuntimeError("Hash do patch inválido: /"+p)
            if "/rpcd/" in p: compile(raw,p,"exec")
            new[p]=raw
        preflight_thermal_rpc(new[RPC_PATH])
        new[RULE]=make_rules(warn,crit,emergency)
        with tempfile.TemporaryDirectory() as tmp:
            candidate=Path(tmp)/"temperature.yaml"
            candidate.write_bytes(new[RULE]);validate_rules(candidate)
        folder,items=archive(new)
        expected={p:digest(raw) for p,raw in new.items()}
        state={"backup":str(folder),"items":items,"expected":expected,
               "limits":[warn,crit,emergency],"phase":"installing"}
        write_json(STATE/"installed.json",state)
        try:
            for p,raw in new.items():
                if sha(ROOT/p)!=(items[p]["sha"] if items[p] else None):
                    raise RuntimeError("Arquivo mudou antes de gravar: /"+p)
                atomic(ROOT/p,raw,items[p]["mode"] if items[p] else 0o644)
            validate_rules(Path("/etc/vmalert/rules/*.yaml"))
            refresh_rpcd(True)
            check_thermal_rpc()
            check_rpc()
            reload_alerts(True)
            state["phase"]="installed"
            write_json(STATE/"installed.json",state)
        except BaseException:
            print("Instalação incompleta: restaurando arquivos do backup.")
            restore(folder,items,expected)
            try: refresh_rpcd(False)
            except Exception as e: print("AVISO rpcd:", e)
            if sha(ROOT/RULE) is None:
                try: reload_alerts(False)
                except Exception as e: print("AVISO de recarga:",e)
            (STATE/"installed.json").unlink(missing_ok=True)
            raise
        print("Instalação concluída. Atualize a página no navegador (Ctrl+F5).")

def recover_upgrade(state):
    """Return to the previously active patch after interrupted update."""
    journal=STATE/"dashboard-upgrade-pending.json"
    if not journal.exists():
        return
    pending=json.loads(journal.read_text())
    restore(Path(pending["backup"]),pending["items"],pending["new"])
    state["expected"].update(pending["old"])
    write_json(STATE/"installed.json",state)
    # Migrations from 1.0.2 require re-registration; an auth-only migration
    # keeps exactly the same method names and argument schemas.
    if pending.get("previous_thermal",False):
        if not has_thermal_registration(pending.get("previous_network",False)):
            refresh_rpcd(True,expect_network=pending.get("previous_network",False))
    else:
        refresh_rpcd(False)
    journal.unlink()
    print("Atualização interrompida: versão anterior restaurada.")

def upgrade():
    """Migrate exact known patches from 1.0.2 or 1.0.3/1.0.4."""
    with lock():
        state=load_state()
        if not state or state.get("phase")!="installed":
            raise RuntimeError("Instalação não ativa. Execute install ou rollback conforme o estado.")
        if (STATE/"limits-pending.json").exists():
            raise RuntimeError("Alteração de limites interrompida; execute rollback antes de atualizar.")
        recover_upgrade(state)
        check_guards()
        legacy={p:h["patched"] for p,h in PREVIOUS["files"].items()}
        previous_auth={p:h["patched"] for p,h in AUTH_PREVIOUS["files"].items()}
        previous_energy={p:h["patched"] for p,h in ENERGY_PREVIOUS["files"].items()}
        previous_network={p:h["patched"] for p,h in NETWORK_PREVIOUS["files"].items()}
        previous_vlan={p:h["patched"] for p,h in VLAN_PREVIOUS["files"].items()}
        previous_fix={p:h["patched"] for p,h in FIX_PREVIOUS["files"].items()}
        previous_alert={p:h["patched"] for p,h in ALERT_PREVIOUS["files"].items()}
        previous_wan={p:h["patched"] for p,h in WAN_PREVIOUS["files"].items()}
        new={p:h["patched"] for p,h in MANIFEST["files"].items()}
        expected=state["expected"]
        if set(expected)!=set(new)|{RULE} or set(state["items"])!=set(new)|{RULE}:
            raise RuntimeError("Estado anterior não corresponde ao pacote conhecido; execute rollback.")
        for p,h in MANIFEST["files"].items():
            info=state["items"].get(p)
            if not info or info["sha"]!=h["original"] or sha(Path(state["backup"])/p)!=h["original"]:
                raise RuntimeError("Backup original incompatível ou danificado: /"+p)
        for p,h in expected.items():
            if (ROOT/p).is_symlink() or sha(ROOT/p)!=h:
                raise RuntimeError("Arquivo alterado externamente: /"+p)
        if all(expected[p]==new[p] for p in new):
            print("Patches já atualizados. Conferindo registro dos métodos.")
            try: check_thermal_rpc()
            except Exception:
                refresh_rpcd(True)
                check_thermal_rpc()
            check_rpc()
            return
        previous_network_methods=False
        if all(expected[p]==previous_wan[p] for p in previous_wan):
            old=previous_wan
            previous_thermal=True
            previous_network_methods="legacy"
        elif all(expected[p]==previous_alert[p] for p in previous_alert):
            old=previous_alert
            previous_thermal=True
        elif all(expected[p]==previous_fix[p] for p in previous_fix):
            old=previous_fix
            previous_thermal=True
        elif all(expected[p]==previous_vlan[p] for p in previous_vlan):
            old=previous_vlan
            previous_thermal=True
        elif all(expected[p]==previous_network[p] for p in previous_network):
            old=previous_network
            previous_thermal=True
        elif all(expected[p]==previous_energy[p] for p in previous_energy):
            old=previous_energy
            previous_thermal=True
        elif all(expected[p]==previous_auth[p] for p in previous_auth):
            old=previous_auth
            previous_thermal=True
        elif all(expected[p]==legacy[p] for p in legacy):
            old=legacy
            previous_thermal=False
        else:
            raise RuntimeError("Atualização direta suporta somente os patches íntegros de 1.0.2 até 1.0.10.")
        changed=[p for p in new if old[p]!=new[p]]
        # 1.0.7/1.0.8 -> 1.0.9 changes only the two UI bundles. All four known
        # source/current hashes were already verified above.
        wanted=set(MANIFEST["files"])
        if old in (previous_wan,previous_alert):
            expected_changes={p for p in wanted if p==RPC_PATH or "/assets/" in p}
        elif old in (previous_vlan,previous_fix):
            expected_changes={p for p in wanted if p==RPC_PATH or "/assets/" in p}
        else: expected_changes=wanted
        if set(changed)!=expected_changes:
            raise RuntimeError("Manifesto divergente: alterações fora dos arquivos esperados.")
        replacements={}
        for p in changed:
            raw=patch("/"+p,(Path(state["backup"])/p).read_bytes())
            if digest(raw)!=new[p]:
                raise RuntimeError("Hash de patch inválido: /"+p)
            if "/rpcd/" in p: compile(raw,p,"exec")
            replacements[p]=raw
        preflight_thermal_rpc(replacements[RPC_PATH] if RPC_PATH in replacements else (ROOT/RPC_PATH).read_bytes())
        folder,items=archive(changed)
        journal=STATE/"dashboard-upgrade-pending.json"
        write_json(journal,{"backup":str(folder),"items":items,
            "old":{p:old[p] for p in changed},"new":{p:new[p] for p in changed},
            "previous_thermal":previous_thermal,"previous_network":previous_network_methods})
        try:
            for p in changed:
                if sha(ROOT/p)!=old[p]:
                    raise RuntimeError("Arquivo mudou durante atualização: /"+p)
                atomic(ROOT/p,replacements[p],items[p]["mode"])
            if not previous_thermal:
                refresh_rpcd(True)
            elif not has_thermal_registration():
                refresh_rpcd(True)
            else:
                print("Assinatura RPC preservada: sem reiniciar rpcd.",flush=True)
            check_thermal_rpc()
            check_rpc()
            expected.update({p:new[p] for p in changed})
            write_json(STATE/"installed.json",state)
            journal.unlink()
        except BaseException:
            recover_upgrade(state)
            raise
        print("Integrações opcionais de energia e rede preparadas. Temperaturas, limites, alertas e histórico preservados. Ctrl+F5.")

def rollback():
    if (ROOT/"etc/telegraf.conf.d/projeto-root-network-health.conf").exists() or (ROOT/"etc/vmalert/rules/projeto-root-network-health.yaml").exists():
        raise RuntimeError("Desative ou remova Network Health antes do rollback térmico.")
    if (ROOT/"etc/telegraf.conf.d/projeto-root-energy.conf").exists():
        raise RuntimeError("Desative ou remova o complemento de energia antes do rollback térmico.")
    with lock():
        state=load_state()
        if not state: raise RuntimeError("Não existe instalação gerenciada.")
        recover_upgrade(state)
        journal=STATE/"limits-pending.json"
        if journal.exists():
            pending=json.loads(journal.read_text())
            if sha(ROOT/RULE)==pending["new"]:
                state["expected"][RULE]=pending["new"]
            elif sha(ROOT/RULE)!=pending["old"]:
                raise RuntimeError("Alteração de limites interrompida e regra divergente.")
        restore(Path(state["backup"]),state["items"],state["expected"])
        journal.unlink(missing_ok=True)
        (STATE/"installed.json").unlink()
        refresh_rpcd(False)
        reload_alerts(False)
        print("Arquivos originais restaurados; histórico VictoriaMetrics preservado.")

def limits_state():
    state=load_state()
    if (STATE/"limits-pending.json").exists() or (STATE/"dashboard-upgrade-pending.json").exists():
        raise RuntimeError("Alteração interrompida. Execute rollback ou upgrade antes de alterar limites.")
    if not state or state["phase"]!="installed":
        raise RuntimeError("Instale primeiro.")
    if set(state["expected"]) != set(MANIFEST["files"]) | {RULE}:
        raise RuntimeError("Estado não corresponde ao pacote instalado.")
    if any(state["expected"][p]!=h["patched"] for p,h in MANIFEST["files"].items()):
        raise RuntimeError("Versão anterior ou não reconhecida; conclua a atualização.")
    if any((ROOT/p).is_symlink() or sha(ROOT/p)!=value for p,value in state["expected"].items()):
        raise RuntimeError("Instalação modificada externamente; atualização bloqueada.")
    if not valid_limits(state["limits"]):
        raise RuntimeError("Limites armazenados inválidos.")
    if make_rules(*state["limits"]) != (ROOT/RULE).read_bytes():
        raise RuntimeError("Regra não corresponde aos limites armazenados.")
    return state


def get_limits():
    with lock():
        return limits_state()["limits"][:]


def limits(warn,crit,emergency, *, previous=None):
    values=[warn,crit,emergency]
    if not valid_limits(values):
        raise ValueError("Use 40 <= atenção < crítico < emergência <= 105 °C.")
    with lock():
        state=limits_state()
        if previous is not None and previous!=state["limits"]:
            raise LimitsConflict("Limites alterados em outra sessão.")
        if values==state["limits"]:
            print("Limites já configurados.")
            return
        new=make_rules(*values)
        old=(ROOT/RULE).read_bytes()
        old_limits=state["limits"][:]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"temperature.yaml"; p.write_bytes(new); validate_rules(p)
        folder,_=archive([RULE])
        journal=STATE/"limits-pending.json"
        write_json(journal,{"backup":str(folder),"old":state["expected"][RULE],"new":digest(new)})
        try:
            atomic(ROOT/RULE,new)
            validate_rules(Path("/etc/vmalert/rules/*.yaml"))
            reload_alerts(True,limits=values)
            state["limits"]=values
            state["expected"][RULE]=digest(new)
            write_json(STATE/"installed.json",state)
        except BaseException:
            atomic(ROOT/RULE,old)
            # If recovery cannot be confirmed, keep the journal for rollback.
            reload_alerts(True,limits=old_limits)
            journal.unlink(missing_ok=True)
            raise
        journal.unlink(missing_ok=True)
        print("Limites atualizados.")


def status():
    kinds=compatibility()
    state=load_state()
    if state:
        print("Estado:",state["phase"],"| limites:",state["limits"])
        for p,h in state["expected"].items():
            print("OK" if sha(ROOT/p)==h else "DIVERGENTE","/"+p)
        if state["phase"]=="installed":
            if "anterior" in kinds:
                print("Patch de versão anterior ativo; a atualização ainda não foi concluída.")
                raise RuntimeError("Execute nethsecurity-temperature upgrade com a nova versão.")
            check_thermal_rpc()
            check_rpc()
            check_thermal_readback(state)
            check_authorization_readback(state)
            print("RPC de configuração térmica registrado.")
    else: print("Extensão não instalada.")
    temperatures()

def temperatures():
    rows=query('last_over_time('+SELECTOR+'[2m])')
    if not rows:
        print("Sem dados recentes.")
    vals=[]
    for entry in sorted(rows,key=lambda a:(a["metric"].get("chip",""),a["metric"].get("feature",""))):
        labels=entry["metric"]; value=float(entry["value"][1])
        print(f'{labels.get("chip","?")} / {labels.get("feature","?")}: {value:.1f} °C')
        if labels.get("chip","").startswith("coretemp") and labels.get("feature","").startswith("core_"): vals.append(value)
    if vals: print(f"CPU média {sum(vals)/len(vals):.1f} °C | máxima {max(vals):.1f} °C")

def history():
    rows=query(SELECTOR,3600)
    for item in rows:
        import math
        vals=[float(v) for _,v in item["values"] if math.isfinite(float(v))]
        if vals: print(item["metric"].get("chip"),item["metric"].get("feature"),f"mín={min(vals):.1f}, média={sum(vals)/len(vals):.1f}, máx={max(vals):.1f} °C")
    if not rows: print("Sem dados na última hora.")

def backup():
    with lock(): archive(list(MANIFEST["files"])+[RULE])

def menu():
    actions={"1":compatibility,"2":lambda:install(70,80,90),"3":status,"4":temperatures,
             "5":history,"6":lambda:limits(*map(int,input("Atenção crítico emergência (ex. 70 80 90): ").split())),
             "7":backup,"8":rollback,"9":upgrade}
    while True:
        print("\nProjeto Root | NethSecurity Temperature\n1 Compatibilidade\n2 Instalar gráficos e alertas\n3 Verificar instalação\n4 Temperaturas atuais\n5 Resumo da última hora\n6 Alterar limites\n7 Backup adicional\n8 Rollback / desinstalar\n9 Atualizar para 1.0.11\n0 Sair")
        choice=input("Opção: ").strip()
        if choice=="0": return
        if choice not in actions: continue
        if choice in ("2","6","8","9") and input("Confirmar alteração? Digite SIM: ")!="SIM":
            continue
        try: actions[choice]()
        except Exception as e: print("ERRO:",e)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",nargs="?",default="menu",choices=["menu","check","install","status","temperatures","history","limits","backup","rollback","uninstall","upgrade"])
    parser.add_argument("--warning",type=int,default=70)
    parser.add_argument("--critical",type=int,default=80)
    parser.add_argument("--emergency",type=int,default=90)
    a=parser.parse_args()
    actions={"menu":menu,"check":compatibility,"install":lambda:install(a.warning,a.critical,a.emergency),
             "status":status,"temperatures":temperatures,"history":history,"limits":lambda:limits(a.warning,a.critical,a.emergency),
             "backup":backup,"rollback":rollback,"uninstall":rollback,"upgrade":upgrade}
    try:
        actions[a.action]()
    except Exception as e:
        print("ERRO:",e,file=sys.stderr);return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
