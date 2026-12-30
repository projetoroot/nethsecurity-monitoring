#!/usr/bin/env python3
import contextlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import alerts as a
import gateway as g
import collector as c

class Rules(unittest.TestCase):
    @contextlib.contextmanager
    def sandbox(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.object(a,"RULE",root/"network.yaml"),patch.object(a,"STATE",root),patch.object(a,"lock",contextlib.nullcontext),patch.object(a,"validate"),patch.object(a,"run"),patch.object(a,"reload") as reload,patch.object(a,"loaded",return_value=True):
                yield root,reload
    def test_yaml_syntax_and_contract(self):
        import yaml
        obj=yaml.safe_load(a.render(a.DEFAULTS))
        self.assertEqual(len(obj["groups"][0]["rules"]),len(a.rules(a.DEFAULTS)))
        self.assertEqual(obj["groups"][0]["name"],a.GROUP)
        self.assertEqual(obj["groups"][0]["rules"][0]["for"],"60s")
        for r in obj["groups"][0]["rules"]:
            self.assertEqual(r["expr"],next(x[1] for x in a.rules(a.DEFAULTS) if x[0]==r["alert"]))
        self.assertNotIn("PRNetworkGatewayNoReply",[x[0] for x in a.rules(a.DEFAULTS)])
        d=dict(a.DEFAULTS,gateway_alert=1)
        self.assertIn("== 1",next(x[1] for x in a.rules(d) if x[0]=="PRNetworkGatewayNoReply"))
    def test_strict_validation(self):
        for d in [dict(a.DEFAULTS,link_seconds=29),dict(a.DEFAULTS,flap_count=True),dict(a.DEFAULTS,gateway_enabled=0,gateway_alert=1),dict(a.DEFAULTS,crc_count="1"),dict(a.DEFAULTS,custom_expr="up")]:
            self.assertFalse(a.valid(d))
    def test_api_matches_durations_and_expressions(self):
        def build(d):
            return {"status":"success","data":{"groups":[{"name":a.GROUP,"rules":[{"name":n,"query":q,"duration":s} for n,q,s,*_ in a.rules(d)]}]}}
        p=build(a.DEFAULTS);self.assertTrue(a.matches(p,a.DEFAULTS))
        p["data"]["groups"][0]["rules"][0]["duration"]=99
        self.assertFalse(a.matches(p,a.DEFAULTS))
        p=build(a.DEFAULTS);p["data"]["groups"][0]["rules"][0]["query"]="up"
        self.assertFalse(a.matches(p,a.DEFAULTS))
        self.assertFalse(a.matches(p,None));self.assertTrue(a.matches({"status":"success","data":{"groups":[]}},None))
    def test_activation_update_conflict_and_remove(self):
        with self.sandbox() as (root,reload):
            a.activate();self.assertEqual(a.get_settings(),a.DEFAULTS)
            new=dict(a.DEFAULTS,crc_count=25)
            self.assertEqual(a.set_settings(new,a.DEFAULTS),new)
            self.assertEqual(a.get_settings(),new)
            with self.assertRaises(a.Conflict): a.set_settings(a.DEFAULTS,a.DEFAULTS)
            a.deactivate();self.assertFalse(a.RULE.exists())
            self.assertEqual(json.loads((root/"last-settings.json").read_text()),new)
            a.activate();self.assertEqual(a.get_settings(),new)
    def test_rollback_and_interrupted_recovery(self):
        with self.sandbox() as (root,reload):
            a.activate()
            reload.side_effect=[RuntimeError("failed"),None]
            new=dict(a.DEFAULTS,crc_count=25)
            with self.assertRaisesRegex(RuntimeError,"failed"):a.set_settings(new,a.DEFAULTS)
            self.assertEqual(a.read_rule(),a.DEFAULTS)
            self.assertFalse((root/"pending.json").exists())
            a.put_json(root/"pending.json",{"old":a.DEFAULTS,"new":new})
            a.write_rule(new);self.assertIsNone(a.collector_settings())
            reload.side_effect=None;a.recover()
            self.assertEqual(a.read_rule(),a.DEFAULTS)
    def test_does_not_overwrite_external_rule(self):
        with self.sandbox() as (root,reload):
            a.RULE.write_text("external")
            with self.assertRaises(RuntimeError):a.activate()
            self.assertEqual(a.RULE.read_text(),"external");reload.assert_not_called()

class Gateway(unittest.TestCase):
    def nic(self):
        return {"name":"eth0","zone":"wan","admin_up":True,"carrier":1,"addresses":["192.168.1.2/24","fe80::2/64"],"gateways":[{"address":"192.168.1.1","family":4}]}
    def test_only_directly_connected_and_admin_up(self):
        i=self.nic()
        self.assertTrue(g.eligible(i,{"address":"192.168.1.1"}))
        self.assertTrue(g.eligible(i,{"address":"fe80::1"}))
        for ip in ("8.8.8.8","192.168.1.2","192.168.1.255","127.0.0.1","224.0.0.1"):
            self.assertFalse(g.eligible(i,{"address":ip}))
        i["admin_up"]=False;self.assertFalse(g.eligible(i,{"address":"192.168.1.1"}))
    def test_ping_result_and_bind(self):
        with patch.object(g.shutil,"which",return_value="/bin/ping"),patch.object(g.subprocess,"run") as run:
            run.return_value=subprocess.CompletedProcess([],0,"64 bytes: time=0.3 ms\n1 packets transmitted, 1 packets received","")
            self.assertEqual(g.ping("eth0","192.168.1.1","192.168.1.2"),{"state":"reply","rtt_ms":0.3,"reason":None})
            self.assertIn("-I",run.call_args.args[0]);self.assertIn("192.168.1.2",run.call_args.args[0]);self.assertNotIn("eth0",run.call_args.args[0])
            run.return_value=subprocess.CompletedProcess([],1,"1 packets transmitted, 0 packets received","")
            self.assertEqual(g.ping("eth0","192.168.1.1","192.168.1.2")["state"],"no_reply")
            run.return_value=subprocess.CompletedProcess([],1,"1 packets transmitted, 0 packets received","ping: sendto: Network unreachable")
            self.assertEqual(g.ping("eth0","192.168.1.1","192.168.1.2")["state"],"unknown")
            run.side_effect=subprocess.TimeoutExpired([],1)
            self.assertEqual(g.ping("eth0","192.168.1.1","192.168.1.2")["state"],"unknown")
    def test_bounded_deduplicated_cadence_and_no_probe(self):
        i=self.nic()
        i["gateways"] += [{"address":"192.168.1.1","family":4,"table":"main"}]+[{"address":f"192.168.1.{x}","family":4} for x in range(3,9)]
        with patch.object(g,"route_dev",return_value=True),patch.object(g,"ping",return_value={"state":"reply","rtt_ms":0.3,"reason":None}) as ping:
            off=g.collect([i],{},a.DEFAULTS,100,100,"boot",False);ping.assert_not_called()
            self.assertTrue(all(x["state"]=="disabled" for x in off))
            probes=g.collect([i],{},a.DEFAULTS,100,100,"boot",True)
            self.assertEqual(ping.call_count,4)
            self.assertEqual(sum(x["sampled"] for x in probes),4)
            self.assertEqual(sum(x["state"]=="limit" for x in probes),3)
            cache={"boot":"boot","gateway_probes":probes}
            second=g.collect([i],cache,a.DEFAULTS,110,110,"boot",True)
            self.assertFalse(any(x["sampled"] for x in second));self.assertEqual(ping.call_count,4)
            g.collect([i],cache,a.DEFAULTS,130,130,"boot",True);self.assertEqual(ping.call_count,8)
    def test_only_actual_attempts_emitted(self):
        row={"iface":"eth0","address":"192.168.1.1","state":"reply","rtt_ms":0.3,"sampled":False}
        snap={"interfaces":[],"bonds":[],"gateway_probes":[row]}
        self.assertNotIn("gateway_response",c.metrics(snap)[0])
        row["sampled"]=True;self.assertEqual(c.metrics(snap)[0]["gateway_response"],100)
        row.update(state="no_reply",rtt_ms=None);self.assertEqual(c.metrics(snap)[0]["gateway_response"],0)
        row.update(state="unknown");self.assertNotIn("gateway_response",c.metrics(snap)[0])
        row.update(state="disabled");self.assertFalse(c.metrics(snap))

if __name__=="__main__":unittest.main(verbosity=2)
