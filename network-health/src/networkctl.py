#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Manage only the Network Health collection fragment. Never modify network config."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import collector
import alerts
import metrics

BASE=Path(__file__).resolve().parent
CONFIG=Path("/etc/telegraf.conf.d/projeto-root-network-health.conf")
STATE=Path("/mnt/data/nethsecurity-temperature/apk-gerencia/installed.json")
ROOT=Path("/")
VM="http://127.0.0.1:8428"

def run(*args,timeout=35):
    p=subprocess.run(args,text=True,capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError(str(args[0])+" falhou: "+p.stderr[-1400:]+p.stdout[-600:])
    return p.stdout

def validate_base():
    manifest=json.loads((BASE/"base-manifest.json").read_text())
    state=json.loads(STATE.read_text())
    if state.get("phase")!="installed": raise RuntimeError("Integração base 1.0.11 não está ativa.")
    if (STATE.parent/"dashboard-upgrade-pending.json").exists(): raise RuntimeError("Atualização base pendente.")
    for p,h in manifest["files"].items():
        dest=ROOT/p
        if dest.is_symlink() or state["expected"].get(p)!=h["patched"] or hashlib.sha256(dest.read_bytes()).hexdigest()!=h["patched"]:
            raise RuntimeError("Integração base incompatível: /"+p)
    for p,h in manifest["guards"].items():
        dest=ROOT/p
        if dest.is_symlink() or hashlib.sha256(dest.read_bytes()).hexdigest()!=h:
            raise RuntimeError("Arquivo oficial incompatível: /"+p)

@contextlib.contextmanager
def lock():
    if os.geteuid()!=0: raise RuntimeError("Execute como root.")
    collector.secure_run()
    fd=os.open(collector.RUN/"activation.lock",os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as file:
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def config():
    if CONFIG.is_symlink(): raise RuntimeError("Configuração é link simbólico.")
    if not CONFIG.exists(): return False
    if CONFIG.read_bytes()!=(BASE/"telegraf.conf").read_bytes():
        raise RuntimeError("Configuração externa/modificada: "+str(CONFIG))
    return True

def write_config():
    fd,tmp=tempfile.mkstemp(prefix=".pr-network-",dir=CONFIG.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o644); f.write((BASE/"telegraf.conf").read_bytes())
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp,CONFIG)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def probe():
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"test.conf"
        path.write_text((BASE/"telegraf.conf").read_text().replace('collector.py"]','collector.py --probe"]'))
        output=run("telegraf","--config",str(path),"--test",timeout=25)
    for line in output.splitlines():
        head,sep,fields=line.removeprefix("> ").strip().partition(" ")
        tags=set(head.split(",")[1:])
        if sep and head.split(",")[0]=="pr_network" and "influxdb_db=os-metrics" in tags and any(t.startswith("kind=") for t in tags) and "present=" in fields and "schema=" in fields:
            print("Telegraf: parser json_v2 e coleta confirmados.",flush=True); return
    raise RuntimeError("Telegraf não retornou nenhuma série de interface válida.")

def fresh(since):
    try:
        snap=metrics.current()
        rows=metrics.query(VM,'timestamp(pr_network_revision{db="os-metrics",kind!="gateway"}) and on(db,kind,iface) (pr_network_revision{db="os-metrics",kind!="gateway"} == 120)',recent=True)
        now=time.time()
        expected={(i["name"],i["kind"]) for i in snap.get("interfaces",[])} if snap.get("schema")==2 else set()
        seen={(r["metric"].get("iface"),r["metric"].get("kind")) for r in rows
              if max(since-2,now-60)<=float(r["value"][1])<=now+5}
        return bool(snap.get("available") and expected and expected.issubset(seen))
    except Exception: return False

def wait(since,seconds):
    limit=time.monotonic()+seconds
    while time.monotonic()<limit:
        if not config(): raise RuntimeError("Fragmento de coleta não permaneceu ativo.")
        if fresh(since): return True
        print("Aguardando amostras de rede no VictoriaMetrics...",flush=True); time.sleep(5)
    return False

def restart():
    print("Recarregando somente Telegraf (sem alterar interfaces).",flush=True)
    run("/etc/init.d/telegraf","restart")

def verify_rpc():
    payload=json.loads(run("ubus","call","ns.dashboard","system-info","{}"))
    root=payload.get("result",payload)
    if (not isinstance(root.get("network_health"),dict) or root["network_health"].get("schema")!=2 or not root["network_health"].get("available")) or "temperature" not in root or "energy" not in root:
        raise RuntimeError("RPC não retornou o novo resumo com as extensões existentes.")
    end=int(time.time())
    history=json.loads(run("ubus","call","ns.telegraf","metrics-history",json.dumps({"start":end-300,"end":end,"step":10}),timeout=50))
    if not all(k in history for k in ("cpu","traffic","temperature","energy","network_health")):
        raise RuntimeError("RPC de histórico incompleto.")
    if not isinstance(history["network_health"],dict) or not set(metrics.FIELDS).issubset(history["network_health"]):
        raise RuntimeError("RPC de rede indisponível.")
    # Presence series verified separately; charts may be absent (no bonds or no second counter sample).
    print("RPC Dashboard e Metrics: integração confirmada.")

def verify_alert_rpc():
    settings=alerts.get_settings()
    payload=json.loads(run("ubus","call","ns.telegraf","pr-network-get","{}"))
    if payload.get("ok") is not True or payload.get("settings")!=settings:
        raise RuntimeError("RPC de configuração de rede não confirmou os limites")
    for identity,expected in (("root",True),(None,False)):
        env=os.environ.copy()
        if identity is None: env.pop("NS_API_USER",None)
        else: env["NS_API_USER"]=identity
        res=subprocess.run(["/usr/libexec/rpcd/ns.telegraf","call","pr-network-get"],input="{}",text=True,capture_output=True,env=env,timeout=15)
        if res.returncode or json.loads(res.stdout).get("can_edit") is not expected:
            raise RuntimeError("RPC de configuração de rede não confirmou autorização")
    print("RPC Network Health: limites e autorização confirmados.",flush=True)

def activate():
    with lock():
        validate_base()
        prior=config()
        if prior and fresh(time.time()-60):
            verify_rpc(); alerts.activate(); verify_alert_rpc(); print("Network Health já ativo."); return
        probe(); begin=time.time(); changed=False
        try:
            if not prior: write_config(); changed=True
            if not wait(begin,65):
                restart()
                if not wait(begin,75): raise RuntimeError("Coleta não confirmada no VictoriaMetrics.")
            verify_rpc()
            alerts.activate()
            verify_alert_rpc()
        except BaseException:
            if changed and config():
                # Do not withdraw the collector if recovery of a rule transaction is pending.
                if alerts.read_rule() is not None or (alerts.STATE/"pending.json").exists(): raise
                CONFIG.unlink()
                try: restart()
                except Exception as e: print("AVISO: verifique Telegraf:",e,file=sys.stderr)
            raise
        print("Network Health ativo. Atualize a página com Ctrl+F5.")

def deactivate():
    with lock():
        active=config()
        alerts.deactivate()
        if active:
            CONFIG.unlink()
            restart()
        print("Coleta de rede desativada. Histórico preservado.")

def status():
    validate_base()
    print("Estado:", "ativo" if config() else "inativo")
    if config():
        s=metrics.current()
        if not s.get("available"): raise RuntimeError("Snapshot local indisponível: "+str(s.get("reason")))
        if not fresh(time.time()-60): raise RuntimeError("Snapshot local recente, mas séries atuais incompletas no VictoriaMetrics.")
        for i in s["interfaces"]:
            print(i["name"], i["kind"], "zona="+str(i.get("zone")), "parent="+str(i.get("parent")), "carrier="+str(i["carrier"]), "Mbps="+str(i["speed_mbps"]), "CRC="+str(i["rx_crc_errors"]), "IPs="+",".join(i.get("addresses",[])))
        for b in s["bonds"]:
            print(b["name"],b["status"],"membros ativos:",b["members_active"],"/",b["members_total"],"Mbps:",b["capacity_mbps"])
            if b["lacp"]:
                for member in b["members"]:
                    print(" ",member["name"],"Actor / Partner key:",member["actor_key"],"/",member["partner_key"])
        print("Resumo:",json.dumps(s["summary"]))
        verify_rpc()
        verify_alert_rpc()
        settings=alerts.get_settings()
        if not alerts.loaded(settings): raise RuntimeError("Grupo de alertas não confirmado")
        print("Limites Network Health:",json.dumps(settings))
        for g in s.get("gateway_probes",[]):
            print("Gateway",g["iface"],g["address"],g["state"],"origem:",g.get("source"),"RTT ms:",g.get("rtt_ms"),"motivo:",g.get("reason"))
        for w in s.get("wan",[]):
            print("WAN",w["iface"],w["state"],"perda %:",w.get("loss_pct"),"RTT ms:",w.get("rtt_ms"),"DNS:",w.get("dns_fault"))
            for p in w.get("icmp",[]): print(" ",p["target"],p["state"],"origem:",p.get("source"),"motivo:",p.get("reason"))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",nargs="?",default="status",choices=("activate","deactivate","status","probe","snapshot","alerts","set-alerts"))
    for key in alerts.LIMITS: p.add_argument("--"+key.replace("_","-"),type=int)
    args=p.parse_args();a=args.action
    try:
        if a=="snapshot": print(json.dumps(collector.snapshot(),indent=2,ensure_ascii=False))
        elif a=="alerts":
            d=alerts.get_settings()
            print(json.dumps(d,indent=2))
            if not alerts.loaded(d): raise RuntimeError("Grupo de alertas não confirmado")
        elif a=="set-alerts":
            validate_base()
            old=alerts.get_settings()
            new={k:getattr(args,k) if getattr(args,k) is not None else old[k] for k in alerts.LIMITS}
            print(json.dumps(alerts.set_settings(new,old),indent=2))
        else: {"activate":activate,"deactivate":deactivate,"status":status,"probe":probe}[a]()
        return 0
    except Exception as exc:
        print("Projeto Root Network Health: ERRO:",exc,file=sys.stderr); return 1
if __name__=="__main__": sys.exit(main())
