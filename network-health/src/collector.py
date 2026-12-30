#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only network snapshot; no commands that change network state."""
import argparse
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path
import topology
import alerts
import gateway
import wan
import concurrent.futures

SYS=Path("/sys/class/net")
BONDS=Path("/proc/net/bonding")
BOOT=Path("/proc/sys/kernel/random/boot_id")
RUN=Path("/tmp/projeto-root-network-health")
CACHE=RUN/"snapshot.json"
NAME=re.compile(r"^[A-Za-z0-9_.:@-]{1,15}$")
REVISION=120
MAX_INTERFACES=128
MAX_BONDS=32
COUNTERS=("rx_crc_errors","rx_errors","tx_errors","rx_dropped","tx_dropped","rx_bytes","tx_bytes")

def read(p):
    try:
        return p.read_text(errors="replace").strip()
    except OSError:
        return None

def number(value, base=10):
    try:
        n=int(value,base)
        return n if n>=0 else None
    except (TypeError, ValueError):
        return None

def integer(p,base=10):
    return number(read(p),base)

def basename(p):
    try:
        return p.resolve(strict=True).name
    except OSError:
        return None

def port_state(value):
    if value is None: return None
    return number(value,16 if value.lower().startswith("0x") else 10)

def parse_bond(text):
    """Separate top-level, active aggregator, and per-member actor/partner PDUs."""
    global_fields={}; active={}; members=[]
    target=global_fields; member=None
    for raw in text.splitlines():
        line=raw.strip()
        if not line: continue
        low=line.lower()
        if low.startswith("slave interface:"):
            name=line.split(":",1)[1].strip()
            if not NAME.fullmatch(name):
                member=None; target={}; continue
            member={"name":name,"actor":{},"partner":{},"fields":{}}
            members.append(member); target=member["fields"]; continue
        if low=="active aggregator info:":
            target=active; continue
        if low.startswith("details actor lacp pdu"):
            target=member["actor"] if member else {}; continue
        if low.startswith("details partner lacp pdu"):
            target=member["partner"] if member else {}; continue
        if ":" in line:
            key,val=line.split(":",1); target[key.strip().lower()]=val.strip()
    return global_fields,active,members

def interface(p, bond=None):
    speed=integer(p/"speed")
    flags=integer(p/"flags",16)
    c=integer(p/"carrier")
    carrier=c if c in (0,1) else None
    return {"name":p.name,"bond":bond,"ifindex":integer(p/"ifindex"),
            "mac":read(p/"address"),"admin_up":None if flags is None else bool(flags&1),
            "carrier":carrier,"operstate":read(p/"operstate"),
            "speed_mbps":speed if speed and carrier==1 else None,
            "duplex":read(p/"duplex") if carrier==1 else None,
            "mtu":integer(p/"mtu"),"driver":basename(p/"device/driver"),
            "carrier_down_count":integer(p/"carrier_down_count"),
            **{key:integer(p/"statistics"/key) for key in COUNTERS}}

def member_ready(member,active_id,port):
    fields=member["fields"]; a=port_state(member["actor"].get("port state")); p=port_state(member["partner"].get("port state"))
    agg=number(fields.get("aggregator id"))
    if fields.get("mii status")=="down" or (port and port["carrier"]==0):
        return False
    if active_id is None or agg is None or a is None or p is None or fields.get("mii status")!="up":
        return None
    # synchronization, collecting, distributing on both ends; matching active aggregator.
    return agg==active_id and (a&0x38)==0x38 and (p&0x38)==0x38 and not ((a|p)&0xC0)

def configured_zones():
    """Resolve direct UCI network-to-zone mapping, never mutate UCI."""
    try:
        from euci import EUci
        u=EUci()
        networks=u.get("network") or {}
        firewall=u.get("firewall") or {}
        devices={}
        for key,n in networks.items():
            if not isinstance(n,dict): continue
            value=n.get("device") or n.get("ifname")
            if isinstance(value,str):
                devices[key]=[v for v in value.split() if NAME.fullmatch(v)]
            elif isinstance(value,(list,tuple)):
                devices[key]=[v for v in value if isinstance(v,str) and NAME.fullmatch(v)]
        mapped={}
        for z in firewall.values():
            if not isinstance(z,dict) or not isinstance(z.get("name"),str): continue
            label=z["name"]
            if not NAME.fullmatch(label): continue
            nets=z.get("network",[])
            if isinstance(nets,str): nets=nets.split()
            if not isinstance(nets,(list,tuple)): continue
            direct=z.get("device",[])
            if isinstance(direct,str): direct=direct.split()
            if isinstance(direct,(list,tuple)):
                for dev in direct:
                    if isinstance(dev,str) and NAME.fullmatch(dev): mapped.setdefault(dev,set()).add(label)
            for net in nets:
                if not isinstance(net,str): continue
                for dev in devices.get(net,[]): mapped.setdefault(dev,set()).add(label)
        return {dev:next(iter(zones)) for dev,zones in mapped.items() if len(zones)==1}
    except Exception: return {}

