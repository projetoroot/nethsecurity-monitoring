#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Single Intel RAPL package; core is a subset, not an additional load."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import stat
import sys
import tempfile
import time

SYS = Path("/sys/class/powercap")
RUN = Path("/var/run/projeto-root-energy")
BOOT = Path("/proc/sys/kernel/random/boot_id")
MAX_GAP = 45.0
MAX_W = 200.0  # sanity bound for this single low-power CPU; not a power cap


def zones():
    # Only canonical, explicitly selected class entries. No recursive traversal
    # of device/subsystem symlinks and no duplicate or parent+child summation.
    result={}
    for domain, entry in (("package","intel-rapl:0"),("core","intel-rapl:0:0")):
        path=SYS/entry
        try:
            name=(path/"name").read_text().strip()
            if (domain=="package" and not name.startswith("package")) or (domain=="core" and name!="core"):
                continue
            limit=int((path/"max_energy_range_uj").read_text())
            energy=int((path/"energy_uj").read_text())
            if limit<=0 or not 0<=energy<=limit:
                continue
            result[domain]={"name":name,"range_uj":limit,"energy_uj":energy}
        except (OSError, ValueError):
            continue
    return result


def snapshot():
    return {"boot":BOOT.read_text().strip(),"mono":time.monotonic(),"zones":zones()}


def samples(old,new):
    if not old or old.get("boot")!=new["boot"]:
        return {}
    try:
        dt=new["mono"]-old["mono"]
    except (TypeError, KeyError):
        return {}
    if not math.isfinite(dt) or not 0.1<=dt<=MAX_GAP:
        return {}
    result={}
    # A loose plausibility bound also excludes ambiguous multiple wraps and
    # prevents a restarted/reset hardware counter from creating spikes.
    for domain,b in new["zones"].items():
        a=old.get("zones",{}).get(domain)
        if not a or a.get("range_uj")!=b["range_uj"] or a.get("name")!=b["name"]:
            continue
        limit=b["range_uj"]
        prev=a.get("energy_uj")
        if type(prev) is not int or not 0<=prev<=limit or limit<=MAX_W*dt*1e6:
            continue
        delta=b["energy_uj"]-prev
        if delta<0:
            delta+=limit
        watts=delta/1e6/dt
        if not 0<=watts<=MAX_W:
            continue
        result[domain]={"power_w":watts,"energy_j":delta/1e6,"seconds":dt}
    return result


def prepare_run():
    RUN.mkdir(parents=True,exist_ok=True,mode=0o700)
    info=RUN.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
        raise RuntimeError("Diretório de estado inseguro: "+str(RUN))


def write_state(path,data):
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".sample-")
    try:
        with os.fdopen(fd,"w") as handle:
            json.dump(data,handle)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def collect():
    prepare_run()
    lockfd=os.open(str(RUN/"sample.lock"),os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(lockfd,"w") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {}
        path=RUN/"sample.json"
        try:
            if path.is_symlink(): raise RuntimeError("Estado é link simbólico")
            old=json.loads(path.read_text())
            if not isinstance(old,dict): old=None
        except (OSError, ValueError):
            old=None
        new=snapshot()
        # Advance even when a gap or invalid counter is detected. Missing is
        # missing, never a synthetic zero or a backfilled sample.
        write_state(path,new)
        return samples(old,new)


def probe():
    a=snapshot()
    if "package" not in a["zones"]:
        raise RuntimeError("Contador RAPL package-0 ou faixa de energia indisponível")
    time.sleep(2)
    data=samples(a,snapshot())
    if "package" not in data:
        raise RuntimeError("Não foi possível obter uma amostra válida do pacote")
    return data


def line_protocol(data):
    return "\n".join("pr_energy,domain="+d+" "+",".join(f"{k}={v:.8f}" for k,v in fields.items())
                     for d,fields in sorted(data.items()))


def json_protocol(data):
    # Emit an empty array when there is no measured interval, not zero values.
    return json.dumps({"samples":[{"domain":d,**fields} for d,fields in sorted(data.items())]},
                      allow_nan=False,separators=(",",":"))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true",help="Amostra de 2 segundos, sem alterar o estado da coleta")
    parser.add_argument("--format", choices=("influx","json"), default="influx")
    args=parser.parse_args()
    try:
        data=probe() if args.probe else collect()
        if args.format=="json": print(json_protocol(data))
        elif data: print(line_protocol(data))
        return 0
    except Exception as e:
        print("Projeto Root Energy: "+str(e)[:250],file=sys.stderr)
        return 1 if args.probe else 0


if __name__=="__main__": sys.exit(main())
