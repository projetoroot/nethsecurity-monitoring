# SPDX-License-Identifier: GPL-3.0-or-later
"""Best-effort read-only Linux topology. Prefer iproute2 JSON, no network probes."""
import concurrent.futures
import ipaddress
import json
import re
import socket
import struct
import subprocess
from pathlib import Path

VLAN_PROC=Path("/proc/net/vlan/config")
IPV4_PROC=Path("/proc/net/route")
IPV6_PROC=Path("/proc/net/ipv6_route")
NAME=re.compile(r"^[A-Za-z0-9_.:@-]{1,15}$")
MAX_PER_INTERFACE=32

def read(path):
    try: return path.read_text(errors="replace")
    except OSError: return ""

def run_json(*args):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=0.8)
        if p.returncode or len(p.stdout)>4*1024*1024: return None
        rows=json.loads(p.stdout)
        return rows if isinstance(rows,list) else None
    except (OSError,subprocess.TimeoutExpired,ValueError): return None

def vlan_proc(text):
    result={}
    for line in text.splitlines():
        parts=[x.strip() for x in line.split("|")]
        if len(parts)!=3 or not NAME.fullmatch(parts[0]) or not NAME.fullmatch(parts[2]): continue
        try: vid=int(parts[1])
        except ValueError: continue
        if 0<=vid<=4094: result[parts[0]]={"vlan_id":vid,"parent":parts[2]}
    return result

def addresses(rows):
    out={}
    for row in rows or []:
        if not isinstance(row,dict) or not isinstance(name:=row.get("ifname"),str) or not NAME.fullmatch(name): continue
        values=[]
        for a in row.get("addr_info") or []:
            if not isinstance(a,dict): continue
            try:
                addr=ipaddress.ip_interface(str(a["local"])+"/"+str(a["prefixlen"]))
                if str(addr) not in values: values.append(str(addr))
            except (ValueError,KeyError,TypeError): pass
        out[name]=values[:MAX_PER_INTERFACE]
    return out

def address_fallback():
    """ip-tiny may not support JSON. Read address listing, not configuration."""
    try:
        p=subprocess.run(("ip","-o","address","show"),capture_output=True,text=True,timeout=0.8)
        if p.returncode or len(p.stdout)>2*1024*1024: return None
        out={}
        for line in p.stdout.splitlines():
            match=re.match(r"^\d+:\s+(\S+)\s+(inet6?)\s+(\S+)",line)
            if not match: continue
            name=match.group(1).split("@",1)[0]
            if not NAME.fullmatch(name): continue
            try: a=str(ipaddress.ip_interface(match.group(3)))
            except ValueError: continue
            values=out.setdefault(name,[])
            if a not in values and len(values)<MAX_PER_INTERFACE: values.append(a)
        # A successful empty listing is known empty; malformed nonempty output isn't.
        return out if out or not p.stdout.strip() else None
    except (OSError,subprocess.TimeoutExpired): return None

def route_rows(rows,family):
    result=[]
    for row in rows or []:
        if not isinstance(row,dict) or row.get("dst") not in ("default","0.0.0.0/0","::/0"): continue
        table=row.get("table","main")
        if type(table) not in (str,int): table="?"
        paths=row.get("nexthops") or [row]
        if not isinstance(paths,list): continue
        for path in paths:
            if not isinstance(path,dict): continue
            dev=path.get("dev",row.get("dev")); gw=path.get("gateway",row.get("gateway"))
            if not isinstance(dev,str) or not NAME.fullmatch(dev): continue
            try: addr=ipaddress.ip_address(gw)
            except (ValueError,TypeError): continue
            if addr.version!=family or addr.is_unspecified: continue
            result.append((dev,{"address":str(addr),"family":family,"table":str(table)}))
    return result

def proc_routes(v4,v6):
    result=[]
    for line in v4.splitlines()[1:]:
        x=line.split()
        if len(x)<8 or not NAME.fullmatch(x[0]) or x[1]!="00000000" or x[7]!="00000000": continue
        try:
            if not (int(x[3],16)&1 and int(x[3],16)&2): continue
            addr=socket.inet_ntoa(struct.pack("=I",int(x[2],16)))
            if addr!="0.0.0.0": result.append((x[0],{"address":addr,"family":4,"table":"proc"}))
        except (ValueError,struct.error): pass
    for line in v6.splitlines():
        x=line.split()
        if len(x)<10 or x[0]!="0"*32 or x[1]!="00" or not NAME.fullmatch(x[-1]): continue
        try:
            if not int(x[8],16)&1: continue
            ip=ipaddress.IPv6Address(int(x[4],16))
            if not ip.is_unspecified: result.append((x[-1],{"address":str(ip),"family":6,"table":"proc"}))
        except ValueError: pass
    return result

