# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only snapshot and VictoriaMetrics history, invoked by the shared bridge."""
import concurrent.futures
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

CACHE=Path("/tmp/projeto-root-network-health/snapshot.json")
SEL='{db="os-metrics"}'
FIELDS={
    "capacity":("capacity_mbps","last", "bond"),
    "members":("members_active","last", "bond"),
    "crc":("crc_delta","sum","interface"),
    "link_failures":("link_down_delta","sum","interface"),
    "logical_rx":("rx","rate","vlan|bridge|bond|virtual"),
    "logical_tx":("tx","rate","vlan|bridge|bond|virtual"),
    "logical_rx_drops":("rx_drop_delta","sum","vlan|bridge|bond|virtual"),
    "gateway_rtt":("gateway_rtt_ms","avg","gateway"),
    "gateway_response":("gateway_response","avg","gateway"),
    "logical_tx_drops":("tx_drop_delta","sum","vlan|bridge|bond|virtual"),
    "wan_availability":("wan_available","avg","wan"),
    "wan_loss":("wan_loss_pct","avg","wan"),
    "wan_latency":("wan_rtt_ms","avg","wan"),
    "wan_dns":("wan_dns_response","avg","wan"),
    "wan_recoveries":("wan_recovered","sum","wan"),
}
def empty(): return {"labels":[],"datasets":[]}

def current(vm=None):
    try:
        raw=json.loads(CACHE.read_text())
        if raw.get("schema")!=2 or raw.get("revision")!=120: return {"available":False,"reason":"old_schema"}
        age=time.time()-raw["timestamp"]
        if not -5<=age<=45: return {"available":False,"reason":"stale"}
        # Do not expose internal monotonic clock or boot id through RPC.
        return {"available":True,"schema":2,"timestamp":raw["timestamp"],"summary":raw["summary"],"sources":raw.get("sources",{}),
                "interfaces":raw["interfaces"],"bonds":raw["bonds"],"wan":[{k:v for k,v in w.items() if k not in ("mono","sampled","identity")} for w in raw.get("wan",[])],"gateway_probes":[{k:v for k,v in g.items() if k not in ("mono","sampled")} for g in raw.get("gateway_probes",[])]}
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return {"available":False,"reason":"missing"}

def query(vm,expr,span=None,*,recent=False):
    params={"query":expr}
    if recent: params["latency_offset"]="1ms"
    endpoint="/api/v1/query"
    if span:
        params.update(start=span[0],end=span[1],step=span[2]); endpoint+="_range"
    url=vm.rstrip("/")+endpoint+"?"+urllib.parse.urlencode(params)
    with urllib.request.urlopen(url,timeout=2) as response:
        obj=json.loads(response.read(2*1024*1024))
    if obj.get("status")!="success": raise RuntimeError("Falha na consulta")
    rows=obj["data"]["result"]
    if not isinstance(rows,list): raise RuntimeError("Resposta desconhecida")
    return rows

def number(v):
    try: v=float(v)
    except (ValueError,TypeError): return None
    return v if math.isfinite(v) and v>=0 else None

def chart(rows,start,end,step):
    labels=list(range(start,end+1,step)); datasets=[]
    # Reject duplicate series for the same identity rather than guessing which is current.
    names={}
    for row in rows:
        name=row.get("metric",{}).get("iface")
        if not isinstance(name,str): continue
        names.setdefault(name,[]).append(row)
    for name,series in sorted(names.items())[:128]:
        if len(series)!=1: continue
        values={int(ts):number(v) for ts,v in series[0].get("values",[])}
        points=[values.get(ts) for ts in labels]
        if any(v is not None for v in points):
            datasets.append({"label":name,"data":points})
    return {"labels":labels,"datasets":datasets} if datasets else empty()

def history(vm,start,end,step):
    out={key:empty() for key in FIELDS}
    if not (type(start) is int and type(end) is int and type(step) is int
            and 0<=start<=end<=int(time.time())+60 and end-start<=604800
            and step>=5 and (end-start)//step+1<=1500): return out
    # Collection is nominally every 10 s; a 30 s minimum reduces
    # empty bins caused by scheduler jitter. Preserve missing data as null.
    step=max(step,30)
    # Align to VM timestamps; buckets do not overlap. Omit first partial bucket.
    first=((start+step-1)//step)*step+step
    last=end-end%step
    if first>last: return out
    def get(item):
        key,(field,method,kind)=item
        window=step if method in ("sum","rate","avg") else 30
        selector='{db="os-metrics",kind'+('=~' if "|" in kind else '=')+'"'+kind+'"}'
        if method=="rate":
            # Time-weighted Mbit/s; each direction has its own valid duration.
            expr=f'sum_over_time(pr_network_{field}_bits_delta{selector}[{window}s])/sum_over_time(pr_network_{field}_seconds{selector}[{window}s])/1e6'
        else:
            expr=f'{method}_over_time(pr_network_{field}{selector}[{window}s])'
        try: return key,chart(query(vm,expr,(first,last,step)),first,last,step)
        except Exception: return key,empty()
    # Independent bounded requests; no long serial delay for the native metrics RPC.
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for key,val in pool.map(get,FIELDS.items()): out[key]=val
    return out

def availability(vm):
    """On-demand availability of actual observations; never treat unobserved time as uptime."""
    windows=(("24h","24h",86400),("7d","7d",604800),("30d","30d",2592000))
    def single(item):
        label,window,seconds=item
        sel='{db="os-metrics",kind="wan"}'
        exprs=(f'avg_over_time(pr_network_wan_available{sel}[{window}])',
               f'count_over_time(pr_network_wan_available{sel}[{window}])',
               f'count_over_time(pr_network_wan_attempt{sel}[{window}])')
        try:
            rows=[query(vm,e) for e in exprs]
            maps=[{r["metric"]["iface"]:number(r["value"][1]) for r in rs} for rs in rows]
            result=[]
            for name,attempt in sorted(maps[2].items())[:32]:
                valid=maps[1].get(name) or 0
                result.append({"iface":name,"percent":maps[0].get(name) if valid else None,
                               "valid":int(valid),"attempts":int(attempt or 0),"coverage_pct":min(100,100*valid/(seconds/30))})
            return label,result
        except Exception: return label,None
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        return dict(pool.map(single,windows))
