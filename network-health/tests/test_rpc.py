import unittest
import sys
from pathlib import Path
from unittest.mock import patch,Mock
import importlib.util
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import alerts
SRC=Path(__file__).resolve().parents[2]/"temperature/src/patches/network_rpc.py.txt"
class Rpc(unittest.TestCase):
    def setUp(self):
        self.allowed=True
        self.module=SimpleNamespace(LIMITS=alerts.LIMITS,valid=alerts.valid,Conflict=alerts.Conflict,get_settings=Mock(return_value=alerts.DEFAULTS.copy()),set_settings=Mock(side_effect=lambda new,old:new))
        env={"_pr_can_edit":lambda:self.allowed};exec(SRC.read_text(),env);self.rpc=env["_pr_network_settings"]
        self.old=list(alerts.DEFAULTS.values());self.new=self.old.copy();self.new[2]=20
        self.args={"settings":self.new,"previous":self.old}
    def call(self,method,args):
        with patch.object(Path,"is_file",return_value=True),patch.object(importlib.util,"spec_from_file_location",return_value=SimpleNamespace(loader=Mock())),patch.object(importlib.util,"module_from_spec",return_value=self.module):
            return self.rpc(method,args)
    def test_authorized_and_denied(self):
        self.assertTrue(self.call("pr-network-get",{})["can_edit"])
        self.assertTrue(self.call("pr-network-set",self.args)["ok"])
        self.allowed=False
        self.assertFalse(self.call("pr-network-get",{})["can_edit"])
        self.assertEqual(self.call("pr-network-set",self.args),{"error":"forbidden"})
        self.module.set_settings.assert_called_once()
    def test_invalid_payload_and_conflict(self):
        for args in ({},dict(self.args,username="root"),{"settings":[True]*7,"previous":self.old},{"settings":self.new,"previous":self.old[:1]}):
            self.assertEqual(self.call("pr-network-set",args)["reason"],"invalid")
        self.module.set_settings.assert_not_called()
        self.module.set_settings.side_effect=alerts.Conflict("stale")
        self.assertEqual(self.call("pr-network-set",self.args)["reason"],"conflict")
    def test_inactive(self):
        with patch.object(Path,"is_file",return_value=False):
            self.assertEqual(self.rpc("pr-network-get",{})["reason"],"inactive")
if __name__=="__main__":unittest.main(verbosity=2)
