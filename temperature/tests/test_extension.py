#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests off-device. Pass path to extracted originals to test exact archive."""
import ast
import importlib.util
import os
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch as mock, Mock, create_autospec

PROJECT=Path(__file__).resolve().parents[1]/'src'
sys.path.insert(0,str(PROJECT))
import installer as inst
ORIG=Path(sys.argv.pop(1)).resolve() if len(sys.argv)>1 and not sys.argv[1].startswith("-") else None

class FakeResponse:
    def __init__(self,payload): self.payload=json.dumps(payload).encode()
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self,*args): return self.payload

def fixture(rows):
    return {"status":"success","data":{"result":rows}}

def core(i, values, field, metric="sensors_temp_input"):
    return {"metric":{"__name__":metric,"chip":"coretemp-isa-0000","feature":f"core_{i}","db":"os-metrics"},field:values}

def soc(i, values, field):
    return {"metric":{"__name__":"sensors_temp_input","chip":f"soc_dts{i}-virtual-0","feature":"temp1","db":"os-metrics"},field:values}

def get_helper(name, rows):
    import urllib
    import urllib.parse
    import urllib.request
    n={"json":json,"time":time,"urllib":urllib,"VM_URL":"http://127.0.0.1:8428"}
    exec((PROJECT/"patches"/(name+".py.txt")).read_text(),n)
    fake=FakeResponse(fixture(rows))
    return n,mock.object(urllib.request,"urlopen",return_value=fake)

