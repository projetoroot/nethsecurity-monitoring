# SPDX-License-Identifier: GPL-3.0-or-later
"""Canonical configuration in the managed rule file, with journal and readback."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time
import urllib.request

RULE=Path("/etc/vmalert/rules/projeto-root-network-health.yaml")
STATE=Path("/mnt/data/nethsecurity-network-health")
URL="http://127.0.0.1:8082/api/v1/rules"
GROUP="projeto_root_network_health"
PREFIX="# projeto-root-settings: "
LEGACY_LIMITS={"link_seconds":(30,600),"lacp_seconds":(30,600),"crc_count":(1,100000),
        "flap_count":(2,100),"gateway_seconds":(60,600),"gateway_enabled":(0,1),"gateway_alert":(0,1)}
LEGACY_DEFAULTS={"link_seconds":60,"lacp_seconds":60,"crc_count":10,"flap_count":3,
          "gateway_seconds":90,"gateway_enabled":1,"gateway_alert":0}

LIMITS={**LEGACY_LIMITS,"wan_enabled":(0,1),"internet_seconds":(30,600),"loss_pct":(1,99),
        "loss_seconds":(60,900),"latency_ms":(10,2000),"latency_seconds":(60,900),"dns_seconds":(30,600)}
DEFAULTS={**LEGACY_DEFAULTS,"wan_enabled":1,"internet_seconds":60,"loss_pct":20,
          "loss_seconds":120,"latency_ms":100,"latency_seconds":120,"dns_seconds":60}

class Conflict(RuntimeError): pass

def validate_fields(d,limits):
    return (type(d) is dict and set(d)==set(limits) and
            all(type(d[k]) is int and lo<=d[k]<=hi for k,(lo,hi) in limits.items()) and
            not (d["gateway_alert"] and not d["gateway_enabled"]))

def valid(d): return validate_fields(d,LIMITS)
def stored_valid(d): return valid(d) or validate_fields(d,LEGACY_LIMITS)
def modern(d):
    if not stored_valid(d): raise ValueError("Configuração inválida")
    return dict(DEFAULTS,**d)

def legacy_rules(d):
    if not validate_fields(d,LEGACY_LIMITS): raise ValueError("Configuração inválida")
    sel='{db="os-metrics",kind="interface"}'
    bond='{db="os-metrics",kind="bond"}'
    gw='{db="os-metrics",kind="gateway"}'
    watch=f'last_over_time(pr_network_alert_watch{sel}[35s]) == 1'
    items = [
      ("PRNetworkLinkDown",f'last_over_time(pr_network_link_fault{sel}[35s]) == 1',d["link_seconds"],"critical","Link de rede inativo","Network link down","Link sem carrier: {{ $labels.iface }}","No carrier: {{ $labels.iface }}"),
      ("PRNetworkLACPDegraded",f'last_over_time(pr_network_lacp_fault{bond}[35s]) == 1',d["lacp_seconds"],"warning","LACP degradado","LACP degraded","Membros dessincronizados: {{ $labels.iface }}","Unsynchronized members: {{ $labels.iface }}"),
      ("PRNetworkLACPDown",f'last_over_time(pr_network_lacp_fault{bond}[35s]) == 2',d["lacp_seconds"],"critical","LACP sem membros ativos","LACP down","Sem membros sincronizados: {{ $labels.iface }}","No synchronized members: {{ $labels.iface }}"),
      ("PRNetworkCRC",f'(sum_over_time(pr_network_alert_crc_delta{sel}[5m]) >= {d["crc_count"]}) and on(db,kind,iface) ({watch})',30,"warning","Erros CRC de rede","Network CRC errors","{{ $labels.iface }}: {{ $value }} erros RX CRC em 5 min","{{ $labels.iface }}: {{ $value }} RX CRC errors in 5 min"),
      ("PRNetworkLinkFlapping",f'(sum_over_time(pr_network_alert_flap_delta{sel}[10m]) >= {d["flap_count"]}) and on(db,kind,iface) ({watch})',30,"warning","Quedas recorrentes de link","Recurring link drops","{{ $labels.iface }}: {{ $value }} quedas em 10 min","{{ $labels.iface }}: {{ $value }} drops in 10 min"),
      ("PRNetworkGatewayNoReply",f'last_over_time(pr_network_gateway_fault{gw}[45s]) == 1',d["gateway_seconds"],"warning","Gateway sem resposta ICMP","Gateway did not reply to ICMP","{{ $labels.iface }}: sem resposta ICMP; não prova falha de Internet.","{{ $labels.iface }}: no ICMP reply; does not prove Internet outage."),
      ("PRNetworkCollectorMissing",'absent_over_time(pr_network_revision{db="os-metrics",kind!="gateway"}[2m])',30,"warning","Coleta de rede sem dados","Network collector unavailable","Nenhuma amostra de rede recente.","No recent network samples.")
    ]
    return [row for row in items if row[0]!="PRNetworkGatewayNoReply" or d["gateway_alert"]]

def rules(d):
    if validate_fields(d,LEGACY_LIMITS): return legacy_rules(d)
    if not valid(d): raise ValueError("Configuração inválida")
    rows=legacy_rules({k:d[k] for k in LEGACY_LIMITS})
    # Unknown active probes must not look healthy. The collector missing rule is separate.
    gw='{db="os-metrics",kind="gateway"}'
    wan='{db="os-metrics",kind="wan"}'
    if d["gateway_enabled"]:
        rows.append(("PRNetworkGatewayProbeUnknown",f'last_over_time(pr_network_gateway_fault{gw}[75s]) == -1',90,"warning","Teste ICMP do gateway inconclusivo","Gateway ICMP probe inconclusive","{{ $labels.iface }}: teste não confirmou resposta nem falha; verifique a origem e a rota.","{{ $labels.iface }}: ICMP probe could not confirm status."))
    if d["wan_enabled"]:
        rows.extend([
          ("PRNetworkWANUnavailable",f'last_over_time(pr_network_internet_fault{wan}[75s]) == 1',d["internet_seconds"],"critical","WAN sem conectividade externa","WAN connectivity down","{{ $labels.iface }}: ICMP e DNS sem resposta válida nos dois destinos, ou link inativo.","{{ $labels.iface }}: both ICMP and DNS targets failed, or link down."),
          ("PRNetworkWANProbeUnknown",f'last_over_time(pr_network_internet_fault{wan}[75s]) == -1',90,"warning","Teste da WAN inconclusivo","WAN probe inconclusive","{{ $labels.iface }}: rota ou execução inconclusiva.","{{ $labels.iface }}: route or probe inconclusive."),
          ("PRNetworkWANPacketLoss",f'(avg_over_time(pr_network_wan_loss_pct{wan}[2m]) > {d["loss_pct"]}) and on(db,kind,iface) (count_over_time(pr_network_wan_loss_pct{wan}[2m]) >= 3) and on(db,kind,iface) (last_over_time(pr_network_wan_loss_current{wan}[75s]) >= 0)',d["loss_seconds"],"warning","Perda de pacotes WAN","WAN packet loss","{{ $labels.iface }}: perda média ICMP acima do limite.","{{ $labels.iface }}: mean ICMP loss above threshold."),
          ("PRNetworkWANLatency",f'last_over_time(pr_network_wan_rtt_current{wan}[75s]) > {d["latency_ms"]}',d["latency_seconds"],"warning","Latência WAN elevada","High WAN latency","{{ $labels.iface }}: RTT médio acima do limite.","{{ $labels.iface }}: mean RTT above threshold."),
          ("PRNetworkWANDNS",f'last_over_time(pr_network_dns_fault{wan}[75s]) == 1',d["dns_seconds"],"warning","DNS externo sem resposta válida","External DNS failure","{{ $labels.iface }}: nenhum dos dois resolvedores respondeu com sucesso.","{{ $labels.iface }}: both resolvers failed."),
          ("PRNetworkWANDNSUnknown",f'(last_over_time(pr_network_dns_fault{wan}[75s]) == -1) and on(db,kind,iface) (last_over_time(pr_network_internet_fault{wan}[75s]) == 0)',90,"warning","Teste DNS inconclusivo","DNS probe inconclusive","{{ $labels.iface }}: conectividade externa presente, teste DNS não confirmado.","{{ $labels.iface }}: External connectivity present, DNS probe inconclusive."),
        ])
    return rows

def render(d):
    lines=[PREFIX+json.dumps(d,sort_keys=True,separators=(",",":")),"groups:",f"  - name: {GROUP}",'    interval: "30s"',"    eval_alignment: false","    rules:"]
    for name,expr,seconds,sev,pt,en,desc,desc_en in rules(d):
        lines += [f"      - alert: {name}","        expr: "+json.dumps(expr),f'        for: "{seconds}s"',"        labels:",f"          severity: {sev}","          service: host","        annotations:","          summary_pt: "+json.dumps(pt,ensure_ascii=False),"          summary_en: "+json.dumps(en),"          description_pt: "+json.dumps(desc,ensure_ascii=False),"          description_en: "+json.dumps(desc_en)]
    return ("\n".join(lines)+"\n").encode()

def read_rule():
    if RULE.is_symlink(): raise RuntimeError("Regra é link simbólico")
    if not RULE.exists(): return None
    if not RULE.is_file() or RULE.stat().st_size>65536: raise RuntimeError("Regra externa")
    raw=RULE.read_bytes()
    line=raw.decode().splitlines()[0]
    if not line.startswith(PREFIX): raise RuntimeError("Regra externa")
    d=json.loads(line[len(PREFIX):])
    if not stored_valid(d) or render(d)!=raw: raise RuntimeError("Regra modificada externamente")
    return d

def collector_settings():
    try:
        # An interrupted edit must not send unexpected probes.
        if (STATE/"pending.json").exists(): return None
        return read_rule()
    except Exception: return None

def atomic(path,raw,mode=0o600):
    fd,tmp=tempfile.mkstemp(prefix=".pr-net-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        try:
            fd2=os.open(path.parent,os.O_RDONLY)
            try: os.fsync(fd2)
            finally: os.close(fd2)
        except OSError: pass
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def put_json(path,d): atomic(path,(json.dumps(d,sort_keys=True)+"\n").encode())

@contextlib.contextmanager
def lock():
    if os.geteuid()!=0 or not any(l.split()[1]=="/mnt/data" for l in Path("/proc/mounts").read_text().splitlines() if len(l.split())>1):
        raise RuntimeError("Root e /mnt/data montado são necessários")
    STATE.mkdir(mode=0o700,exist_ok=True)
    st=STATE.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=0 or st.st_mode&0o077: raise RuntimeError("Estado não seguro")
    fd=os.open(STATE/"lock",os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);yield

def run(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=30)
    if p.returncode: raise RuntimeError("Falha "+args[0]+": "+p.stderr[-900:]+p.stdout[-500:])
    return p.stdout

def validate(d):
    if d is None: return
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"network.yaml";p.write_bytes(render(d))
        run("vmalert","-dryRun","-rule="+str(p))

def matches(payload,d):
    if payload.get("status")!="success": return False
    groups=[g for g in payload.get("data",{}).get("groups",[]) if g.get("name")==GROUP]
    if d is None: return not groups
    if len(groups)!=1: return False
    observed={r.get("name"):r for r in groups[0].get("rules",[])}
    wanted=rules(d)
    if set(observed)!={r[0] for r in wanted}: return False
    for name,expr,seconds,*_ in wanted:
        raw=observed[name].get("query",observed[name].get("expr"))
        if not isinstance(raw,str) or "".join(raw.split())!="".join(expr.split()): return False
        # Prometheus-compatible API exports duration in seconds.
        duration=observed[name].get("duration")
        if duration is None or str(duration) not in (str(seconds),str(float(seconds)),str(seconds)+"s"): return False
    return True

def loaded(d):
    try:
        with urllib.request.urlopen(URL,timeout=3) as r: return matches(json.loads(r.read(4*1024*1024)),d)
    except Exception: return False

def reload(d):
    pid=int(run("pidof","vmalert").split()[0])
    if Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0]!=b"/usr/bin/vmalert":
        raise RuntimeError("PID não corresponde a vmalert")
    os.kill(pid,signal.SIGHUP)
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        if loaded(d): return
        time.sleep(1)
    raise RuntimeError("vmalert não confirmou o grupo e suas expressões/durações")

def write_rule(d):
    if d is None: RULE.unlink(missing_ok=True)
    else: atomic(RULE,render(d),0o644)

def recover():
    p=STATE/"pending.json"
    if not p.exists(): return
    tx=json.loads(p.read_text())
    old,new=tx["old"],tx["new"]
    if any(v is not None and not stored_valid(v) for v in (old,new)) or read_rule() not in (old,new):
        raise RuntimeError("Transação de alertas divergente; não sobrescrevendo")
    write_rule(old);reload(old);p.unlink()

def apply(old,new):
    if read_rule()!=old: raise Conflict("Regra alterada")
    if old==new:
        if not loaded(new): reload(new)
        return
    validate(new)
    journal=STATE/"pending.json"
    put_json(journal,{"old":old,"new":new})
    try:
        write_rule(new)
        run("vmalert","-dryRun","-rule=/etc/vmalert/rules/*.yaml")
        reload(new)
    except BaseException:
        recover()
        raise
    journal.unlink()

def activate():
    with lock():
        recover()
        old=read_rule()
        new=old
        if new is None:
            saved=STATE/"last-settings.json"
            new=json.loads(saved.read_text()) if saved.exists() else dict(DEFAULTS)
        new=modern(new)
        apply(old,new)
        print("vmalert: alertas Network Health confirmados.",flush=True)

def deactivate():
    with lock():
        recover()
        old=read_rule()
        if old is not None:
            put_json(STATE/"last-settings.json",old)
            apply(old,None)

def get_settings():
    with lock():
        if (STATE/"pending.json").exists(): raise RuntimeError("Atualização de regras pendente")
        d=read_rule()
        if d is None or not valid(d): raise RuntimeError("Alertas não ativos ou aguardando migração")
        return d

def set_settings(new,previous):
    if not valid(new) or not valid(previous): raise ValueError("Configuração inválida")
    with lock():
        recover()
        old=read_rule()
        if old is None: raise RuntimeError("Alertas não ativos")
        if old!=previous: raise Conflict("Configuração alterada")
        apply(old,new)
        return new
