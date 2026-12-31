#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Hotfix experimental dos gráficos, para a VM com a adaptação 1.2.0 ativa.

Reverte os dois usos indevidos de g no render dos módulos opcionais, usando
um alias da função global. Preserva as verificações de integridade, atualiza
os hashes exatos esperados e mantém os backups originais do instalador.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time

BASE = Path("/usr/lib/projeto-root-nethsecurity-temperature")
STATE = Path("/mnt/data/nethsecurity-temperature/apk-gerencia")
STATEFILE = STATE / "installed.json"
JSREL = "www-ns/assets/MetricsView-wg46znQH.js"
JS = Path("/"+JSREL)
GEN = BASE / "patches/build.py"
MANIFESTS = (
    BASE / "manifest.json",
    Path("/usr/lib/projeto-root-nethsecurity-energy/base-manifest.json"),
    Path("/usr/lib/projeto-root-nethsecurity-network-health/base-manifest.json"),
)
OLDJS = "534ac53d4b878d34d8513905eb674274113183329d8a07907dcb89a70a4b985f"
NEWJS = "dc305f2b7ca535a2780638b3c29f5a3dcc340cb6c09547c7288f393b7e527f9c"
OLDGEN = "f9e707716c23e9fd66d90c5ece80d652be86fcd90df7fdcdca7cb9bd15d4882b"
NEWGEN = "e06e4d0194300f176fcdd8f8e24007045f9489f1d1320ce99a3e58b3de21536c"
OLDMAN = "7ff2767b3729d17f819d32f579092dfb3b9ab6630cf17f66e294376b48bdcec9"
NEWMAN = "5c7db52472e7664d0ca51b9e27827fed40f11a824d8163428f6a79f21b00fa58"
OLD = b"],64)):g(``,!0),"
NEW = b"],64)):prEmpty(``,!0),"
VERSIONS = {"ns-ui":"2.33.2-r1",
            "projeto-root-nethsecurity-temperature":"1.0.11-r0",
            "projeto-root-nethsecurity-energy":"1.0.6-r0",
            "projeto-root-nethsecurity-network-health":"1.2.0-r0"}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def exact(raw, old, new, count):
    if raw.count(old) != count:
        raise RuntimeError("Âncora divergente; alteração recusada.")
    return raw.replace(old, new)

def transform(raw, kind, reverse=False):
    pairs = {
        "js": (OLDJS, NEWJS, b"var Z=A(", b"const prEmpty=g;var Z=A("),
        "gen": (OLDGEN, NEWGEN, b"+'var Z=A(')", b"+'const prEmpty=g;var Z=A(')"),
        "manifest": (OLDMAN, NEWMAN, OLDJS.encode(), NEWJS.encode()),
    }
    oldhash, newhash, oldanchor, newanchor = pairs[kind]
    if reverse:
        oldhash,newhash = newhash,oldhash
        oldanchor,newanchor = newanchor,oldanchor
    if sha(raw) != oldhash:
        raise RuntimeError("Hash de entrada divergente: "+kind)
    if kind in ("js","gen"):
        raw = exact(raw, NEW if reverse else OLD, OLD if reverse else NEW, 2)
    raw = exact(raw,oldanchor,newanchor,1)
    if sha(raw) != newhash:
        raise RuntimeError("Hash de saída divergente: "+kind)
    if kind=="gen":
        compile(raw,str(GEN),"exec")
    return raw

def read(path):
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Arquivo ausente/link: "+str(path))
    st=path.stat()
    if st.st_uid!=0 or st.st_mode & 0o022 or not stat.S_ISREG(st.st_mode):
        raise RuntimeError("Permissão insegura: "+str(path))
    return path.read_bytes()

