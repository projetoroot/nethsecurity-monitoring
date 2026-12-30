#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import collector as c
import alerts as a
import metrics as m
import networkctl as ctl
import topology as t

BOND="""Ethernet Channel Bonding Driver: v6.12
Bonding Mode: IEEE 802.3ad Dynamic link aggregation
Transmit Hash Policy: layer3+4 (1)
MII Status: up
MII Polling Interval (ms): 100
802.3ad info
LACP rate: fast
Active Aggregator Info:
    Aggregator ID: 1
    Number of ports: 2
    Actor Key: 9
    Partner Key: 1719
    Partner Mac Address: a8:29:48:eb:b7:17
"""
def member(name,carrier="up",actor=63,partner=63,agg=1):
    return f"""
Slave Interface: {name}
MII Status: {carrier}
Speed: 1000 Mbps
Duplex: full
Link Failure Count: 2
Aggregator ID: {agg}
Actor Churn State: none
Partner Churn State: none
details actor lacp pdu:
    port key: 9
    port state: {actor}
details partner lacp pdu:
    port key: 1719
    port state: {partner}
"""
class Discovery(unittest.TestCase):
    def setup(self,root,bond):
        s=root/"net"; b=root/"bonding"; s.mkdir(); b.mkdir()
        for index,name in enumerate(("eth0","eth1","eth2","lo","bond-b0","vlan1"),1):
            p=s/name;p.mkdir();(p/"statistics").mkdir()
            if name.startswith("eth"): (p/"device").mkdir()
            for key,val in {"ifindex":index,"address":f"00:00:00:00:00:{index:02d}","flags":"0x1","carrier":1,"operstate":"up","speed":1000,"duplex":"full","mtu":1500,"carrier_down_count":5}.items(): (p/key).write_text(str(val))
            for key in c.COUNTERS: (p/"statistics"/key).write_text("10")
        (s/"eth2"/"flags").write_text("0x0");(s/"eth2"/"carrier").write_text("0")
        (s/"bonding_masters").write_text("bond-b0")
        (s/"not-a-netdev").mkdir()
        (b/"bond-b0").write_text(bond)
        return s,b
    def test_normal(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0")+member("eth1"))
            interfaces,bonds=c.discover(s,b)
            self.assertEqual([i["name"] for i in interfaces],["eth0","eth1","eth2","bond-b0","vlan1"])
            self.assertEqual((bonds[0]["status"],bonds[0]["members_active"],bonds[0]["capacity_mbps"]),("healthy",2,2000))
            self.assertEqual(bonds[0]["members"][1]["partner_key"],1719)
            self.assertEqual(bonds[0]["partner_key"],1719)
            self.assertIsNone(next(i for i in interfaces if i["name"]=="eth2")["speed_mbps"])
    def test_kernel_612_partner_oper_key(self):
        for key in (593,266,0):
            with tempfile.TemporaryDirectory() as d:
                text=BOND.replace("Partner Key: 1719",f"Partner Key: {key}")
                text+=(member("eth0")+member("eth1")).replace("port key: 1719",f"oper key: {key}")
                s,b=self.setup(Path(d),text)
                interfaces,bonds=c.discover(s,b)
                self.assertNotIn("bonding_masters",[i["name"] for i in interfaces])
                self.assertNotIn("not-a-netdev",[i["name"] for i in interfaces])
                self.assertEqual(bonds[0]["status"],"healthy")
                self.assertEqual([x["actor_key"] for x in bonds[0]["members"]],[9,9])
                self.assertEqual([x["partner_key"] for x in bonds[0]["members"]],[key,key])
    def test_absent_partner_key_stays_null(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0").replace("    port key: 1719",""))
            self.assertIsNone(c.discover(s,b)[1][0]["members"][0]["partner_key"])
    def test_wrong_aggregator_and_partner(self):
        for bad in (member("eth1",agg=2),member("eth1",partner=7),member("eth1",actor=191)):
            with tempfile.TemporaryDirectory() as d:
                s,b=self.setup(Path(d),BOND+member("eth0")+bad)
                _,bonds=c.discover(s,b)
                self.assertEqual((bonds[0]["status"],bonds[0]["capacity_mbps"]),("degraded",1000))
    def test_missing_actor_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0")+member("eth1").replace("port state: 63","port state: unknown"))
            _,bonds=c.discover(s,b)
            self.assertEqual(bonds[0]["status"],"unknown");self.assertIsNone(bonds[0]["capacity_mbps"])
    def test_down_and_non_lacp(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0","down")+member("eth1","down"))
            _,bs=c.discover(s,b)
            self.assertEqual(bs[0]["status"],"down")
            self.assertEqual(bs[0]["capacity_mbps"],0)
            (b/"bond-b0").write_text("Bonding Mode: fault-tolerance (active-backup)\n"+member("eth0"))
            _,bs=c.discover(s,b)
            self.assertEqual(bs[0]["status"],"unknown")
            self.assertIsNone(bs[0]["capacity_mbps"])
    def test_no_bonds(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND)
            (b/"bond-b0").unlink()
            interfaces,bonds=c.discover(s,b)
            self.assertEqual(len(interfaces),5);self.assertEqual(bonds,[])
    def test_alert_fields_assigned_and_admin_state(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0")+member("eth1",carrier="down"))
            (s/"eth1"/"carrier").write_text("0")
            with patch.object(c,"SYS",s),patch.object(c,"BONDS",b),patch.object(c,"configured_zones",return_value={"bond-b0":"lan"}),patch.object(t,"inspect",return_value=t.normalize([],[],[],[],[])):
                snap=c.snapshot()
                rows={r["iface"]:r for r in c.metrics(snap)}
                self.assertEqual(rows["eth1"]["link_fault"],1)
                self.assertEqual(rows["eth2"]["link_fault"],0)
                self.assertEqual(rows["bond-b0"]["lacp_fault"],1)
                self.assertNotIn("alert_crc_delta",rows["eth0"])
                (s/"eth0"/"statistics/rx_crc_errors").write_text("15")
                self.assertEqual({r["iface"]:r for r in c.metrics(c.snapshot(snap))}["eth0"]["alert_crc_delta"],5)
                (s/"eth1"/"flags").write_text("0x0")
                rows={r["iface"]:r for r in c.metrics(c.snapshot(snap))}
                self.assertEqual(rows["eth1"]["link_fault"],0)
                self.assertEqual(rows["bond-b0"]["lacp_fault"],0)
                (s/"eth0"/"carrier").write_text("0")
                rows={r["iface"]:r for r in c.metrics(c.snapshot(snap))}
                self.assertEqual(rows["bond-b0"]["lacp_fault"],2)
    def test_delta_and_reset(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=self.setup(Path(d),BOND+member("eth0")+member("eth1"))
            with patch.object(c,"SYS",s),patch.object(c,"BONDS",b),patch.object(c,"read",wraps=c.read),patch.object(t,"inspect",return_value=t.normalize([],[],[],[],[])):
                old=c.snapshot()
                self.assertEqual(old["summary"]["interfaces_admin_up"],2)
                self.assertEqual(old["summary"]["interfaces_omitted"],0)
                self.assertEqual(old["revision"],120)
                self.assertIsNone(old["interfaces"][0]["crc_delta"])
                (s/"eth0"/"statistics/rx_crc_errors").write_text("14")
                (s/"eth0"/"carrier_down_count").write_text("6")
                new=c.snapshot(old)
                self.assertEqual((new["interfaces"][0]["crc_delta"],new["interfaces"][0]["link_down_delta"]),(4,1))
                (s/"eth0"/"statistics/rx_crc_errors").write_text("1")
                self.assertIsNone(c.snapshot(new)["interfaces"][0]["crc_delta"])
                old["boot"]="previous boot"
                self.assertIsNone(c.snapshot(old)["interfaces"][0]["link_down_delta"])
                self.assertEqual(len(c.metrics(new)),5)
                self.assertTrue(all("present" in r for r in c.metrics(new)))
class LogicalTopology(unittest.TestCase):
    def test_vlan_bridge_virtual_and_counters(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=Discovery().setup(Path(d),BOND+member("eth0")+member("eth1"))
            (s/"vlan1"/"lower_bond-b0").touch()
            for n in ("br-lan","veth-a","eth0.20","wg0"):
                p=s/n;p.mkdir();(p/"statistics").mkdir()
                for key,val in {"ifindex":20+len(n),"flags":"0x1","carrier":1,"speed":1000,"mtu":1500,"operstate":"up","carrier_down_count":9}.items(): (p/key).write_text(str(val))
                for key in c.COUNTERS: (p/"statistics"/key).write_text("100")
            (s/"br-lan"/"bridge").mkdir();(s/"br-lan"/"bridge/vlan_filtering").write_text("1")
            (s/"br-lan"/"brif").mkdir();(s/"br-lan"/"brif/eth0.20").touch()
            meta=t.normalize([
                {"ifname":"vlan1","link":"bond-b0","linkinfo":{"info_kind":"vlan","info_data":{"id":10}},"addr_info":[{"local":"192.168.10.1","prefixlen":24}]},
                {"ifname":"eth0.20","link":"eth0","master":"br-lan","linkinfo":{"info_kind":"vlan","info_data":{"id":20}}},
                {"ifname":"br-lan","linkinfo":{"info_kind":"bridge"}},
                {"ifname":"veth-a","linkinfo":{"info_kind":"veth"}},
                {"ifname":"wg0","linkinfo":{"info_kind":"wireguard"}},
            ],[{"dst":"default","gateway":"192.168.10.254","dev":"vlan1","table":220}],[],
            [{"dst":"192.168.10.254","dev":"vlan1","state":["STALE"]}],
            [{"ifname":"eth0.20","vlans":[{"vlan":20,"flags":["PVID","Egress Untagged"]},{"vlan":100,"vlanEnd":110}]}])
            with patch.object(c,"SYS",s),patch.object(c,"BONDS",b),patch.object(t,"inspect",return_value=meta),patch.object(c,"configured_zones",return_value={"bond-b0":"lan","vlan1":"iot","br-lan":"guest"}):
                old=c.snapshot()
                i={x["name"]:x for x in old["interfaces"]}
                self.assertEqual(i["vlan1"]["kind"],"vlan")
                self.assertEqual(i["vlan1"]["parent"],"bond-b0")
                self.assertEqual(i["vlan1"]["vlan_id"],10)
                self.assertEqual(i["vlan1"]["zone"],"iot")
                self.assertEqual(i["vlan1"]["addresses"],["192.168.10.1/24"])
                self.assertEqual(i["vlan1"]["gateways"][0]["neighbor_state"],"STALE")
                self.assertEqual(i["br-lan"]["bridge_ports"],["eth0.20"])
                self.assertTrue(i["br-lan"]["bridge_vlan_filtering"])
                self.assertEqual(i["eth0.20"]["master"],"br-lan")
                self.assertTrue(i["eth0.20"]["bridge_vlans"][0]["untagged"])
                self.assertEqual(i["eth0.20"]["bridge_vlans"][1]["end"],110)
                self.assertEqual(i["veth-a"]["kind"],"virtual")
                self.assertEqual(i["wg0"]["subtype"],"wireguard")
                self.assertIsNone(i["br-lan"]["rx_crc_errors"])
                self.assertIsNone(i["vlan1"]["carrier_down_count"])
                self.assertEqual(old["summary"]["interfaces_total"],3)
                self.assertEqual(old["summary"]["vlans"],2)
                self.assertEqual(old["summary"]["bridges"],1)
                (s/"eth0.20"/"statistics/rx_bytes").write_text("300")
                (s/"eth0.20"/"statistics/rx_crc_errors").write_text("103")
                new=c.snapshot(old)
                rows={x["iface"]:x for x in c.metrics(new)}
                self.assertEqual(rows["eth0.20"]["rx_bits_delta"],1600)
                self.assertGreater(rows["eth0.20"]["rx_seconds"],0)
                self.assertNotIn("crc_delta",rows["eth0.20"])
                self.assertNotIn("carrier_down_count",rows["eth0.20"])
                self.assertEqual(rows["bond-b0"]["capacity_mbps"],2000)
                self.assertEqual(len(rows),len(new["interfaces"]))
                self.assertTrue(all(x["schema"]==2 for x in rows.values() if x["kind"]!="gateway"))
                # Reset only one direction: no invalid rate / denominator.
                (s/"eth0.20"/"statistics/rx_bytes").write_text("1")
                again={x["iface"]:x for x in c.metrics(c.snapshot(new))}
                self.assertNotIn("rx_bits_delta",again["eth0.20"])
                self.assertNotIn("rx_seconds",again["eth0.20"])
                self.assertIn("tx_seconds",again["eth0.20"])
    def test_proc_vlan_and_bridge_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=Discovery().setup(Path(d),BOND)
            (b/"bond-b0").unlink()
            data=t.normalize(None,None,None,None,None,vlan_text="VLAN Dev name | VLAN ID\nName-Type: VLAN_NAME_TYPE_RAW_PLUS_VID_NO_PAD\nvlan1 | 30 | eth0\n",proc4="Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\neth0 00000000 FE01A8C0 0003 0 0 0 00000000 0 0 0\n")
            interfaces,_=c.discover(s,b,data)
            i={x["name"]:x for x in interfaces}
            self.assertEqual(i["vlan1"]["vlan_id"],30)
            self.assertEqual(i["vlan1"]["parent"],"eth0")
            self.assertEqual(i["eth0"]["gateways"][0]["address"],"192.168.1.254")
            self.assertFalse(data["sources"]["addresses"])
    def test_ipv6_multipath_routes_and_bridge_ranges(self):
        data=t.normalize([],[],[{"dst":"default","table":12,"nexthops":[{"dev":"eth0","gateway":"fe80::1"},{"dev":"eth1","gateway":"fe80::2"}]}],
                         [{"dst":"fe80::1","dev":"eth0","state":["REACHABLE"]}],[])
        self.assertEqual(data["gateways"]["eth0"][0]["family"],6)
        self.assertEqual(data["gateways"]["eth0"][0]["neighbor_state"],"REACHABLE")
        self.assertIsNone(data["gateways"]["eth1"][0]["neighbor_state"])
    def test_active_backup_one_link_not_aggregate(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=Discovery().setup(Path(d),"Bonding Mode: fault-tolerance (active-backup)\nCurrently Active Slave: eth0\nMII Status: up\n"+member("eth0")+member("eth1","down"))
            _,bonds=c.discover(s,b)
            self.assertEqual(bonds[0]["status"],"degraded")
            self.assertEqual(bonds[0]["active_slave"],"eth0")
            self.assertEqual(bonds[0]["members_link_up"],1)
            self.assertIsNone(bonds[0]["capacity_mbps"])
    def test_virtual_only_no_lacp(self):
        with tempfile.TemporaryDirectory() as d:
            s,b=Discovery().setup(Path(d),BOND)
            (b/"bond-b0").unlink()
            for p in s.glob("eth*"): (p/"device").rmdir()
            with patch.object(c,"SYS",s),patch.object(c,"BONDS",b),patch.object(t,"inspect",return_value=t.normalize([],[],[],[],[])):
                snap=c.snapshot()
                self.assertEqual(snap["summary"]["lacp_total"],0)
                self.assertEqual(snap["summary"]["interfaces_total"],0)
                self.assertGreater(snap["summary"]["logical_total"],0)
                self.assertTrue(c.metrics(snap))
class History(unittest.TestCase):
    def test_alignment_gaps(self):
        data=[{"metric":{"iface":"eth0"},"values":[[120,"2"],[140,"NaN"],[150,"0"]]}]
        self.assertEqual(m.chart(data,120,150,10)["datasets"][0]["data"],[2,None,None,0])
    def test_duplicates_not_added(self):
        row={"metric":{"iface":"eth0"},"values":[[120,"2"]]}
        self.assertEqual(m.chart([row,row],120,120,10)["datasets"],[])
    def test_history(self):
        def query(vm,expr,span):
            self.assertEqual(span,(150,240,30))
            self.assertIn("[30s]",expr)
            return [{"metric":{"iface":"eth0"},"values":[[150,"2"]]}]
        with patch.object(m,"query",side_effect=query) as q:
            h=m.history("http://localhost",101,249,5)
            self.assertEqual(set(h),set(m.FIELDS));self.assertEqual(q.call_count,len(m.FIELDS))
            self.assertEqual(h["crc"]["datasets"][0]["data"],[2,None,None,None])
    def test_logical_rate_query(self):
        with patch.object(m,"query",return_value=[]) as q:
            m.history("http://localhost",101,249,5)
            exprs=[call.args[1] for call in q.call_args_list]
            self.assertTrue(any("sum_over_time(pr_network_rx_bits_delta" in expr and "sum_over_time(pr_network_rx_seconds" in expr and 'kind=~"vlan|bridge|bond|virtual"' in expr for expr in exprs))
            self.assertTrue(any('pr_network_link_down_delta{db="os-metrics",kind="interface"}' in expr for expr in exprs))
    def test_bad_ranges(self):
        with patch.object(m,"query") as q:
            for a in [(0,604801,5),(0,60,0),(30,0,10)]:
                self.assertFalse(m.history("vm",*a)["crc"]["datasets"])
            q.assert_not_called()
    def test_stale(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m,"CACHE",Path(d)/"snapshot"):
            self.assertFalse(m.current()["available"])
            m.CACHE.write_text(json.dumps({"timestamp":time.time()-60}))
            self.assertFalse(m.current()["available"])
            old={"schema":2,"timestamp":time.time(),"summary":{},"interfaces":[],"bonds":[],"boot":"private"}
            m.CACHE.write_text(json.dumps(old))
            self.assertFalse(m.current()["available"])
            m.CACHE.write_text(json.dumps(dict(old,revision=120)))
            self.assertTrue(m.current()["available"]);self.assertNotIn("boot",m.current())
class Activation(unittest.TestCase):
    @contextlib.contextmanager
    def sandbox(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"network.conf"
            with patch.object(ctl,"CONFIG",p),patch.object(ctl,"lock",contextlib.nullcontext),patch.object(ctl,"validate_base"),patch.object(ctl,"probe"),patch.object(ctl,"verify_rpc"),patch.object(ctl,"verify_alert_rpc"),patch.object(a,"activate"),patch.object(a,"deactivate"),patch.object(a,"read_rule",return_value=None),patch.object(a,"STATE",Path(d)/"state"),patch.object(ctl,"restart") as restart:
                yield p,restart
    def test_fresh_requires_all_types_and_schema(self):
        now=time.time()
        snap={"available":True,"schema":2,"interfaces":[{"name":"eth0","kind":"interface"},{"name":"eth0.20","kind":"vlan"}]}
        rows=[{"metric":{"iface":"eth0","kind":"interface"},"value":[now,str(now)]},{"metric":{"iface":"eth0.20","kind":"vlan"},"value":[now,str(now)]}]
        with patch.object(ctl.metrics,"current",return_value=snap),patch.object(ctl.metrics,"query",return_value=rows):
            self.assertTrue(ctl.fresh(now-20))
        with patch.object(ctl.metrics,"current",return_value=snap),patch.object(ctl.metrics,"query",return_value=rows[:1]):
            self.assertFalse(ctl.fresh(now-20))
        with patch.object(ctl.metrics,"current",return_value=dict(snap,schema=1)),patch.object(ctl.metrics,"query",return_value=rows):
            self.assertFalse(ctl.fresh(now-20))
    def test_success_and_remove(self):
        with self.sandbox() as (p,restart),patch.object(ctl,"wait",return_value=True):
            ctl.activate();self.assertTrue(p.is_file());restart.assert_not_called()
            ctl.deactivate();self.assertFalse(p.exists());restart.assert_called_once()
    def test_rollback_on_failure(self):
        with self.sandbox() as (p,restart),patch.object(ctl,"wait",return_value=False),self.assertRaisesRegex(RuntimeError,"Coleta"):
            neighbor=p.with_name("energy.conf");neighbor.write_text("untouched")
            try: ctl.activate()
            finally:
                self.assertFalse(p.exists());self.assertEqual(neighbor.read_text(),"untouched")
                self.assertEqual(restart.call_count,2)
    def test_unknown_config_refused(self):
        with self.sandbox() as (p,restart):
            p.write_text("external")
            with self.assertRaisesRegex(RuntimeError,"modificada"):ctl.deactivate()
            self.assertEqual(p.read_text(),"external");restart.assert_not_called()
    def test_preflight_reject(self):
        with self.sandbox() as (p,restart),patch.object(ctl,"probe",side_effect=RuntimeError("parser")):
            with self.assertRaisesRegex(RuntimeError,"parser"):ctl.activate()
            self.assertFalse(p.exists());restart.assert_not_called()

if __name__=="__main__":unittest.main(verbosity=2)