class Helpers(unittest.TestCase):
    def test_current(self):
        n,m=get_helper("dashboard",[core(i,[100,str(v)],"value") for i,v in enumerate([45,45,46,46])]+[
            soc(0,[100,"43"],"value"),soc(1,[100,"45"],"value"),
            core(0,[100,"105"],"value","sensors_temp_crit"),core(1,[100,"105"],"value","sensors_temp_crit")])
        with m:
            res=n["_pr_temperature_current"]()
        self.assertEqual((res["cpu_avg"],res["cpu_max"],res["soc_avg"]),(45.5,46.0,44.0))
        self.assertEqual(len(res["sensors"]),6)
        self.assertEqual(res["cpu_crit"],105)
    def test_current_missing_and_nan(self):
        n,m=get_helper("dashboard",[core(0,[100,"NaN"],"value"),soc(0,[100,"0"],"value")])
        with m: res=n["_pr_temperature_current"]()
        self.assertIsNone(res["cpu_max"]);self.assertEqual(res["soc_avg"],0);self.assertIsNone(res["cpu_crit"])
        with mock.object(n["urllib"].request,"urlopen",side_effect=TimeoutError):
            self.assertIsNone(n["_pr_temperature_current"]())
    def test_history_gaps(self):
        n,m=get_helper("metrics",[core(0,[[100,"45"],[120,"47"]],"values"),
            core(1,[[100,"46"],[110,"NaN"],[120,"48"]],"values"),soc(0,[[110,"42"]],"values")])
        with m: raw,summary=n["_pr_temperature_history"](100,120,10)
        self.assertEqual(raw["labels"],[100,110,120])
        self.assertEqual(raw["datasets"][0]["data"],[45,None,47])
        self.assertEqual(summary["datasets"][0]["data"],[45.5,None,47.5])
        self.assertEqual(summary["datasets"][1]["data"],[46,None,48])
        self.assertEqual(summary["datasets"][2]["data"],[None,42,None])
    def test_real_shifted_timestamps(self):
        # User diagnostic: requested start ends ...339, VM returned ...320.
        start=1798636339
        points=[[1798636320,"45"],[1798636380,"46"],[1798636440,"46"]]
        rows=[core(i,points,"values") for i in range(4)]+[soc(i,points,"values") for i in range(2)]
        n,m=get_helper("metrics",rows)
        with m as url:
            raw,summary=n["_pr_temperature_history"](start,start+3600,60)
        self.assertEqual(raw["labels"][:3],[1798636320,1798636380,1798636440])
        self.assertEqual(raw["datasets"][0]["data"][:4],[45,46,46,None])
        self.assertEqual(summary["datasets"][0]["data"][:4],[45,46,46,None])
        self.assertEqual(len(raw["datasets"]),6)
        self.assertIn("start=1798636320",url.call_args.args[0])
    def test_all_sensors_missing_interior(self):
        n,m=get_helper("metrics",[core(0,[[100,"45"],[120,"47"]],"values")])
        with m: raw,summary=n["_pr_temperature_history"](100,120,10)
        self.assertEqual(raw["labels"],[100,110,120])
        self.assertEqual(raw["datasets"][0]["data"],[45,None,47])
    def test_rpc_rejects_null_history(self):
        chart={"labels":[1,2],"datasets":[{"label":"Core 0","data":[None,None]}]}
        obj={"cpu":{},"memory":{},"traffic":{},"temperature":chart,"temperature_summary":chart}
        with mock.object(inst,"run",return_value=json.dumps(obj)):
            with self.assertRaisesRegex(RuntimeError,"nenhum ponto"):
                inst.check_rpc()
    def test_rpc_accepts_numeric_history(self):
        chart={"labels":[1,2],"datasets":[{"label":"Core 0","data":[None,46]}]}
        obj={"cpu":{},"memory":{},"traffic":{},"temperature":chart,"temperature_summary":chart}
        with mock.object(inst,"run",side_effect=[json.dumps(obj),json.dumps({"result":{"memory":{},"temperature":{"sensors":[{}]}}})]):
            inst.check_rpc()
    def test_invalid_range(self):
        n,m=get_helper("metrics",[])
        with m as url:
            raw,_=n["_pr_temperature_history"](0,604801,5)
            self.assertFalse(raw["labels"]);url.assert_not_called()
    def test_reload_waits_for_updated_expressions(self):
        def api(values):
            rules=[]
            for line in inst.make_rules(*values).decode().splitlines():
                if line.startswith("      - alert: "):
                    name=line.split(": ",1)[1]
                elif line.startswith("        expr: "):
                    rules.append({"name":name,"query":json.loads(line.split(": ",1)[1])})
            return FakeResponse({"status":"success","data":{"groups":[{"name":"projeto_root_temperature","rules":rules}]}})
        with mock.object(inst,"run",return_value="123"),mock.object(inst.Path,"read_bytes",return_value=b"/usr/bin/vmalert\0"),mock.object(inst.os,"kill") as kill,mock.object(inst.time,"sleep"),mock.object(inst.urllib.request,"urlopen",side_effect=[api([70,80,90]),api([71,81,91])]) as url:
            inst.reload_alerts(True,limits=[71,81,91])
            self.assertEqual(url.call_count,2)
            kill.assert_called_once_with(123,inst.signal.SIGHUP)
        with mock.object(inst,"run",return_value="123"),mock.object(inst.Path,"read_bytes",return_value=b"/usr/bin/vmalert\0"),mock.object(inst.os,"kill"),mock.object(inst.time,"sleep"),mock.object(inst.time,"monotonic",side_effect=[0,1,16]),mock.object(inst.urllib.request,"urlopen",return_value=api([70,80,90])):
            with self.assertRaisesRegex(RuntimeError,"não confirmou"):
                inst.reload_alerts(True,limits=[71,81,91])
    def test_rules_bounds(self):
        self.assertRaises(ValueError,inst.make_rules,80,70,90)
        rule=inst.make_rules(70,80,90).decode()
        self.assertEqual(rule.count("      - alert:"),10)
        self.assertIn("absent_over_time",rule)
        self.assertIn('interval: "30s"',rule)