def kind_for(p,parsed,metadata):
    """Keep old kind=interface for NICs; distinguish logical interfaces."""
    info=metadata.get("links",{}).get(p.name,{})
    li=info.get("linkinfo") or {}
    kind=li.get("info_kind")
    if p.name in parsed or kind=="bond" or (p/"bonding").is_dir(): return "bond",kind
    if kind=="vlan" or p.name in metadata.get("vlan_proc",{}): return "vlan",kind
    if kind=="bridge" or (p/"bridge").is_dir(): return "bridge",kind
    if kind=="dsa" or ((p/"device").exists() and kind not in ("veth","tun","tap","wireguard","dummy","vxlan","macvlan","ipvlan")): return "interface",kind
    return "virtual",kind

def valid_name(v):
    return v if isinstance(v,str) and NAME.fullmatch(v) else None

def network_devices(sysroot):
    # /sys/class/net also contains control attributes such as bonding_masters.
    # A real netdev is a directory (often a symlink) with a positive ifindex.
    return [p for p in sysroot.iterdir()
            if valid_name(p.name) and p.name!="lo" and p.is_dir()
            and (integer(p/"ifindex") or 0)>0]

def lower_names(p):
    try: return sorted({v.name[6:] for v in p.glob("lower_*") if valid_name(v.name[6:])})
    except OSError: return []

def devices_info(p,kind,subkind,metadata,indexes,membership):
    info=metadata.get("links",{}).get(p.name,{})
    li=info.get("linkinfo") or {}
    details=li.get("info_data") or {}
    if not isinstance(details,dict): details={}
    i=interface(p,membership.get(p.name))
    i.update(kind=kind,subtype=subkind,master=valid_name(info.get("master")) or valid_name(basename(p/"master")),
             parent=None,vlan_id=None,bridge_ports=[],bridge_vlan_filtering=None,
             addresses=(metadata.get("addresses") or {}).get(p.name,[]),
             gateways=metadata.get("gateways",{}).get(p.name,[]),
             default_ipv4=p.name in metadata.get("default_ipv4",set()),
             bridge_vlans=(metadata.get("bridge_vlans") or {}).get(p.name,[]) if metadata.get("bridge_vlans") is not None else None)
    if kind=="vlan":
        vlan=metadata.get("vlan_proc",{}).get(p.name,{})
        vid=details.get("id",vlan.get("vlan_id"))
        if type(vid) is int and 0<=vid<=4094: i["vlan_id"]=vid
        lower=lower_names(p)
        parent=valid_name(info.get("link")) or valid_name(vlan.get("parent")) or (lower[0] if len(lower)==1 else None)
        if not parent:
            # iflink on VLAN refers to its underlying device (not used for veth).
            parent=indexes.get(integer(p/"iflink"))
        i["parent"]=parent if parent!=p.name else None
    if kind=="bridge":
        try: ports=sorted(v.name for v in (p/"brif").iterdir() if valid_name(v.name))
        except OSError: ports=lower_names(p)
        i["bridge_ports"]=ports[:MAX_INTERFACES]
        vf=integer(p/"bridge/vlan_filtering")
        if vf not in (0,1): vf=details.get("vlan_filtering")
        i["bridge_vlan_filtering"]=bool(vf) if vf in (0,1) else None
    if kind!="interface":
        # Logical devices must never generate duplicate physical CRC/link counters.
        i["rx_crc_errors"]=None
        i["carrier_down_count"]=None
        i["duplex"]=None
        i["speed_mbps"]=None
    return i