def neighbors(rows):
    result={}
    states={"INCOMPLETE","REACHABLE","STALE","DELAY","PROBE","FAILED","NOARP","PERMANENT","NONE"}
    for row in rows or []:
        if not isinstance(row,dict): continue
        dev=row.get("dev")
        if not isinstance(dev,str) or not NAME.fullmatch(dev): continue
        try: address=str(ipaddress.ip_address(row.get("dst")))
        except (ValueError,TypeError): continue
        state=row.get("state")
        state=state if isinstance(state,list) else [state]
        safe=[x for x in state if isinstance(x,str) and x in states]
        if safe: result[(dev,address)]="/".join(safe)
    return result

def bridge_vlans(rows):
    result={}
    for row in rows or []:
        if not isinstance(row,dict) or not isinstance(name:=row.get("ifname"),str) or not NAME.fullmatch(name): continue
        vlans=[]
        for vlan in row.get("vlans") or []:
            if not isinstance(vlan,dict): continue
            vid=vlan.get("vlan")
            end=vlan.get("vlanEnd",vid)
            if type(vid) is not int or type(end) is not int or not 0<=vid<=end<=4094: continue
            flags=vlan.get("flags") or []
            if not isinstance(flags,list): continue
            vlans.append({"id":vid,"end":end,"pvid":"PVID" in flags,"untagged":"Egress Untagged" in flags})
        result[name]=vlans[:MAX_PER_INTERFACE]
    return result

def normalize(links,routes4,routes6,neigh,bridge,*,fallback_addresses=None,vlan_text="",proc4="",proc6=""):
    link_map={}
    for row in links or []:
        if isinstance(row,dict) and isinstance(name:=row.get("ifname"),str) and NAME.fullmatch(name): link_map[name]=row
    addrs=addresses(links) if links is not None else fallback_addresses
    routes=route_rows(routes4,4)+route_rows(routes6,6)
    routes+=proc_routes(proc4 if routes4 is None else "",proc6 if routes6 is None else "")
    n=neighbors(neigh)
    gateways={}
    for dev,gateway in routes:
        gateway["neighbor_state"]=n.get((dev,gateway["address"]))
        values=gateways.setdefault(dev,[])
        if gateway not in values and len(values)<MAX_PER_INTERFACE: values.append(gateway)
    default_ipv4={dev for dev,g in routes if g["family"]==4}
    for row in routes4 or []:
        if isinstance(row,dict) and row.get("dst") in ("default","0.0.0.0/0"):
            for path in row.get("nexthops") or [row]:
                if isinstance(path,dict):
                    dev=path.get("dev",row.get("dev"))
                    if isinstance(dev,str) and NAME.fullmatch(dev): default_ipv4.add(dev)
    return {"links":link_map,"default_ipv4":default_ipv4,"addresses":addrs,"vlan_proc":vlan_proc(vlan_text),"gateways":gateways,"bridge_vlans":bridge_vlans(bridge) if bridge is not None else None,
            "sources":{"ip_json":links is not None,"addresses":addrs is not None,
                       "routes":routes4 is not None or routes6 is not None or bool(proc4 or proc6),
                       "neighbors":neigh is not None,"bridge_vlans":bridge is not None}}

def inspect():
    commands=[("ip","-j","-d","address","show"),("ip","-4","-j","route","show","table","all"),
              ("ip","-6","-j","route","show","table","all"),("ip","-j","neigh","show"),
              ("bridge","-j","vlan","show")]
    # Independent bounded read-only operations, no active probe or network mutation.
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        links,r4,r6,neigh,bridge=executor.map(lambda args:run_json(*args),commands)
    return normalize(links,r4,r6,neigh,bridge,
                     fallback_addresses=address_fallback() if links is None else None,
                     vlan_text=read(VLAN_PROC),proc4=read(IPV4_PROC),proc6=read(IPV6_PROC))