class RpcStartup(unittest.TestCase):
    def clock(self):
        t=[0.]
        def monotonic():return t[0]
        def sleep(seconds):t[0]+=seconds
        return t,monotonic,sleep

    def test_parse_actual_signature(self):
        signature="'ns.telegraf' @1f4e2309\n"
        signature+='\n'.join('        "'+x+'":{}' for x in sorted(inst.RPC_NATIVE|inst.RPC_THERMAL|inst.RPC_NETWORK))
        with mock.object(inst,"run",return_value=signature):
            self.assertEqual(inst.registered_rpc_methods(),inst.RPC_NATIVE|inst.RPC_THERMAL|inst.RPC_NETWORK)

    def test_delayed_registration_beyond_old_10_seconds(self):
        t,clock,sleep=self.clock()
        def methods(**kwargs):
            if t[0]<14:raise RuntimeError("Not found")
            if t[0]<26:return inst.RPC_NATIVE
            return inst.RPC_NATIVE|inst.RPC_THERMAL|inst.RPC_NETWORK
        with mock.object(inst.time,"monotonic",side_effect=clock),mock.object(inst.time,"sleep",side_effect=sleep),mock.object(inst,"registered_rpc_methods",side_effect=methods):
            inst.wait_rpcd(True)
        self.assertEqual(t[0],26)

    def test_timeout_if_only_old_signature(self):
        t,clock,sleep=self.clock()
        with mock.object(inst.time,"monotonic",side_effect=clock),mock.object(inst.time,"sleep",side_effect=sleep),mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE):
            with self.assertRaisesRegex(RuntimeError,"pr-temperature-get"):
                inst.wait_rpcd(True,timeout=90)
        self.assertEqual(t[0],90)

    def test_recovery_waits_for_old_signature(self):
        t,clock,sleep=self.clock()
        def methods(**kwargs):
            return inst.RPC_NATIVE|inst.RPC_THERMAL if t[0]<12 else inst.RPC_NATIVE
        with mock.object(inst.time,"monotonic",side_effect=clock),mock.object(inst.time,"sleep",side_effect=sleep),mock.object(inst,"registered_rpc_methods",side_effect=methods):
            inst.wait_rpcd(False)
        self.assertEqual(t[0],12)

    def test_single_restart(self):
        with mock.object(inst,"run") as cmd,mock.object(inst,"wait_rpcd") as wait:
            inst.refresh_rpcd(True)
            cmd.assert_called_once_with("/etc/init.d/rpcd","restart",timeout=60)
            wait.assert_called_once_with(True)

    def test_preflight_accepts_real_contract_and_rejects_missing_method(self):
        declared={name:{} for name in inst.RPC_NATIVE}
        declared.update({"pr-network-availability":{},"pr-network-get":{},"pr-network-set":{"settings":[],"previous":[]},"pr-temperature-get":{},"pr-temperature-set":{"warning":0,"critical":0,"emergency":0,"previous":[]}})
        with mock.object(inst,"check_auth_helper"),mock.object(inst,"run",return_value=json.dumps(declared)):
            inst.preflight_thermal_rpc(b"test")
        del declared["pr-temperature-get"]
        with mock.object(inst,"check_auth_helper"),mock.object(inst,"run",return_value=json.dumps(declared)):
            with self.assertRaisesRegex(RuntimeError,"métodos esperados"):
                inst.preflight_thermal_rpc(b"test")

    def test_native_helper_selftest(self):
        with mock.object(inst,"run") as cmd:
            inst.check_auth_helper()
            self.assertEqual(cmd.call_args.kwargs["env"]["NS_API_USER"],"root")
            self.assertIn("caller_is_superuser(EUci())",cmd.call_args.args[2])
    def test_authenticated_readback(self):
        outputs=[json.dumps({"limits":[70,80,90],"can_edit":True}),json.dumps({"limits":[70,80,90],"can_edit":False})]
        with mock.object(inst,"run",side_effect=outputs) as cmd:
            inst.check_authorization_readback({"limits":[70,80,90]})
            self.assertEqual(cmd.call_args_list[0].kwargs["env"]["NS_API_USER"],"root")
            self.assertNotIn("NS_API_USER",cmd.call_args_list[1].kwargs["env"])
            self.assertTrue(all(c.args[2]=="pr-temperature-get" for c in cmd.call_args_list))
        with mock.object(inst,"run",return_value=json.dumps({"limits":[70,80,90],"can_edit":False})):
            with self.assertRaisesRegex(RuntimeError,"autorização"):
                inst.check_authorization_readback({"limits":[70,80,90]})
    def test_readback(self):
        with mock.object(inst,"run",return_value=json.dumps({"limits":[70,80,90],"can_edit":False})):
            inst.check_thermal_readback({"limits":[70,80,90]})
            with self.assertRaisesRegex(RuntimeError,"não confirmou"):
                inst.check_thermal_readback({"limits":[71,81,91]})