def atomic(path, raw):
    info=path.stat()
    fd,tmp=tempfile.mkstemp(prefix=".pr-charts-", dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),stat.S_IMODE(info.st_mode))
            os.fchown(f.fileno(),info.st_uid,info.st_gid)
            f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def preflight():
    if os.geteuid()!=0: raise RuntimeError("Execute como root.")
    if not any(len(row.split())>1 and row.split()[1]=="/mnt/data"
               for row in Path("/proc/mounts").read_text().splitlines()):
        raise RuntimeError("/mnt/data não está montado.")
    if b"# PROJETO ROOT VM COMPAT 1.2.0" not in read(BASE/"installer.py"):
        raise RuntimeError("Use somente na VM com a adaptação anterior.")
    for path in (STATE, BASE, *[p.parent for p in MANIFESTS], GEN.parent, JS.parent):
        if path.is_symlink(): raise RuntimeError("Diretório simbólico: "+str(path))
    for name,version in VERSIONS.items():
        output=subprocess.check_output(["apk","info","-L",name],text=True,timeout=30)
        if f"{name}-{version} contains:" not in output.splitlines():
            raise RuntimeError("Versão não homologada para este hotfix: "+name)
    if any((STATE/p).exists() for p in ("limits-pending.json","dashboard-upgrade-pending.json")):
        raise RuntimeError("Transação pendente; não sobrescrevendo.")

def apply_or_restore(reverse=False):
    preflight()
    fd=os.open(STATE/"lock",os.O_RDWR|os.O_NOFOLLOW)
    with os.fdopen(fd,"r+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        rawstate=read(STATEFILE)
        state=json.loads(rawstate)
        if state.get("phase")!="installed":
            raise RuntimeError("A integração base não está instalada.")
        # Verify every managed path and each official guard before any write.
        manifest=json.loads(read(MANIFESTS[0]))
        expected=state["expected"]
        if set(expected)!=set(manifest["files"])|{"etc/vmalert/rules/projeto-root-temperature.yaml"}:
            raise RuntimeError("Estado gerenciado inesperado.")
        for name,hashes in manifest["files"].items():
            if expected.get(name)!=hashes["patched"]:
                raise RuntimeError("Manifesto e estado divergem: "+name)
        for name,digest in {**manifest["guards"],**expected}.items():
            if sha(read(Path("/"+name)))!=digest:
                raise RuntimeError("Arquivo gerenciado/guard alterado: "+name)
        targets=[(GEN,"gen"), *[(p,"manifest") for p in MANIFESTS], (JS,"js")]
        previous={}
        candidate={}
        for path,kind in targets:
            raw=read(path)
            previous[path]=raw
            candidate[path]=transform(raw,kind,reverse)
        wanted=NEWJS if reverse else OLDJS
        if expected[JSREL]!=wanted:
            raise RuntimeError("Estado não corresponde à origem esperada.")
        state["expected"][JSREL]=OLDJS if reverse else NEWJS
        previous[STATEFILE]=rawstate
        candidate[STATEFILE]=(json.dumps(state,indent=2)+"\n").encode()
        # Preserve exact pre-transaction bytes for manual recovery if power is lost.
        folder=Path(tempfile.mkdtemp(prefix="charts-hotfix-",dir=STATE))
        for path,raw in previous.items():
            dest=folder/str(path).lstrip("/")
            dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as out:
                out.write(raw); out.flush(); os.fsync(out.fileno())
        receipt=folder/"transaction.json"
        receipt.write_text(json.dumps({str(p):{"old":sha(previous[p]),"new":sha(candidate[p])} for p in previous},indent=2))
        receipt.chmod(0o600)
        print("Backup:",folder,flush=True)
        changed=[]
        try:
            for path,content in candidate.items():
                if read(path)!=previous[path]:
                    raise RuntimeError("Alteração concorrente: "+str(path))
                changed.append(path)
                atomic(path,content)
            for path,content in candidate.items():
                if read(path)!=content: raise RuntimeError("Verificação final falhou: "+str(path))
        except BaseException:
            for path in reversed(changed):
                current=read(path)
                if current==candidate[path]: atomic(path,previous[path])
                elif current!=previous[path]:
                    print("ATENÇÃO: divergência externa; use backup:",folder,file=sys.stderr)
            raise
    print("Hotfix "+("restaurado (versão anterior)" if reverse else "aplicado")+"; hashes verificados.")
    print("Não reinicie serviços. Recarregue Metrics com Ctrl+F5.")
    print("Antes de atualizar: execute fix-charts.py restore, depois deactivate/rollback e restore da adaptação VM.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("apply","restore"))
    a=parser.parse_args()
    try: apply_or_restore(a.action=="restore")
    except Exception as e:
        print("Projeto Root Charts: ERRO:",e,file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
