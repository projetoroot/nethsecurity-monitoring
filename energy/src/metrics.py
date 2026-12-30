# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only query helpers used by the compatible thermal UI bridge."""
import json
import math
import time
import urllib.parse
import urllib.request

SEL='{db="os-metrics",domain=~"package|core"}'
PACKAGE='{db="os-metrics",domain="package"}'
LABELS={"package":"Pacote (CPU/SoC)","core":"Núcleos (incluídos)"}
EMPTY={"labels":[],"datasets":[]}


def query(vm,expr,span=None):
    params={"query":expr}
    endpoint="/api/v1/query"
    if span:
        params.update(start=span[0],end=span[1],step=span[2])
        endpoint+="_range"
    url=vm.rstrip("/") + endpoint+"?"+urllib.parse.urlencode(params)
    with urllib.request.urlopen(url,timeout=3) as r:
        data=json.loads(r.read(2*1024*1024))
    if data.get("status")!="success":
        raise RuntimeError("Consulta de energia indisponível")
    return data["data"]["result"]


def number(value):
    try: v=float(value)
    except (TypeError, ValueError): return None
    return v if math.isfinite(v) and v>=0 else None


def current(vm):
    out={"package_w":None,"core_w":None}
    try:
        rows=query(vm,"last_over_time(pr_energy_power_w"+SEL+"[35s])")
        # Multiple unexpected series in one domain are not summed.
        for domain in LABELS:
            vals=[number(r.get("value",[None,None])[1]) for r in rows if r.get("metric",{}).get("domain")==domain]
            if len(vals)==1 and vals[0] is not None and vals[0]<=200:
                out[domain+"_w"]=vals[0]
    except Exception: pass
    return out


def chart(rows,start,end,step,domains):
    labels=list(range(start,end+1,step))
    datasets=[]
    for domain in domains:
        matched=[r for r in rows if r.get("metric",{}).get("domain")==domain]
        if len(matched)!=1: continue
        points={int(ts):number(val) for ts,val in matched[0].get("values",[])}
        values=[points.get(ts) for ts in labels]
        if any(v is not None for v in values):
            datasets.append({"label":LABELS[domain],"data":values})
    return {"labels":labels,"datasets":datasets} if datasets else dict(EMPTY)


def history(vm,start,end,step):
    out={"power":dict(EMPTY),"energy":dict(EMPTY)}
    if not (type(start) is int and type(end) is int and type(step) is int
            and 0<=start<=end<=int(time.time())+60
            and end-start<=604800 and step>=5 and (end-start)//step+1<=1500):
        return out
    # Ten-second samples. Use complete, disjoint buckets for Wh, and align
    # timestamps to VM step so native Chart.js fills gaps instead of zeros.
    step=max(step,10)
    first=((start+step-1)//step)*step+step
    last=end-end%step
    if first>last: return out
    span=(first,last,step)
    try:
        # Weighted average of measured W over available samples in each bucket.
        power="sum_over_time(pr_energy_energy_j"+SEL+f"[{step}s])/sum_over_time(pr_energy_seconds"+SEL+f"[{step}s])"
        out["power"]=chart(query(vm,power,span),*span,["package","core"])
    except Exception: pass
    try:
        # Only package energy in Wh; core already included in package.
        energy="sum_over_time(pr_energy_energy_j"+PACKAGE+f"[{step}s])/3600"
        out["energy"]=chart(query(vm,energy,span),*span,["package"])
    except Exception: pass
    return out