class ThermalRPC(unittest.TestCase):
    def setUp(self):
        self.ns={"os":os,"sys":sys}
        exec((PROJECT/"patches/thermal_rpc.py.txt").read_text(),self.ns)
        self.native=types.ModuleType("nethsec.users")
        self.uci=types.ModuleType("euci")
        self.uci_instance=object()
        self.uci.EUci=Mock(return_value=self.uci_instance)
        # Match the precise native 8.9.0 signature discovered on Homelab-FW.
        self.native.caller_is_superuser=create_autospec(lambda uci: True,return_value=True)
        self.backend=types.ModuleType("installer")
        self.backend.get_limits=Mock(return_value=[70,80,90])
        self.backend.valid_limits=inst.valid_limits
        self.backend.LimitsConflict=inst.LimitsConflict
        self.backend.limits=Mock()
        self.payload={"warning":71,"critical":81,"emergency":91,"previous":[70,80,90]}
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.dict(sys.modules,{"nethsec.users":self.native,"euci":self.uci,"installer":self.backend}))
        self.stack.enter_context(mock.dict(os.environ,{"NS_API_USER":"root"}))
        self.stack.enter_context(mock.object(sys,"path",sys.path[:]))
    def rpc(self,action,payload):
        return self.ns["_pr_limits_rpc"](action,payload)
    def test_authorized(self):
        self.assertEqual(self.rpc("pr-temperature-get",{}),{"limits":[70,80,90],"can_edit":True})
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"ok":True,"limits":[71,81,91]})
        self.backend.limits.assert_called_once_with(71,81,91,previous=[70,80,90])
        self.native.caller_is_superuser.assert_called_with(self.uci_instance)
    def test_unauthorized_and_spoofed(self):
        self.native.caller_is_superuser.return_value=False
        self.assertFalse(self.rpc("pr-temperature-get",{})["can_edit"])
        self.assertEqual(self.rpc("pr-temperature-set",dict(self.payload,user="root",NS_API_USER="root")),{"error":"forbidden"})
        self.backend.limits.assert_not_called()
    def test_no_caller(self):
        os.environ.pop("NS_API_USER")
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"error":"forbidden"})
        self.backend.limits.assert_not_called()
        self.native.caller_is_superuser.assert_not_called()
    def test_uci_init_failure(self):
        self.uci.EUci.side_effect=RuntimeError("UCI unavailable")
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"error":"forbidden"})
        self.backend.limits.assert_not_called()
    def test_native_truthiness_with_actual_argument(self):
        self.native.caller_is_superuser.return_value=1
        self.assertTrue(self.rpc("pr-temperature-get",{})["can_edit"])
        self.native.caller_is_superuser.assert_called_with(self.uci_instance)
    def test_helper_failure(self):
        self.native.caller_is_superuser.side_effect=RuntimeError("missing")
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"error":"forbidden"})
        self.backend.limits.assert_not_called()
    def test_invalid_args(self):
        for bad in [None,[],dict(self.payload,warning=True),dict(self.payload,warning="71"),
                    dict(self.payload,critical=105),dict(self.payload,warning=39),
                    dict(self.payload,previous=[70,80]),dict(self.payload,emergency=91.5),
                    dict(self.payload,command="hi")]:
            self.assertEqual(self.rpc("pr-temperature-set",bad),{"ok":False,"reason":"invalid"})
        self.backend.limits.assert_not_called()
    def test_backend_conflict_and_failure(self):
        self.backend.limits.side_effect=inst.LimitsConflict()
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"ok":False,"reason":"conflict"})
        self.backend.limits.side_effect=RuntimeError("private detail")
        self.assertEqual(self.rpc("pr-temperature-set",self.payload),{"ok":False,"reason":"unavailable"})

