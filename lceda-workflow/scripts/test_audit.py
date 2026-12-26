"""Local tests for the generic auditor, optionally replaying a previous native capture corpus."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import sys
import unittest

import circuits
from copper import measured, copper
from diagnose import analyze, summarize
from inputs import Invalid, loads, inventory, prepare_output, project_path, snapshot
from records import sample, placement

CORPUS = None


def device(uid, name, *nets, **extra):
    return {"props":{"Unique ID":uid,"Designator":name,**extra},
            "pinInfoMap":{str(i):{"number":str(i),"net":n} for i,n in enumerate(nets,1)}}


def report(n=0):
    return {"drc":{"state":"failed" if n else "passed","totalCount":n,"failedItems":0,
                   "violations":[{"errorType":"Safe Spacing","obj1":str(i)} for i in range(n)]},
            "rat":{"items":[],"total":0,"hasMore":False}}


class UnitTests(unittest.TestCase):
    def test_net_split_and_merge(self):
        a = {"u":device("u","U1","VCC","VCC","GND","GND")}
        b = {"u":device("u","U1","VCC","GND","GND","GND")}
        d = circuits.compare(a,b)
        self.assertIn("VCC",d["split"])
        self.assertIn("GND",d["merged"])

    def test_missing_pin_is_not_unconnected_pin(self):
        a = {"u":device("u","U1","VCC","")}
        b = {"u":device("u","U1","VCC")}
        d = circuits.compare(a,b)
        self.assertEqual(d["pins"][0]["sch"],"")
        self.assertIsNone(d["pins"][0]["pcb"])

    def test_name_change(self):
        a = {"i":device("i","U1","$N1","$N1")}
        b = {"i":device("i","U1","A","A")}
        d = circuits.compare(a,b)
        self.assertEqual(d["sameMembersRenamed"],{"$N1":"A"})
        self.assertFalse(d["split"] or d["merged"])
        self.assertEqual(len(d["pins"]),2)

    def test_reused_ref(self):
        a = {"p":device("p","Q4","VCC"),"v":device("v","Q3","","","")}
        b = {"p":device("p","Q3","VCC")}
        d = circuits.compare(a,b)
        self.assertEqual(d["properties"][0]["delta"]["Designator"],["Q4","Q3"])
        self.assertEqual(len(d["schOnly"][0]["pins"]),3)

    def test_duplicate_ref_physical_identity(self):
        dev = {u:device(u,"U12",u) for u in ["a","b"]}
        parts = [dict(Designator="U12",UniqueId=u,PrimitiveId=u,pads=[dict(PadNumber="1",Net=u)])
                 for u in ["b","a"]]
        q = circuits.physical({"components":parts},dev)
        self.assertFalse(q["wrong"] or q["unknown"])
        del parts[1]["UniqueId"]
        q = circuits.physical({"components":parts},dev)
        self.assertTrue(q["unknown"])
        self.assertFalse(q["wrong"])

    def test_multiterminal(self):
        g = {"components":[dict(Designator="X",PrimitiveId="x",pads=[
            {"PadNumber":"1","Net":"GND"},{"PadNumber":"1","Net":"5V"}])]}
        d = circuits.physical(g,{"x":device("x","X","GND")})
        self.assertTrue(d["multi"] and d["wrong"])

    def test_values_and_bom(self):
        self.assertEqual(circuits.quantity("4K7","R"),4700)
        self.assertEqual(circuits.quantity("100nF","C"),circuits.quantity("0.1µF","C"))
        self.assertNotEqual(circuits.quantity("10mΩ","R"),circuits.quantity("10MΩ","R"))
        self.assertIsNone(circuits.quantity("15V 10A","C",True))
        d = {"k":device("k","L2",Value="2.2uH",**{"LCSC Part Name":"3.3uH ±20% 4A"})}
        self.assertEqual(len(circuits.parts(d)["conflicts"]),1)
        self.assertFalse(circuits.compare_bom(d,{"L2":{"Value":"2200nH"}}))
        self.assertTrue(circuits.compare_bom(d,{"L2":{"Value":"3.3uH"}}))

    def test_bom_duplicate(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"parts.csv"
            p.write_text("Designator,Value\nC1,1nF\nC1,2nF\n")
            with self.assertRaises(Invalid):
                circuits.read_bom(p)

    def test_incomplete_check(self):
        self.assertEqual(sample(report(1))["n"],1)
        for target,key,value in [("drc","state","passed"),("drc","failedItems",1),
                                 ("drc","totalCount",0),("rat","hasMore",True),("rat","total",3)]:
            d=report(1)
            d[target][key]=value
            with self.assertRaises(Invalid):
                sample(d)

    def test_stage(self):
        row = dict(unknown=[],blockers=[],review=[],binding={"uuid":"a"},parts=1,
                   native={"final":dict(n=1,rat=1,rules={"No Connection":1})})
        copy = deepcopy(row)
        summarize(row,"layout")
        summarize(copy,"review")
        self.assertFalse(row["blockers"])
        self.assertTrue(row["review"] and copy["blockers"])

    def test_input_guards(self):
        with self.assertRaises(Invalid):
            loads('{"x":1,"x":2}')
        with TemporaryDirectory() as d:
            home = Path(d)/"project"
            home.mkdir()
            f = home/"a.eprj2"
            f.write_bytes(b"one")
            inventory_a = inventory(f)
            with self.assertRaises(Invalid):
                prepare_output(home/"bad",f)
            out = prepare_output(Path(d)/"review",f)
            with self.assertRaises(Invalid):
                prepare_output(out,f)
            f.write_bytes(b"two")
            with self.assertRaises(Invalid):
                snapshot(f,out,inventory_a,False)

    def test_geometry_only_local_project_alias(self):
        g={k:[] for k in ("Line","Arc","Via","Fill","Pad","Region","Pour")}
        g["components"]=[dict(Designator="C",Footprint=dict(uuid="fp",libraryUuid="a"),
                              X=0,Y=1,Rotation=0,Layer=1,pads=[])]
        h=deepcopy(g)
        h["components"][0]["Footprint"]["libraryUuid"]="b"
        self.assertEqual(placement(g,"a"),placement(h,"b"))
        self.assertNotEqual(placement(g,"a"),placement(h,"other"))
        h["components"][0]["Rotation"]=90
        self.assertNotEqual(placement(g,"a"),placement(h,"b"))

    def test_same_net_protection_and_missing_intent(self):
        geo = {k:[] for k in ("Pad","Line","Arc","Via","Pour","Fill")}
        geo["components"]=[dict(Designator="F1",PrimitiveId="f",pads=[
            {"PadNumber":"1","Net":"VCC"},{"PadNumber":"2","Net":"VCC"}])]
        result = copper(geo,report()["drc"],{"protect":{"F2":["1","2"]}})
        self.assertEqual(result["sameNet"],["F1"])
        self.assertEqual(result["cannotMatch"],["F2"])



    def test_rejected_export(self):
        import audit
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"sch.json"
            file.write_text(json.dumps({"kind":"sch","id":"a","errors":{"net":"failed"},
                            "nets":{"components":{"x":device("x","R1","VCC")}}}))
            with self.assertRaises(Invalid):
                audit.net_mode(argparse.Namespace(netlist=file,compare=None,bom=None))

    def test_missing_description_and_bom_in_report(self):
        import audit
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"sch.json"
            file.write_text(json.dumps({"components":{"x":device("x","R1","VCC",Value="10K")}}))
            args=argparse.Namespace(netlist=file,compare=None,bom=None)
            out=audit.net_mode(args)
            self.assertEqual(out["exit"],1)
            self.assertEqual(out["net"]["materials"]["unparsed"],["R1"])
            args.bom=Path(tmp)/"parts.csv"
            args.bom.write_text("Designator,Value\nR1,11K\n")
            out=audit.net_mode(args)
            self.assertIn("11K","\n".join(audit.describe(out)))

    def test_plane_must_not_be_deferred(self):
        row=dict(unknown=[],blockers=[],review=[],binding={"uuid":"a"},parts=2,
                 native={"final":dict(n=1,rat=1,rules={"No Connection":1}), "planeRatlines":{"GND":1}})
        summarize(row,"layout")
        self.assertTrue(row["blockers"])


class FrozenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CORPUS:
            raise unittest.SkipTest("use --corpus to include offline board fixtures")
        cls.r = analyze(CORPUS)
        cls.rows = {(p["key"],i):b for p in cls.r["projects"] for i,b in enumerate(p["boards"])}

    def test_coverage_and_drc(self):
        self.assertEqual(len(self.r["excluded"]),13)
        self.assertEqual(self.r["boardCount"],42)
        self.assertEqual(len(self.rows),42)
        self.assertEqual(sum(b["native"].get("status")=="rebuilt" for b in self.rows.values()),29)
        self.assertEqual(sum(not b["native"]["baseline"]["rat"] and b["native"]["baseline"]["n"]>0
                             for b in self.rows.values()),18)
        self.assertEqual(sum(b["native"]["final"]["n"]>0 for b in self.rows.values()),21)

    def test_copper(self):
        b=self.rows["P10",2]
        self.assertEqual(len(b["copper"]["unresolvedZero"]),7)
        self.assertEqual(set(b["copper"]["bypass"]),{"F1","F2","F3"})
        self.assertEqual({q["target"] for q in b["copper"]["contacts"] if q["objects"][0]=="e19"
                          and q["source"]=="DRC+geometry"},{"F2.1","F3.1"})

    def test_motor_connector(self):
        b=self.rows["P09",1]
        pads=b["geometry"]["outside"]
        self.assertEqual({p["ref"] for p in pads},{"H44"})
        self.assertEqual(len(pads),8)
        self.assertAlmostEqual(min(p["distanceMm"] for p in pads),17.731,places=3)
        self.assertEqual(len(b["copper"]["orphanCandidates"]),8)

    def test_module(self):
        b=self.rows["P10",1]
        self.assertEqual(b["diff"]["properties"][0]["delta"]["Value"],["100K","10K"])
        self.assertEqual(b["materials"]["sch"]["conflicts"][0]["ref"],"R5")
        self.assertEqual(self.rows["P01",3]["materials"]["sch"]["conflicts"][0]["ref"],"L2")
        self.assertEqual(self.rows["P02",1]["diff"]["schOnly"][0]["uid"],"gge70")

    def test_uid_and_rotation(self):
        b=self.rows["P12",1]
        q=next(q for q in b["geometry"]["bboxCandidates"] if set(q["refs"])=={"C3","C10"})
        self.assertEqual(q["minModeledPadMm"],.8071)
        self.assertNotEqual(b["sourceStem"],b["probeStem"])
        self.assertTrue(self.rows["P12",2]["unknown"])

    def test_rebuild_evidence(self):
        n=self.rows["P07",9]["native"]
        self.assertEqual((n["baseline"]["rat"],n["final"]["rat"]),(0,9))
        self.assertEqual(len(self.rows["P01",0]["native"]["unmatched"]),3)
        self.assertEqual(self.rows["P08",0]["native"]["final"]["n"],0)

    def test_unknown_and_duplicates(self):
        p=self.rows["P03",1]["physical"]
        self.assertTrue(p["unknown"] and p["duplicates"])
        self.assertFalse(p["wrong"])
        self.assertTrue(self.rows["P07",6]["unknown"])
        self.assertTrue(self.rows["P05",0]["unknown"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--corpus",type=Path)
    CORPUS=p.parse_args().corpus
    unittest.main(argv=[sys.argv[0]],verbosity=2)
