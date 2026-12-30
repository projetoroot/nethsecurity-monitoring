#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Activate one isolated Telegraf exec input; leave native config/history alone."""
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
import metrics

BASE=Path(__file__).resolve().parent
CONFIG=Path("/etc/telegraf.conf.d/projeto-root-energy.conf")
STATE=Path("/mnt/data/nethsecurity-temperature/apk-gerencia/installed.json")
ROOT=Path("/")
VM="http://127.0.0.1:8428"


def run(*args,timeout=45):
    p=subprocess.run(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    if p.returncode:
        raise RuntimeError(str(args[0])+" falhou: "+p.stderr[-1200:]+p.stdout[-600:])
    return p.stdout


def require_root():
    if os.geteuid()!=0:
        raise RuntimeError("Execute como root.")


@contextlib.contextmanager
def lock():
    require_root()
    collector.prepare_run()
    fd=os.open(str(collector.RUN/"activation.lock"),os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_base():
    manifest=json.loads((BASE/"base-manifest.json").read_text())
    state=json.loads(STATE.read_text())
    if (STATE.parent/"dashboard-upgrade-pending.json").exists():
        raise RuntimeError("Atualização da integração base pendente.")
    if state.get("phase")!="installed":
        raise RuntimeError("Atualize e ative o pacote térmico 1.0.11 primeiro.")
    for path,hashes in manifest["files"].items():
        active=ROOT/path
        if active.is_symlink() or not active.is_file() or digest(active.read_bytes())!=hashes["patched"] or state["expected"].get(path)!=hashes["patched"]:
            raise RuntimeError("Integração base ausente ou divergente: /"+path)
    for path,sha in manifest["guards"].items():
        if (ROOT/path).is_symlink() or digest((ROOT/path).read_bytes())!=sha:
            raise RuntimeError("Arquivo de referência incompatível: /"+path)


def template():
    return (BASE/"telegraf.conf").read_bytes()


def templates():
    return {"json":template(),
            "json_v2":(BASE/"telegraf-json-v2.conf").read_bytes(),
            "influx":(BASE/"telegraf-legacy.conf").read_bytes()}


def config_format():
    if CONFIG.is_symlink():
        raise RuntimeError("Configuração é link simbólico; não será modificada.")
    if not CONFIG.exists(): return None
    raw=CONFIG.read_bytes()
    for name,content in templates().items():
        if raw==content: return name
    raise RuntimeError("Configuração externa/modificada, não será sobrescrita: "+str(CONFIG))


def config_active():
    return config_format() is not None


def atomic_config(content):
    fd,tmp=tempfile.mkstemp(prefix=".pr-energy-",dir=CONFIG.parent)
    try:
        with os.fdopen(fd,"wb") as file:
            os.fchmod(file.fileno(),0o644)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp,CONFIG)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def validate_probe(result):
    # Check the actual Telegraf metric, not just the parser's exit code.
    for line in result.splitlines():
        metric=line.removeprefix("> ").strip()
        head, sep, fields=metric.partition(" ")
        if not sep or head.split(",")[0]!="pr_energy": continue
        tags=set(head.split(",")[1:])
        if not {"domain=package","influxdb_db=os-metrics"}.issubset(tags): continue
        keys={f.split("=",1)[0] for f in fields.split(" ",1)[0].split(",")}
        if {"power_w","energy_j","seconds"}.issubset(keys): return
    raise RuntimeError("O teste exec não retornou a métrica pr_energy completa com domínio package.")


def preflight(preferred=None):
    # Probe first, before touching Telegraf's live configuration. The
    # customized OpenWrt build may omit some parsers entirely.
    options=templates()
    order=[p for p in (preferred,"json","json_v2","influx") if p in options]
    errors=[]
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"probe.conf"
        for name in dict.fromkeys(order):
            content=options[name].decode()
            content=content.replace('collector.py --format json"]','collector.py --format json --probe"]')
            content=content.replace('collector.py"]','collector.py --probe"]')
            if "--probe" not in content:
                raise RuntimeError("Template de coleta inválido")
            path.write_text(content)
            try:
                result=run("telegraf","--config",str(path),"--test",timeout=25)
                validate_probe(result)
                print("Telegraf: leitura RAPL confirmada com parser "+name+".",flush=True)
                return name
            except Exception as exc:
                errors.append(name+": "+str(exc))
                print("Parser "+name+" não passou no teste.",flush=True)
    raise RuntimeError("Nenhum parser exec passou no teste.\n"+"\n".join(errors))


def fresh(since):
    try:
        data=metrics.query(VM,"timestamp(pr_energy_power_w"+metrics.PACKAGE+")")
        vals=[float(s["value"][1]) for s in data if s.get("metric",{}).get("domain")=="package"]
        now=time.time()
        return len(vals)==1 and max(since-1,now-40)<=vals[0]<=now+5 and metrics.current(VM)["package_w"] is not None
    except Exception: return False


def wait_fresh(since,seconds):
    end=time.monotonic()+seconds
    t=time.monotonic()
    while time.monotonic()<end:
        if not config_active():
            raise RuntimeError("O arquivo de coleta não permaneceu ativo.")
        if fresh(since): return True
        if time.monotonic()>=t:
            print("Aguardando amostras RAPL no VictoriaMetrics...",flush=True)
            t=time.monotonic()+10
        time.sleep(2)
    return False


def restart_telegraf():
    print("Recarregando o coletor Telegraf nativo.",flush=True)
    run("/etc/init.d/telegraf","restart",timeout=45)


def print_current():
    data=metrics.current(VM)
    for key,label in (("package_w","Pacote CPU/SoC"),("core_w","Núcleos (incluídos)")):
        val=data[key]
        print(label+": "+(f"{val:.3f} W" if val is not None else "sem amostra recente"))
    return data


def activate():
    with lock():
        validate_base()
        prior=config_format()
        if prior and fresh(time.time()-40):
            print("Coleta já ativa (parser "+prior+").")
            print_current()
            return
        selected=preflight(prior)
        begin=time.time()
        changed=False
        try:
            if selected!=prior:
                atomic_config(templates()[selected])
                changed=True
            if not wait_fresh(begin,40):
                restart_telegraf()
                if not wait_fresh(begin,55):
                    raise RuntimeError("Coleta RAPL não confirmada no VictoriaMetrics.")
        except BaseException:
            # Roll back only our own fragment. A previous working format, if
            # any, is restored byte-for-byte rather than removed.
            if changed and config_format()==selected:
                if prior: atomic_config(templates()[prior])
                else: CONFIG.unlink()
                try: restart_telegraf()
                except Exception as exc: print("AVISO: confira Telegraf:",exc,file=sys.stderr)
            raise
        print("Coleta de energia ativada (parser "+selected+"). Atualize o navegador.",flush=True)
        print_current()


def deactivate():
    with lock():
        if not config_active():
            print("Coleta de energia já desativada.")
            return
        CONFIG.unlink()
        # Ensure that no old input keeps invoking a package-owned script.
        restart_telegraf()
        print("Coleta desativada; histórico preservado no VictoriaMetrics.")


def status():
    validate_base()
    selected=config_format()
    active=selected is not None
    print("Parser:",selected or "não selecionado")
    print("Estado:","ativo" if active else "inativo")
    print("Fonte: Intel RAPL, pacote CPU/SoC. Não é o consumo total na tomada.")
    for d,info in collector.zones().items():
        print(d,info["name"],"faixa do contador:",info["range_uj"],"µJ")
    if active:
        print_current()
    if active and not fresh(time.time()-40):
        raise RuntimeError("Nenhuma medição recente de energia no VictoriaMetrics.")


def probe():
    data=collector.probe()
    for d,v in data.items():
        print(f"{d}: {v['power_w']:.3f} W em {v['seconds']:.2f} s")
    print("Amostra independente; não gravada nas métricas.")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",nargs="?",default="status",choices=("activate","deactivate","status","probe","diagnose"))
    action=parser.parse_args().action
    try:
        {"activate":activate,"deactivate":deactivate,"status":status,"probe":probe,"diagnose":preflight}[action]()
        return 0
    except Exception as exc:
        print("Projeto Root Energy: ERRO:",exc,file=sys.stderr)
        return 1


if __name__=="__main__": sys.exit(main())