@unittest.skipUnless(ORIG,"originais não fornecidos")
class Integration(unittest.TestCase):
    def setup_root(self, path):
        root=path/"root"; state=path/"state"; state.mkdir()
        for p in list(inst.MANIFEST["files"])+list(inst.MANIFEST["guards"]):
            dest=root/p;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ORIG/p,dest)
        return root,state
    @contextlib.contextmanager
    def sandbox(self, path, fail=False):
        root,state=self.setup_root(path)
        with contextlib.ExitStack() as st:
            for k,v in dict(ROOT=root,STATE=state,version=lambda:None,require_root=lambda:None,
                           query=lambda *a:[{}],validate_rules=lambda *a:None,
                           check_rpc=(lambda:(_ for _ in ()).throw(RuntimeError("RPC mock failure"))) if fail else lambda:None,
                           refresh_rpcd=lambda expected,**kwargs:None,preflight_thermal_rpc=lambda raw:None,check_thermal_rpc=lambda:None,reload_alerts=lambda expected,**kwargs:None).items():
                st.enter_context(mock.object(inst,k,v))
            yield root,state
    def assert_original(self,root):
        for p,h in inst.MANIFEST["files"].items():
            self.assertEqual(inst.sha(root/p),h["original"])
        self.assertFalse((root/inst.RULE).exists())
    def test_patch_hash_and_syntax(self):
        for p,h in inst.MANIFEST["files"].items():
            data=(ORIG/p).read_bytes()
            self.assertEqual(inst.digest(data),h["original"])
            result=inst.patch("/"+p,data)
            self.assertEqual(inst.digest(result),h["patched"])
            if "/rpcd/" in p: compile(result,p,"exec")
            elif shutil.which("node"):
                with tempfile.TemporaryDirectory() as d:
                    f=Path(d)/"check.mjs";f.write_bytes(result)
                    subprocess.run(["node","--check",str(f)],check=True)
    def test_install_limits_rollback(self):
        with tempfile.TemporaryDirectory() as d, self.sandbox(Path(d)) as (root,state):
            inst.install(70,80,90)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            self.assertTrue((root/inst.RULE).exists())
            inst.limits(72,82,92)
            self.assertEqual(inst.load_state()["limits"],[72,82,92])
            inst.rollback()
            self.assert_original(root)
    def install_previous(self):
        old_dir=os.environ.get("PR_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with mock.object(inst,"MANIFEST",inst.PREVIOUS),mock.object(inst,"patch",m.patch):
            inst.install(72,82,92)
    def install_previous_auth(self):
        old_dir=os.environ.get("PR_AUTH_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_AUTH_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_auth_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with mock.object(inst,"MANIFEST",inst.AUTH_PREVIOUS),mock.object(inst,"patch",m.patch):
            inst.install(72,82,92)
    def test_energy_bridge_migration_from_105(self):
        old_dir=os.environ.get("PR_ENERGY_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_ENERGY_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_energy_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.ENERGY_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(71,81,91)
            before=inst.load_state()
            rules=(root/inst.RULE).read_bytes()
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[71,81,91])
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            self.assertEqual((root/inst.RULE).read_bytes(),rules)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            conf=root/"etc/telegraf.conf.d/projeto-root-energy.conf"
            conf.parent.mkdir(parents=True,exist_ok=True)
            conf.write_text("# active")
            with self.assertRaisesRegex(RuntimeError,"energia"):
                inst.rollback()
            conf.unlink()
            inst.rollback()
            self.assert_original(root)
    def test_network_bridge_migration_from_106(self):
        old_dir=os.environ.get("PR_NETWORK_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_NETWORK_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_network_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.NETWORK_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(60,70,80)
            before=inst.load_state()
            rules=(root/inst.RULE).read_bytes()
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[60,70,80])
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            self.assertEqual((root/inst.RULE).read_bytes(),rules)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            conf=root/"etc/telegraf.conf.d/projeto-root-network-health.conf"
            conf.parent.mkdir(parents=True,exist_ok=True)
            conf.write_text("# active")
            with self.assertRaisesRegex(RuntimeError,"Network Health"): inst.rollback()
            conf.unlink()
            inst.rollback()
            self.assert_original(root)
    def test_vlan_ui_only_migration_from_107(self):
        old_dir=os.environ.get("PR_VLAN_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_VLAN_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_vlan_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.VLAN_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(60,70,80)
            before=inst.load_state()
            rules=(root/inst.RULE).read_bytes()
            rpcs={p:(root/p).read_bytes() for p in inst.MANIFEST["files"] if p.endswith("ns.dashboard")}
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart,mock.object(inst,"check_rpc",side_effect=RuntimeError("falha simulada")):
                with self.assertRaisesRegex(RuntimeError,"falha simulada"):
                    inst.upgrade()
                restart.assert_called_once_with(True)
                self.assertEqual(inst.load_state(),before)
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[60,70,80])
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            self.assertEqual((root/inst.RULE).read_bytes(),rules)
            for p,raw in rpcs.items(): self.assertEqual((root/p).read_bytes(),raw)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            inst.rollback()
            self.assert_original(root)
    def test_fix_ui_only_migration_from_108(self):
        old_dir=os.environ.get("PR_FIX_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_FIX_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_fix_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.FIX_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(60,70,80)
            before=inst.load_state()
            rules=(root/inst.RULE).read_bytes()
            rpcs={p:(root/p).read_bytes() for p in inst.MANIFEST["files"] if p.endswith("ns.dashboard")}
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart,mock.object(inst,"check_rpc",side_effect=RuntimeError("falha simulada")):
                with self.assertRaisesRegex(RuntimeError,"falha simulada"):
                    inst.upgrade()
                restart.assert_called_once_with(True)
                self.assertEqual(inst.load_state(),before)
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[60,70,80])
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            self.assertEqual((root/inst.RULE).read_bytes(),rules)
            for p,raw in rpcs.items(): self.assertEqual((root/p).read_bytes(),raw)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            inst.rollback()
            self.assert_original(root)
    def test_alert_migration_from_109(self):
        old_dir=os.environ.get("PR_ALERT_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_ALERT_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_alert_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.ALERT_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(60,70,80)
            before=inst.load_state()
            rules=(root/inst.RULE).read_bytes()
            rpcs={p:(root/p).read_bytes() for p in inst.MANIFEST["files"] if p.endswith("ns.dashboard")}
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart,mock.object(inst,"check_rpc",side_effect=RuntimeError("falha simulada")):
                with self.assertRaisesRegex(RuntimeError,"falha simulada"):
                    inst.upgrade()
                restart.assert_called_once_with(True)
                self.assertEqual(inst.load_state(),before)
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[60,70,80])
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            self.assertEqual((root/inst.RULE).read_bytes(),rules)
            for p,raw in rpcs.items(): self.assertEqual((root/p).read_bytes(),raw)
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            inst.rollback()
            self.assert_original(root)
    def test_wan_migration_from_110(self):
        old_dir=os.environ.get("PR_WAN_OLD_SOURCE")
        if not old_dir: self.skipTest("PR_WAN_OLD_SOURCE não fornecido")
        spec=importlib.util.spec_from_file_location("old_wan_build",Path(old_dir)/"patches/build.py")
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            with mock.object(inst,"MANIFEST",inst.WAN_PREVIOUS),mock.object(inst,"patch",m.patch):
                inst.install(60,70,80)
            before=inst.load_state()
            raw_rules=(root/inst.RULE).read_bytes()
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL|inst.RPC_NETWORK_OLD),mock.object(inst,"refresh_rpcd") as restart,mock.object(inst,"check_rpc",side_effect=RuntimeError("falha simulada")):
                with self.assertRaisesRegex(RuntimeError,"falha simulada"): inst.upgrade()
                self.assertEqual(inst.load_state(),before)
                restart.assert_called_once_with(True)
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL|inst.RPC_NETWORK_OLD),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade();restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state()["limits"],[60,70,80])
            self.assertEqual((root/inst.RULE).read_bytes(),raw_rules)
            self.assertEqual(inst.load_state()["backup"],before["backup"])
            for p,h in inst.MANIFEST["files"].items(): self.assertEqual(inst.sha(root/p),h["patched"])
            inst.rollback();self.assert_original(root)
    def test_auth_migration_from_104_no_rpc_restart(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous_auth()
            before=inst.load_state()
            keep={inst.RULE}
            snapshots={p:(root/p).read_bytes() for p in keep}
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart:
                inst.upgrade()
                restart.assert_called_once_with(True)
            after=inst.load_state()
            self.assertEqual(after["backup"],before["backup"])
            self.assertEqual(after["limits"],[72,82,92])
            for p,raw in snapshots.items():self.assertEqual((root/p).read_bytes(),raw)
            for p,h in inst.MANIFEST["files"].items():self.assertEqual(inst.sha(root/p),h["patched"])
    def test_auth_migration_rollback_same_rpc_schema(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous_auth()
            before=inst.load_state()
            with mock.object(inst,"registered_rpc_methods",return_value=inst.RPC_NATIVE|inst.RPC_THERMAL),mock.object(inst,"refresh_rpcd") as restart,mock.object(inst,"check_rpc",side_effect=RuntimeError("failure")):
                with self.assertRaisesRegex(RuntimeError,"failure"):
                    inst.upgrade()
                restart.assert_called_once_with(True)
            self.assertEqual(inst.load_state(),before)
            self.assertFalse((state/"dashboard-upgrade-pending.json").exists())
            for p,h in inst.AUTH_PREVIOUS["files"].items():self.assertEqual(inst.sha(root/p),h["patched"])
    def test_migrate_preserves_dashboard_rules_and_backup(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous()
            before=inst.load_state()
            keep=[p for p,h in inst.MANIFEST["files"].items() if h["patched"]==inst.PREVIOUS["files"][p]["patched"]]+[inst.RULE]
            snapshots={p:(root/p).read_bytes() for p in keep}
            inst.upgrade()
            after=inst.load_state()
            self.assertEqual(after["backup"],before["backup"])
            self.assertEqual(after["limits"],[72,82,92])
            for p,raw in snapshots.items():self.assertEqual((root/p).read_bytes(),raw)
            for p,h in inst.MANIFEST["files"].items():self.assertEqual(inst.sha(root/p),h["patched"])
            inst.upgrade() # repeated activation is idempotent
            inst.rollback()
            self.assert_original(root)
    def test_migration_rpc_failure_restores_previous_metrics(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous()
            before=inst.load_state()
            with mock.object(inst,"check_rpc",side_effect=RuntimeError("RPC mock failure")):
                with self.assertRaisesRegex(RuntimeError,"RPC mock failure"):inst.upgrade()
            self.assertEqual(inst.load_state(),before)
            for p,h in inst.PREVIOUS["files"].items():self.assertEqual(inst.sha(root/p),h["patched"])
            self.assertFalse((state/"dashboard-upgrade-pending.json").exists())
            inst.rollback();self.assert_original(root)
    def test_interrupted_migration_recovers_and_retries(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous()
            before=inst.load_state()
            changed=[p for p,h in inst.MANIFEST["files"].items() if h["patched"]!=inst.PREVIOUS["files"][p]["patched"]]
            folder,items=inst.archive(changed)
            inst.write_json(state/"dashboard-upgrade-pending.json",{"backup":str(folder),"items":items,
                "old":{p:inst.PREVIOUS["files"][p]["patched"] for p in changed},
                "new":{p:inst.MANIFEST["files"][p]["patched"] for p in changed}})
            p=changed[0]
            inst.atomic(root/p,inst.patch("/"+p,(Path(before["backup"])/p).read_bytes()),items[p]["mode"])
            inst.upgrade()
            for p,h in inst.MANIFEST["files"].items():self.assertEqual(inst.sha(root/p),h["patched"])
            self.assertFalse((state/"dashboard-upgrade-pending.json").exists())
            inst.rollback();self.assert_original(root)
    def test_failed_recovery_keeps_journal_until_registration(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous()
            with mock.object(inst,"refresh_rpcd",side_effect=[RuntimeError("new timeout"),RuntimeError("old timeout")]):
                with self.assertRaisesRegex(RuntimeError,"old timeout"):
                    inst.upgrade()
            self.assertTrue((state/"dashboard-upgrade-pending.json").exists())
            for p,h in inst.PREVIOUS["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])
            inst.upgrade()
            self.assertFalse((state/"dashboard-upgrade-pending.json").exists())
            for p,h in inst.MANIFEST["files"].items():
                self.assertEqual(inst.sha(root/p),h["patched"])

    def test_migration_refuses_unknown_files(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            self.install_previous()
            p=root/"usr/libexec/rpcd/ns.dashboard"
            p.write_bytes(p.read_bytes()+b"\n# externally modified")
            with self.assertRaisesRegex(RuntimeError,"alterado externamente"):inst.upgrade()
            self.assertTrue(p.read_bytes().endswith(b"# externally modified"))
    def test_read_write_limits_and_conflict(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            inst.install(70,80,90)
            self.assertEqual(inst.get_limits(),[70,80,90])
            with self.assertRaises(inst.LimitsConflict):
                inst.limits(71,81,91,previous=[72,82,92])
            self.assertEqual(inst.get_limits(),[70,80,90])
            inst.limits(71,81,91,previous=[70,80,90])
            self.assertEqual(inst.get_limits(),[71,81,91])
    def test_unconfirmed_reload_restores_previous_rule(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            inst.install(70,80,90)
            before=(root/inst.RULE).read_bytes()
            with mock.object(inst,"reload_alerts",side_effect=[RuntimeError("not confirmed"),None]) as reload:
                with self.assertRaisesRegex(RuntimeError,"not confirmed"):
                    inst.limits(72,82,92)
                self.assertEqual(reload.call_args.kwargs["limits"],[70,80,90])
            self.assertEqual((root/inst.RULE).read_bytes(),before)
            self.assertEqual(inst.get_limits(),[70,80,90])
            self.assertFalse((state/"limits-pending.json").exists())
    def test_rpc_methods_and_legends(self):
        p="www-ns/assets/MetricsView-wg46znQH.js"
        result=inst.patch("/"+p,(ORIG/p).read_bytes()).decode()
        self.assertIn('title:`Temperatura média e máxima`,chart:prSummary.value,"dataset-suffix":`°C`,"show-legend":!1',result)
        self.assertIn('title:`Temperatura por sensor`,chart:prIndividual.value,"dataset-suffix":`°C`,"show-legend":!1',result)
        self.assertIn('name:`thermal`,label:`Configuração térmica`',result)
        self.assertIn('N(PRThermalSettings,{key:2})',result)
        p="usr/libexec/rpcd/ns.telegraf"
        result=inst.patch("/"+p,(ORIG/p).read_bytes()).decode()
        self.assertIn('"pr-temperature-get": {},',result)
        self.assertIn('"pr-temperature-set": {"warning": 0, "critical": 0, "emergency": 0, "previous": []}',result)
    def test_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as d, self.sandbox(Path(d),fail=True) as (root,state):
            with self.assertRaisesRegex(RuntimeError,"RPC mock failure"):inst.install(70,80,90)
            self.assert_original(root);self.assertIsNone(inst.load_state())
    def test_refuse_changed_file(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            p=root/next(iter(inst.MANIFEST["files"]))
            p.write_bytes(p.read_bytes()+b"# edited")
            with self.assertRaisesRegex(RuntimeError,"alterado"):inst.install(70,80,90)
            self.assertFalse((root/inst.RULE).exists())
    def test_refuse_rollback_over_upgrade(self):
        with tempfile.TemporaryDirectory() as d,self.sandbox(Path(d)) as (root,state):
            inst.install(70,80,90)
            p=root/next(iter(inst.MANIFEST["files"]))
            p.write_bytes(b"updated firmware")
            with self.assertRaisesRegex(RuntimeError,"bloqueado"):inst.rollback()
            self.assertEqual(p.read_bytes(),b"updated firmware")
            self.assertTrue((root/inst.RULE).exists())

if __name__=="__main__": unittest.main(verbosity=2)