def discover(sysroot=None,bondroot=None,metadata=None):
    sysroot=SYS if sysroot is None else sysroot
    bondroot=BONDS if bondroot is None else bondroot
    metadata={} if metadata is None else metadata
    parsed={}
    if bondroot.is_dir():
        for p in sorted(bondroot.iterdir())[:MAX_BONDS]:
            if NAME.fullmatch(p.name):
                txt=read(p)
                if txt: parsed[p.name]=parse_bond(txt)
    membership={m["name"]:name for name,(_,_,members) in parsed.items() for m in members}
    candidates=network_devices(sysroot)
    kinds={p.name:kind_for(p,parsed,metadata) for p in candidates}
    order={"interface":0,"bond":1,"bridge":2,"vlan":3,"virtual":4}
    candidates.sort(key=lambda p:(order[kinds[p.name][0]],p.name))
    indexes={v:p.name for p in candidates if (v:=integer(p/"ifindex")) is not None}
    interfaces=[devices_info(p,*kinds[p.name],metadata,indexes,membership) for p in candidates[:MAX_INTERFACES]]
    indexed={i["name"]:i for i in interfaces}
    bonds=[]
    for name,(g,a,members) in parsed.items():
        mode=g.get("bonding mode","")
        is_lacp="802.3ad" in mode.lower()
        active_id=number(a.get("aggregator id"))
        rows=[]
        for member in members[:MAX_INTERFACES]:
            m=member["fields"]; port=indexed.get(member["name"])
            ready=member_ready(member,active_id,port) if is_lacp else None
            rows.append({"name":member["name"],"mii":m.get("mii status"),
                         "aggregator_id":number(m.get("aggregator id")),
                         "ready":ready,"speed_mbps":port["speed_mbps"] if port else None,
                         "failure_count":number(m.get("link failure count")),
                         "actor_state":port_state(member["actor"].get("port state")),
                         "partner_state":port_state(member["partner"].get("port state")),
                         "actor_key":number(member["actor"].get("port key")),
                         "partner_key":number(member["partner"].get("oper key",member["partner"].get("port key"))),
                         "actor_churn":m.get("actor churn state"),"partner_churn":m.get("partner churn state")})
        total=len(rows); known=is_lacp and bool(rows) and all(m["ready"] is not None for m in rows)
        active_count=sum(m["ready"] is True for m in rows) if known else None
        cap=sum(m["speed_mbps"] for m in rows if m["ready"] is True) if known and all(m["speed_mbps"] is not None for m in rows if m["ready"] is True) else None
        link=integer(sysroot/name/"carrier")
        status="unknown" if not known else ("down" if active_count==0 else "degraded" if active_count<total else "healthy")
        active_backup="active-backup" in mode.lower()
        active_slave=valid_name(g.get("currently active slave")) if active_backup else None
        # Link-up members are available for standby, not all forwarding.
        ready_links=sum(m["mii"]=="up" for m in rows)
        ready_known=bool(rows) and all(m["mii"] in ("up","down") for m in rows)
        if not is_lacp: status="non_lacp"
        if active_backup:
            if active_slave not in {m["name"] for m in rows}: active_slave=None
            actual=next((m for m in rows if m["name"]==active_slave),None)
            if g.get("mii status")=="down" or (ready_known and ready_links==0): status="down"
            elif actual and actual["mii"]=="up" and ready_known:
                status="healthy" if ready_links==len(rows) else "degraded"
            else: status="unknown"
        bonds.append({"name":name,"mode":mode,"lacp":is_lacp,"status":status,"carrier":link if link in (0,1) else None,
                      "aggregator_id":active_id,"partner_mac":a.get("partner mac address"),
                      "partner_key":number(a.get("partner key")),"actor_key":number(a.get("actor key")),
                      "lacp_rate":g.get("lacp rate"),"hash_policy":g.get("transmit hash policy"),
                      "miimon_ms":number(g.get("mii polling interval (ms)")),
                      "members_total":total,"members_active":active_count,"capacity_mbps":cap,"members":rows,
                      "active_backup":active_backup,"active_slave":active_slave,"members_link_up":ready_links if ready_known else None})
    return interfaces,bonds

def secure_run():
    RUN.mkdir(mode=0o700,exist_ok=True)
    st=RUN.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:
        raise RuntimeError("Diretório de coleta não seguro")

def previous():
    try:
        if CACHE.is_symlink(): return None
        return json.loads(CACHE.read_text())
    except (OSError,ValueError): return None

