# SPDX-License-Identifier: GPL-3.0-or-later
"""IPv4 WAN health. Fixed public targets already used by NethSecurity; no network reconfiguration."""
import concurrent.futures
import secrets
import socket
import struct
import gateway

TARGETS=("1.1.1.1","8.8.8.8")
DNS_NAME=b"\x06google\x03com\x00"
QUESTION=DNS_NAME+struct.pack("!HH",1,1)
MAX_WANS=4
INTERVAL=30

def answer_has_a(data,offset,count):
    # Validate answer RRs rather than trusting the header's answer count.
    if not 1<=count<=64: return False
    found=False
    try:
        for _ in range(count):
            while True:
                n=data[offset];offset+=1
                if n==0: break
                if n&0xC0==0xC0:
                    pointer=((n&0x3F)<<8)|data[offset]
                    if pointer>=offset-1: return False
                    offset+=1;break
                if n>63 or offset+n>len(data): return False
                offset+=n
            typ,cls,_,size=struct.unpack_from("!HHIH",data,offset);offset+=10
            if offset+size>len(data): return False
            if typ==1 and cls==1 and size==4: found=True
            offset+=size
        return found
    except (IndexError,struct.error): return False

def dns(i,target):
    source=gateway.select_source(i,target,False)
    if source is None: return {"state":"unknown","reason":"route_unverified","source":None}
    txid=secrets.randbelow(65536)
    query=struct.pack("!HHHHHH",txid,0x0100,1,0,0,0)+QUESTION
    phase="connect"
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            # Bind IP and verify route. Never send to a different WAN as fallback.
            s.bind((source,0));s.settimeout(1.0);s.connect((target,53));phase="transmit";s.send(query);data=s.recv(4096)
    except socket.timeout: return {"state":"no_reply","reason":"timeout","source":source}
    except OSError as exc:
        # A connected UDP socket may report ICMP port unreachable; proven failure
        # for this resolver, not proof that every DNS service is unavailable.
        import errno
        return {"state":"no_reply" if phase=="transmit" and exc.errno in (errno.ECONNREFUSED,errno.EHOSTUNREACH,errno.ENETUNREACH) else "unknown","reason":"socket_error","source":source}
    if len(data)<12+len(QUESTION): return {"state":"unknown","reason":"malformed","source":source}
    ident,flags,qd,an,_,_=struct.unpack("!HHHHHH",data[:12])
    if ident!=txid or not flags&0x8000 or flags&0x7800 or qd!=1 or data[12:12+len(QUESTION)].lower()!=QUESTION.lower():
        return {"state":"unknown","reason":"invalid_reply","source":source}
    if flags&0x0200: return {"state":"unknown","reason":"truncated","source":source}
    # Require a matching successful DNS response with at least one answer.
    success=(flags&15)==0 and answer_has_a(data,12+len(QUESTION),an)
    return {"state":"reply" if success else "no_reply","reason":None if success else "dns_rcode_or_empty","source":source}

def aggregate(i,icmp,dns_rows):
    states=[p["state"] for p in icmp]
    replies=states.count("reply"); failures=states.count("no_reply")
    loss=100*failures/len(TARGETS) if replies+failures==len(TARGETS) else None
    rtt=[p["rtt_ms"] for p in icmp if p.get("rtt_ms") is not None and p["state"]=="reply"]
    ds=[p["state"] for p in dns_rows]
    dns_fault=0 if "reply" in ds else 1 if ds.count("no_reply")==len(TARGETS) else -1
    # A resolver reply demonstrates external reachability even if ICMP is filtered.
    fault=0 if replies or dns_fault==0 else 1 if failures==len(TARGETS) and dns_fault==1 else -1
    return {"iface":i["name"],"zone":i.get("zone"),"icmp":icmp,"dns":dns_rows,"internet_fault":fault,"dns_fault":dns_fault,
            "loss_pct":loss,"rtt_ms":sum(rtt)/len(rtt) if rtt else None,"state":"reachable" if replies else "dns_only" if dns_fault==0 else "no_reply" if fault==1 else "unknown"}

def collect(interfaces,old,settings,now,mono,boot,active):
    if not active or not (settings or {}).get("wan_enabled"): return []
    # Include IPv4 default-route interfaces, even when a WAN has no explicit next-hop.
    # A named WAN with no default route is reported unknown rather than silently green.
    candidates=[i for i in interfaces if i.get("admin_up") is True and (i.get("default_ipv4") or any(g.get("family")==4 for g in i.get("gateways",[])) or (i.get("zone")=="wan" and not i.get("master") and not i.get("bond")))]
    candidates.sort(key=lambda i:i["name"])
    prior={w["iface"]:w for w in old.get("wan",[])} if boot and old.get("boot")==boot else {}
    out=[];jobs=[]
    for i in candidates[:MAX_WANS]:
        old_row=prior.get(i["name"],{})
        # Don't invalidate caching on transient ARP NUD state.
        identity=[i.get("ifindex"),i.get("addresses",[]),i.get("carrier"),[(g.get("address"),g.get("table")) for g in i.get("gateways",[])]]
        identity=[identity[0],identity[1],identity[2],[list(g) for g in identity[3]]]
        if old_row.get("identity")==identity and 0<=mono-old_row.get("mono",-1e20)<INTERVAL:
            out.append(dict(old_row,sampled=False));continue
        base={"iface":i["name"],"zone":i.get("zone"),"timestamp":now,"mono":mono,"sampled":True,"identity":identity}
        out.append(base);jobs.append((i,base))
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WANS*4) as pool:
        tasks=[]
        for i,base in jobs:
            if i.get("carrier")==0:
                base.update(state="link_down",internet_fault=1,dns_fault=-1,loss_pct=None,rtt_ms=None,icmp=[],dns=[]);continue
            if i.get("carrier")!=1:
                base.update(state="unknown",internet_fault=-1,dns_fault=-1,loss_pct=None,rtt_ms=None,icmp=[],dns=[]);continue
            pings=[pool.submit(gateway.probe,i,t,False) for t in TARGETS]
            dns_jobs=[pool.submit(dns,i,t) for t in TARGETS]
            tasks.append((i,base,pings,dns_jobs))
        for i,base,pings,dns_jobs in tasks:
            icmp=[dict(f.result(),target=t) for t,f in zip(TARGETS,pings)]
            dns_rows=[dict(f.result(),target=t) for t,f in zip(TARGETS,dns_jobs)]
            base.update(aggregate(i,icmp,dns_rows))
    for w in out:
        if not w["sampled"]: continue
        previous=prior.get(w["iface"],{})
        prev=previous.get("internet_fault")
        state=w["internet_fault"]
        w["last_restored"]=previous.get("last_restored")
        if state in (0,1):
            w["transition"]=int(prev==1 and state==0 and 0<mono-previous.get("mono",-1e20)<=75 and previous.get("identity",[None])[0]==w.get("identity",[None])[0])
            if w["transition"]: w["last_restored"]=now
    for i in candidates[MAX_WANS:MAX_WANS+32]:
        out.append({"iface":i["name"],"zone":i.get("zone"),"state":"limit","timestamp":None,"sampled":False,"internet_fault":-1,"dns_fault":-1,"loss_pct":None,"rtt_ms":None,"icmp":[],"dns":[]})
    return out
