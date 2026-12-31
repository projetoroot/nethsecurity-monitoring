#!/usr/bin/env python3
"""Diagnóstico somente leitura para Metrics no NethSecurity."""
import json
import math
import subprocess
import time
import sys
from pathlib import Path

lines = []
def log(*values):
    line = " ".join(map(str, values))
    lines.append(line)
    print(line, flush=True)

def summary(key, chart):
    if not isinstance(chart, dict):
        log(key, "tipo:", type(chart).__name__)
        return
    if "labels" not in chart or "datasets" not in chart:
        log(key, "campos:", sorted(chart))
        return
    labels, datasets = chart["labels"], chart["datasets"]
    if not isinstance(labels, list) or not isinstance(datasets, list):
        log(key, "ERRO: labels/datasets não são listas")
        return
    numeric, missing, bad, mismatch = 0, 0, 0, 0
    for ds in datasets:
        if not isinstance(ds, dict) or not isinstance(ds.get("data"), list):
            bad += 1
            continue
        values = ds["data"]
        if len(values) != len(labels):
            mismatch += 1
        for x in values:
            if x is None:
                missing += 1
            elif type(x) in (int, float) and math.isfinite(x):
                numeric += 1
            else:
                bad += 1
    log(key, "| timestamps:", len(labels), "| séries:", len(datasets),
        "| numéricos:", numeric, "| nulos:", missing, "| inválidos:", bad,
        "| séries com comprimento divergente:", mismatch)

def report(data):
    if not isinstance(data, dict):
        log("ERRO: resposta não é objeto JSON"); return
    log("Campos RPC:", ", ".join(sorted(data)))
    for key in ("cpu","load","diskio","disk","processes","memory","packets","connections",
                "temperature","temperature_summary"):
        summary(key, data.get(key))
    for key in ("traffic","latency_quality","network_health","energy"):
        value = data.get(key)
        if isinstance(value, dict):
            log(key, "| itens:",len(value))
            for i, (name, chart) in enumerate(value.items()):
                # Omit host identities/IPs in native traffic and latency charts.
                tag = key + "." + (name if key in ("network_health","energy") else str(i+1))
                if key == "latency_quality" and isinstance(chart, dict):
                    for field in ("latency","quality"):
                        summary(tag+"."+field, chart.get(field))
                else:
                    summary(tag, chart)
        else:
            log(key, "| tipo:", type(value).__name__)

def collect():
    log("===== DIAGNÓSTICO METRICS =====")
    end = int(time.time())
    args = json.dumps({"start":end-1800,"end":end,"step":30})
    log("Janela: 30 minutos, passo: 30 segundos")
    start=time.monotonic()
    try:
        result = subprocess.run(["ubus","call","ns.telegraf","metrics-history",args],
                                text=True, capture_output=True, timeout=90)
        log("Tempo RPC (s):", round(time.monotonic()-start,2),
            "código:", result.returncode, "bytes:",len(result.stdout.encode()))
        if result.returncode:
            log("ERRO: RPC retornou código de falha.")
            return 1
        invalid=[]
        def constant(value):
            invalid.append(value)
            return None
        data=json.loads(result.stdout,parse_constant=constant)
        log("JSON estrito:", "INVÁLIDO" if invalid else "OK")
        if invalid:
            log("Constantes inválidas:", {k:invalid.count(k) for k in sorted(set(invalid))})
        report(data)
        return 0 if not invalid else 2
    except Exception as exc:
        log("ERRO:",type(exc).__name__,str(exc))
        return 1

if __name__=="__main__":
    rc=collect()
    # Fresh text report in current working directory; no change to firewall.
    out=Path.cwd()/"diag-metrics.txt"
    out.write_text("\n".join(lines)+"\n",encoding="utf-8")
    out.chmod(0o600)
    print("Relatório salvo:",out)
    sys.exit(rc)