def snapshot(old=None, *, active_probes=False):
    metadata=topology.inspect()
    interfaces,bonds=discover(metadata=metadata)
    zones=configured_zones()
    for i in interfaces:
        # Map direct UCI devices first; inherit a direct bond or bridge zone for its member only.
        i["zone"]=zones.get(i["name"]) or (zones.get(i["bond"]) if i["bond"] else None) or (zones.get(i["master"]) if i["master"] and i["kind"]=="interface" else None)
    for b in bonds: b["zone"]=zones.get(b["name"])
    now=time.time(); mono=time.monotonic(); boot=read(BOOT)
    old=old if isinstance(old,dict) else {}
    try: interval=mono-old.get("mono",-1000)
    except TypeError: interval=1000
    prior={i["name"]:i for i in old.get("interfaces",[])} if boot and old.get("boot")==boot and 0<interval<=45 else {}
    for i in interfaces:
        before=prior.get(i["name"],{})
        same=i["ifindex"] is not None and i["ifindex"]==before.get("ifindex") and i["mac"]==before.get("mac") and i["kind"]==before.get("kind","interface")
        for field,out in (("carrier_down_count","link_down_delta"),("rx_crc_errors","crc_delta"),("rx_dropped","rx_drop_delta"),("tx_dropped","tx_drop_delta")):
            current=i[field]; earlier=before.get(field)
            i[out]=current-earlier if same and current is not None and isinstance(earlier,int) and current>=earlier else None
        for direction in ("rx","tx"):
            current=i[direction+"_bytes"]; earlier=before.get(direction+"_bytes")
            bits=(current-earlier)*8 if same and current is not None and isinstance(earlier,int) and current>=earlier else None
            i[direction+"_bits_delta"]=bits
            i[direction+"_seconds"]=interval if bits is not None else None
            i[direction+"_mbps"]=bits/interval/1e6 if bits is not None else None
    for i in interfaces:
        before=prior.get(i["name"],{})
        # Unassigned spare ports are not expected to have a cable.
        expected=i["kind"]=="interface" and i["admin_up"] is True and bool(i.get("zone") or i.get("master") or i.get("bond"))
        i["alert_watch"]=int(expected)
        i["link_fault"]=int(i["carrier"]==0) if expected and i["carrier"] is not None else -1 if expected else 0
        for field,delta in (("alert_crc_delta","crc_delta"),("alert_flap_delta","link_down_delta")):
            i[field]=i[delta] if expected and before.get("alert_watch")==1 else None
    indexed={i["name"]:i for i in interfaces}
    for b in bonds:
        admin=indexed.get(b["name"],{}).get("admin_up")
        # Admin-down members do not make the LACP group unhealthy for alerts.
        watched=[m for m in b["members"] if indexed.get(m["name"],{}).get("admin_up") is True]
        unknown=any(indexed.get(m["name"],{}).get("admin_up") is None for m in b["members"])
        if not b["lacp"] or admin is False: fault=0
        elif admin is not True or unknown or any(m["ready"] is None for m in watched): fault=-1
        elif not watched: fault=0
        else:
            ready=sum(m["ready"] is True for m in watched)
            fault=0 if ready==len(watched) else 2 if ready==0 else 1
        b["lacp_fault"]=fault
    settings=alerts.collector_settings() if active_probes else None
    # Different collectors run concurrently to stay within the 5 s input deadline.
    probe_old=old if old.get("revision")==REVISION else {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        gp=pool.submit(gateway.collect,interfaces,probe_old,settings,now,mono,boot,active_probes)
        wp=pool.submit(wan.collect,interfaces,probe_old,settings,now,mono,boot,active_probes)
        probes,wan_rows=gp.result(),wp.result()
    nics=[i for i in interfaces if i["kind"]=="interface"]
    expected=[i for i in nics if i["admin_up"] is True]
    logical=[i for i in interfaces if i["kind"]!="interface"]
    lacp=[b for b in bonds if b["lacp"]]
    omitted=max(0,len(network_devices(SYS))-len(interfaces))
    return {"schema":2,"revision":REVISION,"timestamp":now,"mono":mono,"boot":boot,"interfaces":interfaces,"bonds":bonds,"gateway_probes":probes,"wan":wan_rows,"sources":metadata.get("sources",{}),
            "summary":{"interfaces_total":len(nics),"interfaces_admin_up":len(expected),
                       "interfaces_up":sum(i["carrier"]==1 for i in expected),
                       "interfaces_unknown":sum(i["carrier"] is None for i in expected),
                       "logical_total":len(logical),"vlans":sum(i["kind"]=="vlan" for i in logical),
                       "bridges":sum(i["kind"]=="bridge" for i in logical),"virtual":sum(i["kind"]=="virtual" for i in logical),
                       "bonds_total":len(bonds),"interfaces_omitted":omitted,
                       "lacp_total":len(lacp),"lacp_healthy":sum(b["status"]=="healthy" for b in lacp),
                       "lacp_unknown":sum(b["status"]=="unknown" for b in lacp)}}

def metrics(s):
    result=[]
    bonds={b["name"]:b for b in s["bonds"]}
    for i in s["interfaces"]:
        row={"kind":i["kind"],"iface":i["name"],"present":1,"schema":2,"revision":REVISION}
        for field in ("carrier","speed_mbps","carrier_down_count","rx_crc_errors","rx_errors","tx_errors","rx_dropped","tx_dropped","link_down_delta","crc_delta","rx_drop_delta","tx_drop_delta","rx_bits_delta","tx_bits_delta","rx_seconds","tx_seconds"):
            if i[field] is not None: row[field]=i[field]
        if i["kind"]=="interface":
            for field in ("alert_watch","link_fault","alert_crc_delta","alert_flap_delta"):
                if i.get(field) is not None: row[field]=i[field]
        if i["admin_up"] is not None: row["admin_up"]=int(i["admin_up"])
        if i["kind"]=="bond" and i["name"] in bonds:
            b=bonds[i["name"]]
            for field in ("members_total","members_active","capacity_mbps","members_link_up","lacp_fault"):
                if b[field] is not None: row[field]=b[field]
        result.append(row)
    for g in s.get("gateway_probes",[]):
        # No repeated RTT samples; preserve the actual 30 s probe cadence.
        row={"kind":"gateway","iface":g["iface"]+"/"+g["address"],
             "gateway_fault":1 if g["state"]=="no_reply" else 0 if g["state"]=="reply" else -1}
        if g.get("sampled"):
            if g["state"] in ("reply","no_reply"):
                row["gateway_response"]=100 if g["state"]=="reply" else 0
            if g["rtt_ms"] is not None: row["gateway_rtt_ms"]=g["rtt_ms"]
        if g["state"] in ("reply","no_reply","unknown"): result.append(row)
    for w in s.get("wan",[]):
        if w["state"]=="limit": continue
        row={"kind":"wan","iface":w["iface"],"internet_fault":w["internet_fault"],"dns_fault":w["dns_fault"],
             "wan_loss_current":w["loss_pct"] if w["loss_pct"] is not None else -1,
             "wan_rtt_current":w["rtt_ms"] if w["rtt_ms"] is not None else -1}
        # Persist actual independent probes once, not copied cached values.
        if w.get("sampled"):
            row["wan_attempt"]=1
            if w.get("transition") in (0,1): row["wan_recovered"]=w["transition"]
            if w["internet_fault"] in (0,1): row["wan_available"]=100*(1-w["internet_fault"])
            if w["dns_fault"] in (0,1): row["wan_dns_response"]=100*(1-w["dns_fault"])
            if w["loss_pct"] is not None: row["wan_loss_pct"]=w["loss_pct"]
            if w["rtt_ms"] is not None: row["wan_rtt_ms"]=w["rtt_ms"]
        result.append(row)
    return result

def save(s):
    fd,tmp=tempfile.mkstemp(prefix=".snapshot-",dir=RUN)
    try:
        with os.fdopen(fd,"w") as f: json.dump(s,f,allow_nan=False)
        os.replace(tmp,CACHE)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--probe",action="store_true",help="read only, do not change snapshot or counters")
    args=p.parse_args()
    if args.probe:
        print(json.dumps({"samples":metrics(snapshot())},allow_nan=False)); return
    secure_run()
    import fcntl
    fd=os.open(RUN/"lock",os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        s=snapshot(previous(),active_probes=True)
        save(s)
    print(json.dumps({"samples":metrics(s)},allow_nan=False))

if __name__=="__main__": main()
