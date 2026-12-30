import contextlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import collector as c
import metrics as m
import energyctl as ctl

RANGE=100_000_000_000
def state(t,package=10_000_000,core=6_000_000,boot="boot"):
    values={"package":{"name":"package-0","range_uj":RANGE,"energy_uj":package}}
    if core is not None: values["core"]={"name":"core","range_uj":RANGE,"energy_uj":core}
    return {"boot":boot,"mono":t,"zones":values}

class Collector(unittest.TestCase):
    def test_power(self):
        s=c.samples(state(0),state(10,40_000_000,26_000_000))
        self.assertEqual(s["package"],{"power_w":3,"energy_j":30,"seconds":10})
        self.assertEqual(s["core"]["power_w"],2)
        self.assertEqual(c.line_protocol(s).count("domain="),2)
    def test_json_contract(self):
        rows=json.loads(c.json_protocol(c.samples(state(0),state(10,40_000_000,26_000_000))))["samples"]
        self.assertEqual({r["domain"]:r["power_w"] for r in rows},{"package":3,"core":2})
        self.assertTrue(all(set(r)=={"domain","power_w","energy_j","seconds"} for r in rows))
        self.assertEqual(json.loads(c.json_protocol({})),{"samples":[]})
    def test_wrap(self):
        s=c.samples(state(0,RANGE-10_000_000),state(10,20_000_000))
        self.assertEqual(s["package"]["power_w"],3)
    def test_missing(self):
        self.assertEqual(c.samples(None,state(0)),{})
        self.assertEqual(c.samples(state(0),state(50)),{})
        self.assertEqual(c.samples(state(0),state(1,boot="other")),{})
        self.assertEqual(c.samples(state(1),state(1)),{})
    def test_invalid_spike_and_multiwrap(self):
        bad=state(10,RANGE-1)
        self.assertNotIn("package",c.samples(state(0),bad))
        a,b=state(0),state(10)
        for s in (a,b): s["zones"]["package"]["range_uj"]=200_000_000
        self.assertNotIn("package",c.samples(a,b))
    def test_single_package_and_optional_core(self):
        self.assertEqual(set(c.samples(state(0,core=None),state(10,40_000_000,core=None))),{"package"})
    def test_zero_is_valid(self):
        self.assertEqual(c.samples(state(0),state(10))["package"]["power_w"],0)
    def test_read_only_fixed_zones(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(c,"SYS",Path(d)):
            for dirname,name in [("intel-rapl:0","package-0"),("intel-rapl:0:0","core"),("intel-rapl:1","package-1")]:
                p=Path(d)/dirname;p.mkdir()
                (p/"name").write_text(name)
                (p/"max_energy_range_uj").write_text(str(RANGE))
                (p/"energy_uj").write_text("10000000")
            (Path(d)/"duplicate").symlink_to(Path(d)/"intel-rapl:0")
            self.assertEqual(set(c.zones()),{"package","core"})
            (Path(d)/"intel-rapl:0:0/name").write_text("dram")
            self.assertEqual(set(c.zones()),{"package"})
    def test_collect_persists_first_sample(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(c,"RUN",Path(d)/"run"),mock.patch.object(c,"snapshot",side_effect=[state(0),state(10,40_000_000)]):
            self.assertEqual(c.collect(),{})
            self.assertEqual(c.collect()["package"]["power_w"],3)
            self.assertEqual(json.loads((c.RUN/"sample.json").read_text())["mono"],10)
    def test_probe_state_free(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(c,"RUN",Path(d)/"run"),mock.patch.object(c,"snapshot",side_effect=[state(0),state(2,16_000_000)]),mock.patch.object(c.time,"sleep"):
            self.assertEqual(c.probe()["package"]["power_w"],3)
            self.assertFalse(c.RUN.exists())

class Metrics(unittest.TestCase):
    def test_current_domains(self):
        rows=[{"metric":{"domain":"package"},"value":[0,"3.25"]},{"metric":{"domain":"core"},"value":[0,"2.5"]}]
        with mock.patch.object(m,"query",return_value=rows) as q:
            self.assertEqual(m.current("http://localhost"),{"package_w":3.25,"core_w":2.5})
            self.assertIn("[35s]",q.call_args.args[1])
    def test_missing_duplicate(self):
        for rows in [[],[{"metric":{"domain":"package"},"value":[0,"4"]}]*2,[{"metric":{"domain":"package"},"value":[0,"NaN"]}]]:
            with mock.patch.object(m,"query",return_value=rows):
                self.assertIsNone(m.current("vm")["package_w"])
    def test_aligned_buckets_and_gaps(self):
        def q(vm,expr,span):
            self.assertEqual(span,(120,240,60))
            if "3600" in expr:
                self.assertIn('domain="package"',expr)
                return [{"metric":{"domain":"package"},"values":[[120,"0.05"],[240,"0.07"]]}]
            self.assertIn("pr_energy_seconds",expr)
            return [{"metric":{"domain":"package"},"values":[[120,"3"],[240,"4.2"]]},{"metric":{"domain":"core"},"values":[[120,"2"],[180,"NaN"]]}]
        with mock.patch.object(m,"query",side_effect=q):
            d=m.history("vm",10,250,60)
            self.assertEqual(d["power"]["labels"],[120,180,240])
            self.assertEqual(d["power"]["datasets"][0]["data"],[3,None,4.2])
            self.assertEqual(d["energy"]["datasets"][0]["data"],[.05,None,.07])
    def test_bad_range(self):
        with mock.patch.object(m,"query") as q:
            for a in [(-1,30,10),(0,9999999,60),(0,30,0),(0,30,5.5)]:
                self.assertEqual(m.history("vm",*a)["power"]["datasets"],[])
            q.assert_not_called()
    def test_separate_query_failures(self):
        with mock.patch.object(m,"query",side_effect=[RuntimeError(),[]]):
            self.assertEqual(m.history("vm",0,60,10)["power"]["datasets"],[])

class Activation(unittest.TestCase):
    @contextlib.contextmanager
    def sandbox(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"energy.conf"
            with mock.patch.object(ctl,"CONFIG",p),mock.patch.object(ctl,"lock",contextlib.nullcontext),mock.patch.object(ctl,"validate_base"),mock.patch.object(ctl,"preflight",return_value="json"),mock.patch.object(ctl,"print_current"),mock.patch.object(ctl,"restart_telegraf") as restart:
                yield p,restart
    def test_activation_and_deactivation(self):
        with self.sandbox() as (p,restart),mock.patch.object(ctl,"wait_fresh",return_value=True):
            ctl.activate()
            self.assertEqual(p.read_bytes(),ctl.template())
            restart.assert_not_called()
            ctl.deactivate()
            self.assertFalse(p.exists())
            restart.assert_called_once()
    def test_failure_rolls_back_only_energy(self):
        with self.sandbox() as (p,restart),mock.patch.object(ctl,"wait_fresh",return_value=False):
            other=p.with_name("sensors.conf");other.write_text("native")
            with self.assertRaisesRegex(RuntimeError,"não confirmada"): ctl.activate()
            self.assertFalse(p.exists())
            self.assertEqual(other.read_text(),"native")
            self.assertEqual(restart.call_count,2)
    def test_all_formats_recognized(self):
        with self.sandbox() as (p,restart):
            for fmt,content in ctl.templates().items():
                p.write_bytes(content)
                self.assertEqual(ctl.config_format(),fmt)
                ctl.deactivate()
                self.assertFalse(p.exists())
    def test_legacy_rollback_on_failed_migration(self):
        with self.sandbox() as (p,restart),mock.patch.object(ctl,"fresh",return_value=False),mock.patch.object(ctl,"wait_fresh",return_value=False):
            p.write_bytes(ctl.templates()["influx"])
            with self.assertRaisesRegex(RuntimeError,"não confirmada"): ctl.activate()
            self.assertEqual(ctl.config_format(),"influx")
    def test_failed_preflight_leaves_no_config(self):
        with self.sandbox() as (p,restart),mock.patch.object(ctl,"preflight",side_effect=RuntimeError("parser")):
            with self.assertRaisesRegex(RuntimeError,"parser"): ctl.activate()
            self.assertFalse(p.exists())
            restart.assert_not_called()
    def test_refuse_external_config(self):
        with self.sandbox() as (p,restart):
            p.write_text("external")
            with self.assertRaisesRegex(RuntimeError,"externa"): ctl.activate()
            with self.assertRaisesRegex(RuntimeError,"externa"): ctl.deactivate()
            self.assertEqual(p.read_text(),"external")
            restart.assert_not_called()

class ParserCompatibility(unittest.TestCase):
    sample="> pr_energy,domain=package,host=test,influxdb_db=os-metrics energy_j=30,power_w=3,seconds=10 1234567890"
    def test_validate_complete(self):
        ctl.validate_probe(self.sample)
        for bad in (self.sample.replace("domain=package","domain=core"),
                    self.sample.replace("influxdb_db=os-metrics","influxdb_db=wrong"),
                    self.sample.replace("seconds=10","other=10"),
                    self.sample.replace("pr_energy","exec")):
            with self.assertRaises(RuntimeError): ctl.validate_probe(bad)
    def test_json_first(self):
        def run(*args,**kwargs):
            conf=Path(args[2]).read_text()
            self.assertIn('data_format = "json"',conf)
            self.assertIn("collector.py --format json --probe",conf)
            return self.sample
        with mock.patch.object(ctl,"run",side_effect=run) as r:
            self.assertEqual(ctl.preflight(),"json")
            self.assertEqual(r.call_count,1)
    def test_json_v2_fallback(self):
        def run(*args,**kwargs):
            conf=Path(args[2]).read_text()
            if 'data_format = "json"' in conf:
                raise RuntimeError("undefined but requested parser: json")
            self.assertIn('data_format = "json_v2"',conf)
            self.assertIn("collector.py --format json --probe",conf)
            return self.sample
        with mock.patch.object(ctl,"run",side_effect=run) as r:
            self.assertEqual(ctl.preflight(),"json_v2")
            self.assertEqual(r.call_count,2)
    def test_no_parser(self):
        with mock.patch.object(ctl,"run",side_effect=RuntimeError("undefined but requested parser")):
            with self.assertRaisesRegex(RuntimeError,"Nenhum parser"): ctl.preflight()
    def test_all_toml_templates(self):
        import tomllib
        for fmt,data in ctl.templates().items():
            plugin=tomllib.loads(data.decode())["inputs"]["exec"][0]
            self.assertEqual(plugin["data_format"],fmt)
            self.assertEqual(plugin["tags"]["influxdb_db"],"os-metrics")
            if fmt!="influx": self.assertEqual(plugin["name_override"],"pr_energy")

if __name__=="__main__": unittest.main(verbosity=2)
