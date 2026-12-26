"""Synthetic integration and denial tests. No CLI, editor or native project access."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import audit
import circuits
import task
from geometry import convert
from scope import selected
from inputs import Invalid, snapshot, load, hash_file, write
BASE=Path(__file__).resolve().parents[2]
sys.path.append(str(BASE/'lceda-layout/scripts'))
import readback


def native(pins=None):
    return {"components":{"u":{"props":{"Designator":"U1","Unique ID":"u"},
        "pinInfoMap":pins if pins is not None else {"1":{"net":"A"},"2":{"net":""}}}}}


class Net(unittest.TestCase):
    def compare(self,first,other=None,expected=None):
        with tempfile.TemporaryDirectory() as tmp:
            a=argparse.Namespace(netlist=Path(tmp)/"a.json",compare=None,expected=None,bom=None)
            write(a.netlist,first)
            if other is not None:
                a.compare=Path(tmp)/"b.json"
                write(a.compare,other)
            if expected is not None:
                a.expected=Path(tmp)/"expected.json"
                write(a.expected,expected)
            out=audit.net_mode(a)
            self.assertTrue(audit.describe(out))
            return out

    def test_strict_pins(self):
        for d in ({},{"1":{}},{"1":{"number":"2","net":"A"}},{"1":{"net":"A","no_connect":True}},
                  {"1":{"net":[]}},{"1":{"net":"","no_connect":"true"}},{"1":{"net":3}}):
            with self.subTest(d=d), self.assertRaises(Invalid):
                self.compare(native(d))

    def test_loss_of_mark(self):
        marked=native()
        marked["components"]["u"]["pinInfoMap"]["2"]["no_connect"]=True
        self.assertEqual(self.compare(marked,marked)["exit"],0)
        bad=self.compare(marked,native())
        self.assertEqual(bad["exit"],1)
        self.assertEqual(bad["net"]["diff"]["ncDifferences"][0]["uid"],"u")

    def test_ambiguous_and_null(self):
        for p in ({"net":None},{"net":"","netAmbiguous":True}):
            self.assertEqual(self.compare(native({"1":p}))["exit"],2)
        self.assertEqual(self.compare(native())["net"]["pinEvidence"]["unmarked"],[["u","U1","2"]])
        self.assertFalse(self.compare(native())["net"]["independentPinsVerified"])

    def test_duplicate(self):
        d=native()
        d["components"]["b"]={"props":{"Designator":"U1"},"pinInfoMap":{"1":{"net":"B"}}}
        r=self.compare(d,d)
        self.assertEqual(r["net"]["diff"]["common"],2)
        self.assertEqual(r["net"]["duplicateRefs"],["U1"])
        self.assertEqual(r["exit"],1)

    def test_intent(self):
        ex={"schema":"eda-netlist/v1","components":[{"ref":"U1","pins":[{"number":"1","net":"A"},{"number":"2","net":""}]}]}
        self.assertTrue(self.compare(native(),expected=ex)["net"]["independentPinsVerified"])
        ex["components"][0]["pins"][1]["no_connect"]=True
        self.assertEqual(self.compare(native(),expected=ex)["exit"],1)
        ex["components"][0]["pins"].append({"number":3,"net":"P"})
        self.assertTrue(self.compare(native(),expected=ex)["net"]["intent"]["missing"])

    def test_physical(self):
        pads=[{"id":n,"ref":"U1","pin":p,"net":v} for n,p,v in [("a","1","A"),("b","1","A"),("c","2",None)]]
        d=dict(native(),physicalPads=pads)
        self.assertTrue(circuits.independent(d,d,True)["passed"])
        self.assertFalse(circuits.independent(d,dict(d,physicalPads=pads[1:]),True)["passed"])


class Policy(unittest.TestCase):
    def setUp(self):
        self.t=load(BASE/"lceda-workflow/assets/layout-task.json")
        self.e={"action":"move","refs":["R1"],"target":self.t["target"],"writer":"official_mcp"}

    def test_writes(self):
        self.assertTrue(task.check(self.t,self.e)["allowed"])
        for v in [dict(action=a) for a in ["tidy","route","via","silk","connect","pour"]]+[
            {"refs":["J1"]},{"refs":["Z999"]},{"action":"pour","net":"VBUS","layer":1},
            {"action":"pour","net":"GND","layer":999},{"action":"import_sch","schematic":"other"},{"writer":"agent"},{"force":True},{"uncertain":True},
            {"target":dict(self.e["target"],pcb="other")}]:
            with self.subTest(case=v),self.assertRaises(Invalid):
                task.check(self.t,dict(self.e,**v))
        self.assertTrue(task.check(self.t,dict(self.e,action="pour",net="GND",layer=1))["allowed"])

    def test_gateway(self):
        plan=dict(self.t,writer="gateway")
        event=dict(self.e,writer="gateway")
        self.assertTrue(task.check(plan,event)["allowed"])
        for t,e in ((plan,self.e),(self.t,event),(plan,dict(event,refs=["J1"])),
                    (plan,dict(event,action="route")),(plan,dict(event,uncertain=True)),
                    (dict(plan,allow={"create":True}),dict(event,action="create_pcb"))):
            with self.subTest(event=e),self.assertRaises(Invalid):
                task.check(t,e)

    def test_append(self):
        target=dict(self.e["target"])
        del target["pcb"]
        new=dict(self.t,target=target,allow={"add_pcb":True})
        op=dict(action="add_pcb",target=target,writer="official_mcp",boardEmpty=True,schematic="example-schematic")
        self.assertTrue(task.check(new,op)["allowed"])
        with self.assertRaises(Invalid):task.check(new,dict(op,boardEmpty=False))

    def test_no_implicit_power(self):
        for t in [dict(self.t,stage="review"),dict(self.t,destination="original"),
                  dict(self.t,allow={"move":1}),dict(self.t,allow={"route":True}),
                  dict(self.t,target=dict(self.e["target"],path=self.t["source"])),
                  dict(self.t,writer="eprj3"),dict(self.t,allow={"tidy":True})]:
            with self.subTest(t=t),self.assertRaises(Invalid):
                task.validate(t)

    def test_readonly(self):
        for stage in ("review","release"):
            request=dict(self.t,writer="none",stage=stage,destination="none",allow={})
            self.assertEqual(task.validate(request),stage)
            with self.assertRaises(Invalid):task.check(request,self.e)

    def test_drc(self):
        self.assertEqual(task.sch_level([]),"clean")
        self.assertEqual(task.sch_level([{"type":"INFO"},{"level":"Warn"}]),"review")
        for v in ("error","unknown",None):
            self.assertEqual(task.sch_level([{"type":v}]),"block")

    def test_save(self):
        ok=dict(writer="official_mcp",target=self.t["target"],saved=True,reopened=True,netlist=True,geometry=True,
                drc="unrouted_only",fills=True,planeConnectivity=True)
        self.assertTrue(task.verify(self.t,ok)["deferredRouting"])
        for v in ({"saved":1},{"reopened":False},{"planeConnectivity":False},{"geometry":None},
                  {"target":dict(self.e["target"],board="other")}):
            with self.assertRaises(Invalid):task.verify(self.t,dict(ok,**v))

    def test_units(self):
        for side in (1,2):
            cfg=dict(origin=[200,300],unit="mil",y_axis="down",angle_sign="cw")
            p=[1.5,8.8,90,side]
            n=convert(p,**cfg,to_native=True)
            for u,v in zip(p,convert(n,**cfg)):self.assertAlmostEqual(u,v)

    def test_id(self):
        a={"status":"candidate","place":{"U1":[16,6,0,1]},"target":self.t["target"]}
        b=copy.deepcopy(a)
        self.assertTrue(readback.compare(a,b,0,0)["identityVerified"])
        for k in ("project","board","pcb","path"):
            with self.assertRaises(ValueError):readback.compare(a,dict(b,target=dict(b["target"],**{k:"wrong"})),0,0,True)
        del b["target"]
        with self.assertRaises(ValueError):readback.compare(a,b,0,0)
        self.assertFalse(readback.compare(b,b,0,0,True)["identityVerified"])

    def test_scoped_before_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/"project"
            (home/"pcb").mkdir(parents=True)
            (home/"sch"/"Main").mkdir(parents=True)
            def doc(rel,kind,uid):
                (home/rel).write_text('{"type":"DOCHEAD"}||'+json.dumps(dict(docType=kind,uuid=uid))+'|\n',encoding="utf8")
            doc("sch/Main/Main.ecfg","SCH","s")
            doc("sch/Main/A.esch2","SCH_PAGE","a")
            doc("pcb/Selected.epcb2","PCB","p")
            idx=home/"Project.eprj3"
            profile=dict(boards={"b":{"uuid":"b"},"x":{"uuid":"x"}},
                 schematics={"s":{"uuid":"s","board":"b","name":"Main"}},
                 sheets={"a":{"uuid":"a","schematic_uuid":"s","title":"A"}},
                 pcbs={"p":{"uuid":"p","board":"b","title":"Selected"},"x":{"uuid":"x","board":"x","title":"Forbidden"}})
            write(idx,{"profile":profile,"thumb":"forbidden-image"})
            denied=home/"pcb/Forbidden.epcb2"
            denied.write_bytes(b"DO NOT READ")
            opened=[]
            orig=Path.open
            def guard(path,*args,**kwargs):
                if path==denied:raise AssertionError("read of unauthorized PCB")
                opened.append(path)
                return orig(path,*args,**kwargs)
            with patch.object(Path,"open",guard),patch.object(Path,"iterdir",side_effect=AssertionError("broad inventory")):
                data=selected(idx,"p")
                o=Path(tmp)/"run"
                o.mkdir()
                report=snapshot(idx,o,data[0],False,data)
            self.assertNotIn(denied,opened)
            self.assertEqual(report["ids"]["pcbs"],["p"])
            self.assertNotIn("Forbidden",(o/"source"/idx.name).read_text(encoding="utf8"))
            self.assertNotIn("forbidden-image",(o/"source"/idx.name).read_text(encoding="utf8"))
            doc("pcb/Selected.epcb2","PCB","other")
            with self.assertRaises(Invalid):selected(idx,"p")
            with self.assertRaises(Invalid):selected(idx,"unknown")
            with self.assertRaises(Invalid):selected(home/"legacy.eprj2","p")


if __name__=="__main__":
    unittest.main(verbosity=2)
