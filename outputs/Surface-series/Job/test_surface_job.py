"""Offline checks. Run from this folder with: python -B -m unittest test_surface_job."""
import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import run_surface as job


class SurfaceJobChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def test_native_configuration(self):
        source=job.HERE/"Original-five-points.xml"
        for mode in ("nsparc","ax"):
            job.main(["--objective","10","--mode",mode,"--points",str(source),
                      "--half-range","8","--step","2","--output",str(self.root)])
        for stage in self.root.iterdir():
            macro=next(stage.glob("*.mac")).read_text()
            self.assertIn("ND_DefineExperiment(0,1,1,0,1,",macro)
            self.assertIn('"",-1,0,0,0);',macro)
            self.assertIn('ND_SetZSeriesExp(2,8.00000000,0,8.00000000,2.00000000,9,0,1,"","","");',macro)
            self.assertIn("before-z-setup.txt",macro)
            self.assertIn("after-acquire.txt",macro)
            self.assertLess(macro.index("before-acquire.txt"),macro.index("ND_RunExperiment(0)"))
            self.assertEqual(macro.count("ND_RunExperiment(0)"),1)

    def test_absent_workspace_does_not_dispatch(self):
        with patch.object(job,"require_open_nis",side_effect=RuntimeError("Workspace absent")),\
             patch.object(job.subprocess,"run") as dispatch:
            with self.assertRaisesRegex(RuntimeError,"Workspace absent"):
                job.main(["--objective","10","--mode","light","--output",str(self.root),"--action","run"])
            dispatch.assert_not_called()

    def test_acquired_10x_nine_plane_pilot(self):
        runs=job.HERE.parent/"Runs"
        file=next((p for p in runs.glob("*10x_nsparc_pilot/10x_nsparc_pilot.nd2")
                   if (p.parent/"nis-status.txt").is_file()),None)
        if file is None:
            self.skipTest("The workstation's completed 10x reference pilot is not alongside this copy.")
        stage=self.root/"verified-pilot"; stage.mkdir()
        for name in ("stage.json","working-points.xml"):
            shutil.copyfile(file.parent/name,stage/name)
        try:
            (stage/file.name).hardlink_to(file)
        except OSError:
            shutil.copyfile(file,stage/file.name)
        job.verify_stage(stage)
        with (stage/"frame-positions.csv").open() as handle:
            rows=list(csv.DictReader(handle))
        self.assertEqual(len(rows),9)
        self.assertTrue(all(r["point"]=="3" for r in rows))
        self.assertAlmostEqual(abs(float(rows[-1]["z_um"])-float(rows[0]["z_um"])),16,delta=.3)
        manifest=json.loads((stage/"stage.json").read_text())
        manifest["mode"]="ax"
        (stage/"stage.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(RuntimeError,"Missing hardware mode"):
            job.verify_stage(stage)


if __name__=="__main__":
    unittest.main()
