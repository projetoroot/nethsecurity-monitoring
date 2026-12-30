#!/usr/bin/env python3
import contextlib
import json
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import gateway as g
import wan as w
import collector as c
import metrics as m
import alerts as a
import networkctl as ctl

def iface(name="bond-b1",addresses=None):
    return dict(name=name,zone="wan",admin_up=True,carrier=1,ifindex=9,addresses=addresses or ["127.112.191.1/32","192.168.200.200/24"],gateways=[dict(address="192.168.200.1",family=4,table="main")])

def result(state,rtt=None):
    return dict(state=state,rtt_ms=rtt,reason=None,source="192.168.200.200")

class WAN(unittest.TestCase):
    def test_user_bond_source_and_no_cross_wan(self):
        i=iface()
        self.assertEqual(g.address_candidates(i,"192.168.200.1"),["192.168.200.200"])
        with patch.object(g.subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps([{"dev":"bond-b1"}]),"")):
            self.assertEqual(g.select_source(i,"192.168.200.1"),"192.168.200.200")
        with patch.object(g.subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps([{"dev":"eth2"}]),"")),patch.object(g,"ping") as ping:
            self.assertEqual(g.probe(i,"8.8.8.8",False)["reason"],"route_unverified");ping.assert_not_called()
    def test_ping_gateway_unreachable_vs_invalid_argument(self):
        with patch.object(g.shutil,"which",return_value="/bin/ping"),patch.object(g.subprocess,"run") as run:
            run.return_value=subprocess.CompletedProcess([],1,"From 192.168.200.200 icmp_seq=1 Destination Host Unreachable\n1 packets transmitted, 0 received, +1 errors","")
            self.assertEqual(g.ping("bond-b1","192.168.200.1","192.168.200.200")["state"],"no_reply")
            run.return_value=subprocess.CompletedProcess([],2,"","ping: connect: Invalid argument")
            self.assertEqual(g.ping("bond-b1","192.168.200.1","192.168.200.200")["state"],"unknown")
    def test_both_icmp_and_dns_fail(self):
        a=w.aggregate(iface(),[result("no_reply")]*2,[result("no_reply")]*2)
        self.assertEqual((a["internet_fault"],a["dns_fault"],a["loss_pct"]),(1,1,100))
    def test_partial_and_inconclusive(self):
        a=w.aggregate(iface(),[result("reply",42),result("no_reply")],[result("no_reply")]*2)
        self.assertEqual((a["internet_fault"],a["loss_pct"],a["rtt_ms"],a["dns_fault"]),(0,50,42,1))
        a=w.aggregate(iface(),[result("no_reply")]*2,[result("reply"),result("no_reply")])
        self.assertEqual((a["internet_fault"],a["state"],a["loss_pct"]),(0,"dns_only",100))
        a=w.aggregate(iface(),[result("unknown"),result("no_reply")],[result("no_reply")]*2)
        self.assertEqual(a["internet_fault"],-1);self.assertIsNone(a["loss_pct"])
    def test_dns_valid_response_and_source(self):
        class Fake:
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def bind(self,addr):self.bound=addr
            def settimeout(self,v):pass
            def connect(self,addr):self.remote=addr
            def send(self,q):self.q=q
            def recv(self,n):
                return self.q[:2]+struct.pack("!HHHHH",0x8180,1,1,0,0)+w.QUESTION+b"\xc0\x0c"+struct.pack("!HHIH",1,1,60,4)+socket.inet_aton("142.250.0.1")
        f=Fake()
        with patch.object(g,"select_source",return_value="192.168.200.200"),patch.object(w.socket,"socket",return_value=f):
            self.assertEqual(w.dns(iface(),"1.1.1.1")["state"],"reply")
            self.assertEqual(f.bound,("192.168.200.200",0));self.assertEqual(f.remote,("1.1.1.1",53))
        with patch.object(g,"select_source",return_value=None),patch.object(w.socket,"socket") as mocked:
            self.assertEqual(w.dns(iface(),"1.1.1.1")["state"],"unknown");mocked.assert_not_called()
    def test_dns_timeout_and_invalid_reply(self):
        f=Mock()
        f.__enter__=Mock(return_value=f);f.__exit__=Mock(return_value=False)
        with patch.object(g,"select_source",return_value="192.168.200.200"),patch.object(w.socket,"socket",return_value=f):
            f.recv.side_effect=socket.timeout
            self.assertEqual(w.dns(iface(),"8.8.8.8")["state"],"no_reply")
            f.recv.side_effect=None;f.recv.return_value=b"short"
            self.assertEqual(w.dns(iface(),"8.8.8.8")["state"],"unknown")
    def test_cadence_recovery_and_unknown_metrics(self):
        i=iface()
        with patch.object(g,"probe",return_value=result("no_reply")) as ping,patch.object(w,"dns",return_value=result("no_reply")):
            first=w.collect([i],{},a.DEFAULTS,100,100,"boot",True)
            self.assertEqual(ping.call_count,2);self.assertEqual(first[0]["internet_fault"],1)
            old=dict(boot="boot",wan=first)
            cache=w.collect([i],old,a.DEFAULTS,110,110,"boot",True)
            self.assertFalse(cache[0]["sampled"]);self.assertEqual(ping.call_count,2)
            row=c.metrics(dict(interfaces=[],bonds=[],wan=cache))[0]
            self.assertNotIn("wan_available",row)
            ping.return_value=result("reply",42)
            second=w.collect([i],old,a.DEFAULTS,130,130,"boot",True)
            self.assertEqual(second[0]["last_restored"],130)
            row=c.metrics(dict(interfaces=[],bonds=[],wan=second))[0]
            self.assertEqual(row["wan_available"],100);self.assertEqual(row["wan_recovered"],1)
            self.assertEqual(w.collect([i],old,dict(a.DEFAULTS,wan_enabled=0),160,160,"boot",True),[])
    def test_link_down_no_external_requests(self):
        i=iface();i["carrier"]=0
        with patch.object(g,"probe") as ping,patch.object(w,"dns") as dns:
            row=w.collect([i],{},a.DEFAULTS,100,100,"boot",True)[0]
            self.assertEqual(row["state"],"link_down");self.assertIsNone(row["loss_pct"])
            ping.assert_not_called();dns.assert_not_called()
    def test_availability_coverage_unknown(self):
        def rows(vm,q):
            value=80 if q.startswith("avg") else 8 if "wan_available" in q else 10
            return [{"metric":{"iface":"bond-b1"},"value":[100,str(value)]}]
        with patch.object(m,"query",side_effect=rows):
            r=m.availability("vm")
            self.assertEqual(r["24h"][0]["percent"],80);self.assertEqual(r["24h"][0]["valid"],8)
            self.assertLess(r["24h"][0]["coverage_pct"],1)
        with patch.object(m,"query",return_value=[]):
            self.assertEqual(m.availability("vm")["30d"],[])
    def test_vm_39_seconds_and_real_stale(self):
        now=time.time()
        snap=dict(available=True,schema=2,interfaces=[dict(name="bond-b1",kind="bond")])
        def row(age):return [{"metric":{"iface":"bond-b1","kind":"bond"},"value":[now,str(now-age)]}]
        with patch.object(m,"current",return_value=snap),patch.object(m,"query",return_value=row(39)) as q:
            self.assertTrue(ctl.fresh(now-60));self.assertTrue(q.call_args.kwargs["recent"]);self.assertIn("== 120",q.call_args.args[1])
            q.return_value=row(90);self.assertFalse(ctl.fresh(now-60))
    def test_migration_legacy_preserves_existing_thresholds(self):
        legacy=dict(a.LEGACY_DEFAULTS,gateway_alert=1,crc_count=17)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(a,"RULE",root/"rule.yaml"),patch.object(a,"STATE",root),patch.object(a,"lock",contextlib.nullcontext),patch.object(a,"validate"),patch.object(a,"run"),patch.object(a,"reload"),patch.object(a,"loaded",return_value=True):
                a.RULE.write_bytes(a.render(legacy))
                a.activate()
                new=a.get_settings()
                self.assertTrue(a.valid(new))
                for k,v in legacy.items():self.assertEqual(new[k],v)
                self.assertEqual(new["wan_enabled"],1)
    def test_migration_legacy_rollback_exact_bytes(self):
        legacy=dict(a.LEGACY_DEFAULTS,gateway_alert=1)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(a,"RULE",root/"rule.yaml"),patch.object(a,"STATE",root),patch.object(a,"lock",contextlib.nullcontext),patch.object(a,"validate"),patch.object(a,"run"),patch.object(a,"reload",side_effect=[RuntimeError("failed"),None]),patch.object(a,"loaded",return_value=True):
                raw=a.render(legacy);a.RULE.write_bytes(raw)
                with self.assertRaisesRegex(RuntimeError,"failed"):a.activate()
                self.assertEqual(a.RULE.read_bytes(),raw)
                self.assertFalse((root/"pending.json").exists())

if __name__=="__main__": unittest.main(verbosity=2)
