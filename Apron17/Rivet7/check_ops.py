"""Offline unit tests for submission guards, seals, visibility and PNG completion."""

import sys, unittest, tempfile, shutil
from unittest.mock import patch
from pathlib import Path
from PIL import Image
import dispatch, configure
from kit import sha, load, valid, atomic
from inspect_track import read
import numpy as np
from sweep import transport


class Checks(unittest.TestCase):
    def setUp(self):
        # Never clear or set a live thermal hold from test telemetry.
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        gate=patch.object(dispatch,"COOL",Path(tmp.name)/"test.cool")
        gate.start();self.addCleanup(gate.stop)

    def test_strict_cooling_after_excess(self):
        from policy import admit,POLICY
        self.assertEqual(POLICY["max_temp"],82)
        probe=lambda t:admit(f"38,{t},6120,16303,9990",8192,dispatch.COOL)[0]
        self.assertTrue(probe(82))
        self.assertFalse(probe(82.01))
        self.assertFalse(probe(82))
        self.assertFalse(probe("N/A"))
        self.assertFalse(probe(82))
        self.assertTrue(probe(81.99))
        self.assertTrue(probe(82))

    def test_uniform_profile(self):
        from policy import POLICY,approved,needed
        p=dict(width=1920,samples=24,fps=30,policy=POLICY)
        p['required_mib']=needed(p)
        self.assertEqual(approved(p),p['required_mib'])
        for wrong in [dict(width=2560),dict(width=960),dict(samples=12),
                      dict(samples=56),dict(fps=15),dict(device="CUDA"),
                      dict(denoiser="OPENIMAGEDENOISE"),dict(height=720),
                      dict(policy=dict(POLICY,max_temp=78))]:
            with self.assertRaises(ValueError):
                approved({**p,**wrong})
    def test_bad_path(self):
        for v in [
            "../old",
            "old/",
            "a\x00",
            "_",
            "xx;write",
            "ABC",
            "a" * 30,
            "a:b",
            "a-b",
        ]:
            with self.assertRaises(SystemExit):
                dispatch.ident(v)

    def test_occupancy(self):
        for v in [
            "9,43,12345,16303,3550",
            "N/A,40,1200,16303,15000",
            "0,83,1200,16303,15000",
            "NaN,73,2200,16303,13900",
            "0,45,190,1024,800",
            "0,45,190,16303",
        ]:
            with patch.object(dispatch, "ssh", return_value=v):
                with self.assertRaises((ValueError, SystemExit)):
                    dispatch.idle(1)
        with patch.object(dispatch, "ssh", return_value="39,50,7100,16303,9000"):
            dispatch.idle(1)

    def test_new_limits(self):
        from policy import POLICY, needed, assess, approved

        self.assertEqual(POLICY["readings"], 3)
        self.assertEqual(POLICY["period_s"], 2)
        for k in ("max_hours", "max_width", "max_spp", "max_util", "max_used_mib"):
            self.assertNotIn(k, POLICY)
        plan = dict(width=3840, samples=256)
        self.assertEqual(needed(plan), 10240)
        self.assertTrue(assess("81,78,7000,16303,8920", 8192)[0])
        self.assertFalse(assess("20,78,6000,16303,9903", 10240)[0])
        self.assertGreater(needed(dict(width=7680, samples=1024)), 0)
        for overrides in [dict(width=-1), dict(samples=0)]:
            with self.assertRaises(ValueError):
                needed({**plan, **overrides})
        with self.assertRaises(ValueError):
            approved(plan)
        with patch.object(
            dispatch, "ssh", return_value="32,78,6153,16303,9750"
        ) as smi, patch.object(dispatch.time, "sleep") as sleep:
            dispatch.idle(3, 8192)
            self.assertEqual(smi.call_count, 3)
            self.assertEqual(sleep.call_count, 2)
            sleep.assert_called_with(2)

    def test_hidden(self):
        ps = Path("register.ps1").read_text()
        self.assertIn("New-TimeSpan -Seconds 0", ps)
        self.assertIn("pythonw.exe", ps)
        self.assertIn("-Hidden", ps)
        self.assertIn("IgnoreNew", ps)
        job = Path("job.py").read_text()
        self.assertIn("CREATE_NO_WINDOW", job)
        self.assertIn('"-b"', job)
        self.assertIn("SetErrorMode", job)

    def test_decline_repeat(self):
        for action in [True, False]:
            for is_ready, state in [
                ("Ready", "complete"),
                ("Running", "rendering"),
                ("Missing", "failed"),
                ("Mismatch", "rendering"),
            ]:
                with patch.object(
                    dispatch, "remote_state", return_value=is_ready
                ), patch.object(
                    dispatch, "info", return_value={"stage": state}
                ), patch.object(
                    dispatch, "ssh"
                ) as cmd:
                    with self.assertRaises(SystemExit):
                        dispatch.start("focus", action)
                    cmd.assert_not_called()

    def test_seal(self):
        for folder in Path("out/deploy").glob("*"):
            manifest = load(folder / "manifest.json")
            for name, v in manifest["files"].items():
                self.assertEqual(sha(folder / name), v)

    def test_frame(self):
        with tempfile.TemporaryDirectory(dir="out") as scratch:
            p = Path(scratch) / "probe.png"
            Image.new("RGB", (16, 16)).save(p)
            self.assertTrue(valid(p, 16, 16, True))
            self.assertFalse(valid(p, 16, 18, True))
            buf = bytearray(p.read_bytes())
            buf[38] ^= 1
            p.write_bytes(buf)
            self.assertFalse(valid(p, 16, 16, True))
            p.write_bytes(buf[:-11])
            self.assertFalse(valid(p, 16, 16, True))

    def test_cutlist(self):
        shots = configure.sequence("E90 T135 R223")
        self.assertEqual(
            list(range(90, 330)), [j for s in shots for j in range(*s[2]["range"])]
        )
        with self.assertRaises(ValueError):
            configure.sequence("T90 R91", 2)
        with self.assertRaises(ValueError):
            configure.sequence("A90 K126 Z120")
        self.assertEqual(configure.sequence('V90 KA122 KB220')[1],['hero','KA',dict(range=[122,220,1])])
        for bad in ['a90','A90 KA--120','A90 KK1', 'A90 K:124']:
            with self.assertRaises(ValueError):
                configure.sequence(bad)

    def test_exact_dependencies(self):
        baseline=dict(effects=False,tracks={'hero':{}})
        self.assertEqual(dispatch.scripts(baseline),dispatch.SCRIPTS)
        rich=dict(effects=True,tracks={'hero':{}},skin=True,dust=.38)
        self.assertEqual(set(dispatch.scripts(rich))-set(dispatch.SCRIPTS),{'skin.py','motes.py'})
        for bad in [dict(rich,effects=False),dict(rich,tracks={'intact':{}})]:
            with self.assertRaises(SystemExit):
                dispatch.scripts(bad)
        for tag in ('high_e','intact_e'):
            p=dispatch.stage(tag)/'manifest.json'
            if p.exists():
                m=load(p)
                self.assertEqual(set(dispatch.scripts(m)),{k for k in m['files'] if k.endswith(('.ps1','.py'))})

    def test_thermal_and_volume_policies(self):
        src=Path("render.py").read_text()
        import ast
        limits={}
        for x in ast.walk(ast.parse(src)):
            if isinstance(x,ast.Assign) and isinstance(x.targets[0],ast.Attribute):
                key=x.targets[0].attr
                if key in ['volume_bounces','volume_step_rate','volume_max_steps']:
                    limits[key]=ast.literal_eval(x.value)
        self.assertEqual(limits['volume_bounces'],0)
        self.assertGreaterEqual(limits['volume_step_rate'],2.5)
        self.assertLessEqual(limits['volume_max_steps'],64)
        self.assertIn('if temp <= POLICY["max_temp"]:',src)
        self.assertIn('creationflags=sp.CREATE_NO_WINDOW',src.replace(' ',''))
        self.assertEqual(dispatch.POLICY['max_temp'],82)

    def test_skin_timestep(self):
        import skin
        with self.assertRaises(ValueError):
            skin.tape('unused',steps=.1)
        self.assertEqual(skin.chart(np.asarray([[0.,0.,5.875]])).tolist(),[[0.,0.]])

    def test_insert_clock(self):
        base = dict(tracks={"c05":{}}, chronograph=True, skin=True, effects=True, fps=30)
        self.assertIn("macro.py", dispatch.scripts(base))
        for mismatch in [dict(chronograph=False), dict(vibration=True), dict(fps=15),
                         dict(skin=False), dict(tracks={"hero":{}}), dict(dust=.2)]:
            with self.assertRaises(SystemExit):
                dispatch.scripts({**base, **mismatch})

    def test_bracket_clock(self):
        plan=dict(tracks={'precision':{}},fine_shutter=True,skin=True,
                  effects=True,fps=30,dust=.18)
        self.assertEqual(set(dispatch.scripts(plan))-set(dispatch.SCRIPTS),
                         {'skin.py','motes.py','macro.py'})
        for patch0 in [dict(skin=False),dict(tracks={'hero':{}}),
                     dict(chronograph=True),dict(fps=15),dict(effects=False)]:
            with self.assertRaises(SystemExit):
                dispatch.scripts({**plan,**patch0})

    def test_glazing_clock(self):
        base=dict(tracks={'precision':{}},fine_shutter=True,skin=True,
                  effects=True,fps=30,glass='glass_precision',samples=48,width=2560,
                  reserve_mib=8704)
        self.assertIn('facade.py',dispatch.scripts(base))
        for change in (dict(reserve_mib=7168),dict(fps=15),dict(skin=False),dict(effects=False),
                       dict(glass=False,glass_style={'color':2.}),dict(fine_shutter=False)):
            with self.assertRaises(SystemExit):
                dispatch.scripts({**base,**change})
        for kind,name in [('precision','precision'),('c05','hero'),('hero','hero')]:
            key='glass_'+name
            doc=load('evidence/'+key+'.json')
            path='out/trials/'+kind+'.bin'
            job={'glass':key,'tracks':{kind:{'sha256':sha(path)}}}
            glass=dispatch.glass_file(job,kind)
            self.assertEqual(sha(glass),doc['files'][kind]['sha'])
            with self.assertRaises(SystemExit):
                dispatch.glass_file(job,'precision' if kind=='hero' else 'hero' if kind=='precision' else 'precision')
            job['tracks'][kind]['sha256']='changed'
            with self.assertRaises(SystemExit):
                dispatch.glass_file(job,kind)

    def test_aft_only_changes_the_tail(self):
        import aft
        report=load('evidence/aft_profile.json')
        record=aft.get()
        self.assertEqual(report['source'],record['files']['precision']['sha'])
        self.assertEqual(report['steel'],sha('out/trials/precision.bin'))
        self.assertEqual(report['new']['hits'],0)
        self.assertEqual(report['old']['tested'],report['new']['tested'])
        self.assertEqual(report['changed_ids'],[14644])
        self.assertEqual(report['first_changed_F'],306)
        self.assertEqual(len(aft.shape().shape),2)
        self.assertEqual(aft.shape()[-1,0],52.)
        self.assertEqual(sha('evidence/aft_precision_full.csv'),sha('evidence/glass_precision_full.csv'))

    def test_insert_substeps(self):
        from readout import dataset
        d=dataset()
        self.assertEqual(d['ticks'],[481,536,777,1399])
        self.assertEqual(d['events'],[21,27,58,135])
        self.assertAlmostEqual(d['metrics']['interval_ms'],259.1666666667)
        self.assertEqual(d['metrics']['clip42_host_damage'],0)
        self.assertLess(d['metrics']['D_at_release'],d['probe']['D'][58])
        self.assertGreater(d['probe']['D'][58],0)
        self.assertEqual(d['glass'][58],[10,2050])
        self.assertEqual(d['glass'][135],[27,5994])

    def test_held_or_active_never_launches(self):
        tag='glassproof74'
        if not (dispatch.stage(tag)/'manifest.json').exists():
            import tempfile
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'manifest.json'
                plan=dict(width=1920,samples=24,fps=30,required_mib=7168,policy=dispatch.POLICY,
                          files={k:sha(k) for k in ('policy.py','job.py','register.ps1')})
                from policy import needed
                plan['required_mib']=needed(plan)
                atomic(p,plan)
                with patch.object(dispatch,'stage',return_value=p.parent):
                    self._no_launch_checks(tag,p)
        else:
            self._no_launch_checks(tag,dispatch.stage(tag)/'manifest.json')

    def _no_launch_checks(self,tag,p):
        for state in [{},{'stage':'held'},{'stage':'failed'}]:
            for replies in [['invalid seal'],[sha(p),'1'],[sha(p),'0','unknown'],[sha(p),'0','38']]:
                with patch.object(dispatch,'remote_state',return_value='Ready'), \
                     patch.object(dispatch,'info',return_value=state), \
                     patch.object(dispatch,'ps',side_effect=replies), \
                     patch.object(dispatch,'ssh') as cmd:
                    with self.assertRaises(SystemExit):
                        dispatch.start(tag,bool(state))
                    cmd.assert_not_called()

    def test_glazing_no_cross_clock_decode(self):
        from facade import Facade
        for key in ['hero','c05','precision']:
            path=Path('out/glazing','glass_'+('hero' if key=='c05' else key),key+'.glass')
            with self.assertRaises(ValueError):
                Facade(path,key!='c05')

    def test_insert_projection(self):
        from macro import OPTICS, pose, project
        for key in OPTICS:
            for frame in [90, 148, 225, 329]:
                _, aim, _ = pose(key, frame)
                self.assertLess(max(abs(project(key,frame,aim)[:2]-.5)), 1.e-12)
                self.assertGreater(project(key,frame,aim)[2], 0)
        with self.assertRaises(ValueError):
            pose("MA",330)

    def test_projection(self):
        from plan_shots import project
        from angles import find_camera
        for v in ['E','KA','KB','V','Y','Z','U','T']:
            eye,tgt,lens=find_camera(v,126,4.35)
            pt=project(v,np.array(tgt)[None,:],126,4.35)[0]
            self.assertLess(np.max(abs(pt[:2]-.5)),1.e-10)
            self.assertGreater(pt[2],0)

    def test_directors(self):
        d = np.array([[1.0, 0.0, 0.0]])
        t = np.array([[0.0, 0.0, 1.0]])
        for angle in np.linspace(0.1, 2.9, 17):
            to = np.array([[0.0, np.sin(angle), np.cos(angle)]])
            self.assertLess(float(np.max(abs(transport(d, t, to) - d))), 1.0e-9)

    def test_fingerprint(self):
        for name in ["hero", "intact"]:
            seal = load(f"out/trials/{name}.complete")
            self.assertEqual(sha(f"out/trials/{name}.bin"), seal["sha"][".bin"])

    def test_linux_launch_and_platform(self):
        import autodl
        ordinary=dict(effects=False,tracks={'hero':{}})
        cloud=dict(ordinary,target='linux5090')
        self.assertEqual(set(dispatch.scripts(cloud))-set(dispatch.scripts(ordinary)),{'linux_job.py'})
        self.assertEqual(set(dispatch.scripts(ordinary))-set(dispatch.scripts(cloud)),{'register.ps1','job.py'})
        with self.assertRaises(SystemExit):dispatch.scripts(dict(cloud,target='unverified'))
        with patch.object(autodl,'load',return_value={'tag':'mock','target':'gpu5080'}):
            with self.assertRaises(SystemExit):autodl.local('mock',True)
        if sys.platform=='win32':return
        import linux_job,fcntl
        ok=linux_job.eligible
        self.assertTrue(ok('start','',False,False))
        self.assertTrue(ok('resume','held',True,False))
        self.assertFalse(ok('resume','failed',False,False))
        for stage in ('complete','starting','rendering','failed','encoding','held','foley'):
            self.assertFalse(ok('start',stage,True,False))
            self.assertFalse(ok('resume',stage,True,True))
        self.assertFalse(ok('resume','complete',True,False))
        with tempfile.TemporaryDirectory() as d:
            lock=Path(d)/'busy.lock'
            self.assertFalse(linux_job.busy(lock))
            with lock.open('w') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertTrue(linux_job.busy(lock))
            self.assertFalse(linux_job.busy(lock))
        with patch.object(linux_job,'locate',side_effect=ValueError('not local')) as where:
            with self.assertRaises(ValueError):linux_job.main()
            where.assert_called_once()
        with patch.object(linux_job.sp,'check_output',return_value='NVIDIA GeForce RTX 5080,3,45,1500,16000,14300'):
            with self.assertRaises(ValueError):linux_job.query()

    def test_split_reserve_and_volume(self):
        style=dict(volume='split',interlock=True,packing=True,deposit=True)
        base=dict(width=1920,samples=24,tracks={'precision':{}},fine_shutter=True,
            effects=True,skin=True,fps=30,glass='dice_precision',glass_style=style,reserve_mib=12288)
        self.assertTrue(set(('crystal.py','fallout.py','solid.py')).issubset(dispatch.scripts(base)))
        for change in [dict(reserve_mib=12287),dict(glass_style=dict(style,volume='block')),
                       dict(glass_style=dict(style,interlock=False)),dict(glass_style=dict(style,size=.95)),
                       dict(glass_style=dict(style,deposit=False))]:
            with self.assertRaises(SystemExit):dispatch.scripts({**base,**change})
        from policy import assess
        self.assertFalse(assess('0,31,20200,32607,12287',12288)[0])
        self.assertTrue(assess('100,78,18800,32607,13050',12288)[0])
        for track,group in [('precision','precision'),('c05','hero'),('hero','hero')]:
            plan=dict(tracks={track:dict(sha256=sha('out/trials/'+track+'.bin'))},glass='dice_'+group,glass_style=style)
            src=dispatch.glass_file(plan,track)
            bed=dispatch.bed_file(plan,track,src)
            with self.assertRaises(SystemExit):dispatch.bed_file(dict(plan,glass='glass_'+group),track,src)
            with self.assertRaises(SystemExit):dispatch.glass_file(dict(plan,glass_style={}),track)
            d=load('evidence/solid_'+track+'.json')
            self.assertEqual(d['frames'],240)
            self.assertEqual(d['cache'],sha(src));self.assertEqual(d['bed_sha'],sha(bed))
            self.assertEqual(d['sources']['solid.py'],sha('solid.py'))
            self.assertLess(d['peak_abs_delta_m3'],.000004)
            self.assertAlmostEqual(d['reference_m3'],3.34070784,8)
            self.assertAlmostEqual(d['previous_fraction'],.0316314,6)
            self.assertLessEqual(d['max_loft_incursion_m'],.0001)
            self.assertLessEqual(d['max_child_offset_m'],.15601)
        info=load('evidence/solid_common.json')
        self.assertTrue(info['identical_positions'])
        self.assertEqual(len(info['common_ticks']),57)
        self.assertGreater(info['vertices'],99000000)

    def test_geometric_partition(self):
        from solid import partition,det,topology,clean
        from check_glass import winding
        corners=np.array([[-1,-1],[1,-1],[1,1],[-1,1]],dtype='f')
        n=np.array([4],dtype='i')
        k,c,row,a=partition(n,corners)
        self.assertAlmostEqual(float(a.sum()),4.,9)
        self.assertTrue(np.allclose(c.T@a,0.))
        self.assertTrue(np.allclose(np.sum(det(row,np.roll(row,-1,axis=1)),axis=1),a*2.))
        with self.assertRaises(ValueError):partition(n,corners[::-1])
        _,idx,st=topology(np.array([3,4,5,6,7],dtype='i'))
        winding(idx,st)
        split=np.insert(corners,1,[-.99999,-1],axis=0)
        cnt,ring,fused=clean(n+1,split,np.array([4.]))
        self.assertEqual((cnt[0],fused),(4,1))
        self.assertAlmostEqual(float(partition(cnt,ring)[3].sum()),4.,5)

    def test_paired_prism_rings(self):
        from slab import lower
        lengths=np.array([3,4,5],dtype='i')
        p=np.zeros((24,3),'f')
        p[:,2]=np.repeat([.32,1.1,4.4,.06,1.3,4.5],np.tile(lengths,2))
        self.assertTrue(np.allclose(lower(p,lengths),[.06,1.1,4.4]))
        with self.assertRaises(ValueError):lower(p[:-1],lengths)
        with self.assertRaises(ValueError):lower(p,lengths-1)
        style=dict(volume='split',interlock=True,packing=True,deposit=True,rings=2)
        base=dict(width=1920,samples=24,tracks={'precision':{}},fine_shutter=True,
            effects=True,skin=True,fps=30,glass='dice_precision',glass_style=style,reserve_mib=12288)
        self.assertIn('slab.py',dispatch.scripts(base))
        for ch in [dict(rings=3),dict(volume='block'),dict(packing=False)]:
            with self.assertRaises(SystemExit):dispatch.scripts(dict(base,glass_style={**style,**ch}))
        for track in ('hero','precision'):
            doc=load('evidence/floor_'+track+'.json')
            self.assertEqual(doc['slab'],sha('slab.py'))
            self.assertEqual(doc['cpp'],sha('footprints.cpp'))
            self.assertEqual(doc['geometry'],sha('solid.py'))
            self.assertEqual(len(doc['packed']),8)
            for k,r in doc['packed'].items():
                self.assertEqual(r['pair_overlaps'],0)
                self.assertLess(r['corrected_peak_error_m'],.000002)
                self.assertGreater(r['support_fraction'],.98)
                self.assertLess(r['volume_error_m3'],.000004)
                self.assertEqual(r['chips'],doc['field'][k]['chips'])
            self.assertGreater(doc['field']['329']['pair_overlaps'],400000)
            self.assertGreater(doc['packed']['329']['original_export']['count'],0)

    def test_dust_and_support(self):
        from brush import footprint
        from fallout import bed
        # Exactly the same impulse drives one dust source, independent of
        # whether a 0.5 m patch was sampled by one or eight packets.
        taps=np.array([[99+i,3,i,.1,.2,.01,.75] for i in range(8)]+[[99,1,8,.1,.2,.1,44.]],dtype='d')
        b=footprint(taps)
        self.assertEqual(len(b),1)
        self.assertEqual(b[0,0],106.)
        self.assertAlmostEqual(b[0,6],6.,10)
        self.assertEqual(len(footprint(taps[-1:])),0)
        with self.assertRaises(ValueError):footprint(-taps[:,[0,1,2,3,4,5,6]]*np.array([-1,-1,-1,-1,-1,-1,1]))
        pos=np.array([[.33,-.06],[-.12,.1],[.2,.2]])
        _,layer,keys,err=bed(pos,np.array([.15,.2,.1]),.096)
        self.assertLess(err,1.e-10)
        self.assertAlmostEqual(float(layer.sum())*.096**2,.45,10)
        self.assertGreater(layer.ravel()[keys].min(),0.)
        with self.assertRaises(ValueError):bed(pos,np.array([.15,-.2,.1]))

    def test_diced_c05_clock(self):
        from readout import dataset
        d=dataset('dice_hero')
        self.assertTrue(d['diced'])
        self.assertEqual(d['ticks'],[481,536,777,1399])
        self.assertEqual([d['glass'][j] for j in d['events']],[[0,0],[1,51],[10,4026],[27,49360]])

    def test_follow_rails(self):
        from angles import RAILS,find_camera
        from plan_shots import project
        stats=load('evidence/rails.json')
        self.assertEqual(stats['angles'],sha('angles.py'))
        for rig in RAILS:
            self.assertGreater(stats['rigs'][rig]['mean'],.85)
            for frame in [90,155,203,250,328,329]:
                eye,aim,lens=find_camera(rig,frame,0)
                self.assertTrue(np.allclose(project(rig,np.array(aim)[None,:],frame,0)[0,:2],.5))
                self.assertGreater(eye[2],.1);self.assertGreater(lens,10)

    def test_matched_bonds(self):
        study=load('evidence/bonds.json')
        self.assertTrue(study['matched_publication'])
        self.assertEqual(study['comparison_sources']['bondstudy.cpp'],sha('bondstudy.cpp'))
        self.assertEqual(study['inputs']['dice.cpp'],sha('dice.cpp'))
        runs=study['runs']
        self.assertEqual(len(set(k['cells'] for k in runs.values())),1)
        self.assertEqual(runs['network']['timing'],runs['cascade']['timing'])
        self.assertNotEqual(runs['network']['timing'],runs['instant']['timing'])
        self.assertEqual(runs['network']['pairs_per_lag'],202000)
        self.assertEqual(study['paired']['50']['lower_p90_panes'],40)
        self.assertAlmostEqual(study['paired']['50']['p90_delta_mm'],-15.92646,4)

    def test_pane_measure(self):
        import csv
        data=load('evidence/trace_RA.json')
        self.assertEqual(data['panel'],26)
        self.assertEqual(data['measurements_sha'],sha('evidence/trace_RA.csv'))
        self.assertLess(data['peak_abs_error_l'],.001)
        with open('evidence/trace_RA.csv') as fp:rows=list(csv.DictReader(fp))
        self.assertEqual([int(row['frame']) for row in rows],list(range(90,330)))
        for r in rows:
            self.assertAlmostEqual(sum(float(r[k+'_l']) for k in ('unbroken','interlocked','free','resting')),
                                   float(r['total_l']),places=7)
            self.assertAlmostEqual(float(r['total_l']),83.517696,places=3)
            self.assertLessEqual(float(r['center_in_frame_l']),float(r['total_l'])+.0001)
        self.assertEqual([data[k] for k in ('first_crack','first_free','half_released','all_free',
                                            'first_rest','half_rest')],[113,115,124,154,203,227])
        self.assertEqual(data['max_prisms'],15249)

    def test_optical_subdivision(self):
        style=dict(volume='split',interlock=True,packing=True,deposit=True,rings=2,facets=True)
        base=dict(width=1920,samples=24,tracks={'precision':{}},fine_shutter=True,
            effects=True,skin=True,fps=30,glass='dice_precision',glass_style=style,reserve_mib=12800)
        self.assertIn('grainlight.py',dispatch.scripts(base))
        with self.assertRaises(SystemExit):dispatch.scripts(dict(base,reserve_mib=12799))
        with self.assertRaises(SystemExit):dispatch.scripts(dict(base,glass_style=dict(style,rings=0)))
        doc=load('evidence/subfacet.json')
        self.assertEqual(doc['sources']['grainlight.py'],sha('grainlight.py'))
        self.assertEqual(doc['geometry_sha'],sha('evidence/slab_precision.json'))
        self.assertTrue(doc['identical_mesh_and_velocity'])
        self.assertEqual(doc['matched_vertices'],load('evidence/slab_precision.json')['vertices'])

    def test_projected_aperture(self):
        import offline,zlib
        meta,rows,states,raw=offline.aperture()
        mask=np.frombuffer(zlib.decompress(raw),'u1').reshape(meta['grid_shape'])
        self.assertEqual(mask.shape,(240,2,216,384))
        pair=mask.mean(axis=(2,3))/255.
        self.assertLess(float(np.max(abs(pair[:23,0]-pair[:23,1]))),.00001)
        i=140-90
        for j,k in enumerate(('prior','packed')):
            self.assertAlmostEqual(pair[i,j],float(rows[i][k+'_fraction']),delta=7.e-6)
            self.assertAlmostEqual(float(rows[i][k+'_l']),[3.13634,83.51770][j],places=5)
        self.assertGreater(pair[i,1]/pair[i,0],12.)
        self.assertGreater(float(states[i]['centroid_z_m']),5.)
        self.assertAlmostEqual(float(states[i]['center_in_frame_l']),83.517696,places=5)
        self.assertEqual(float(states[i]['resting_l']),0.)
        # A following zlib member must not be silently ignored, even when
        # the filename and input manifest have not changed.
        with patch.object(Path,'read_bytes',return_value=raw+zlib.compress(b'trailing')):
            with self.assertRaisesRegex(ValueError,'invalid aperture grid'):offline.aperture()

    def test_calibration_scope(self):
        from transmit import identify,reassign
        from types import SimpleNamespace
        # Frame with an intact neighbour, a 5-sided held region from pane
        # 26 and split children both within and outside the target.
        f=SimpleNamespace(clock=[15],flag=[np.array([1,3,4])],
            birth=np.array([17,0]),breaks=np.array([100,7,9]),active=np.arange(4),
            parent=np.array([1,1,2,2]),panel=np.array([26,26,27]),num=np.array([5,4,4]))
        pick,n=identify(f,0,6+7+4*6)
        self.assertEqual(n,3)
        self.assertFalse(pick[:6].any())
        self.assertTrue(pick[6:13].all())
        self.assertEqual(pick[13:].tolist(),[True,True,False,False]*2+[True]*8+[False]*8)
        body=np.array([0,0,1,1,1,1]+[2,2,3,3,3,3,3]+[4,4,6,6]*2+[5]*8+[6]*8)
        copy=body.copy()
        visible=reassign(body,pick,'dielectric')
        self.assertTrue(np.array_equal(visible,copy+3*(pick&(copy>=4))))
        self.assertTrue(np.array_equal(reassign(body,pick,'clear'),np.where(pick,10,copy)))
        self.assertTrue(np.array_equal(reassign(body,None,'all'),copy+3*(copy>=4)))
        self.assertTrue(np.array_equal(reassign(body,pick,'facets'),copy))
        self.assertTrue(np.array_equal(body,copy))
        with self.assertRaises(ValueError):reassign(visible,pick,'dielectric')
        with self.assertRaises(ValueError):reassign(body,pick,'missing')
        with self.assertRaises(ValueError):identify(f,0,len(body)+1)
        f.active=f.active[:-1]
        with self.assertRaises(ValueError):identify(f,0,len(body))

    def test_matched_material_controls(self):
        from offline import optical
        info,shots=optical()
        with Image.open('evidence/interface_atlas.jpg') as im:
            self.assertEqual(im.size,(4*640,8*360))
            im.verify()
        self.assertEqual(info['increased_mae_after_crack'],5)
        self.assertEqual(info['increased_over12_after_crack'],6)
        self.assertLess(float(shots[0]['paired_mae']),.05)
        self.assertAlmostEqual(float(shots[3]['facets_over12']),.1836,places=4)
        self.assertAlmostEqual(float(shots[3]['dielectric_over12']),.4650,places=4)
        self.assertGreater(float(shots[3]['dielectric_dark12']),.25)
        self.assertLess(float(shots[-1]['dielectric_over12']),float(shots[-1]['facets_over12']))
        self.assertLess(max(float(r['dielectric_bg_mae']) for r in shots),.06)

    def test_edit_joins_and_rejection(self):
        from offline import conform_receipt
        from copy import deepcopy
        # Both live project and extracted archive use the same edit checks.
        root=Path('archive') if Path('archive/takes.json').exists() else Path('out/review')
        for kind in ('follow76','impact76'):
            path=root/(kind+'.json')
            if not path.exists():continue
            m=load(path)
            if root.name=='archive':
                entries=load('archive/takes.json')['takes']
                plans={k:load(root/k/'manifest.json') for k in m['tags']}
            else:
                entries={k:load(dispatch.stage(k)/'receipt.json')['remote'] for k in m['tags']}
                plans={k:load(dispatch.stage(k)/'manifest.json') for k in m['tags']}
            conform_receipt(m,plans,entries,kind)
            for field in ('source_index','first','end_exclusive'):
                bad=deepcopy(m)
                bad['shots'][0][field]+=1
                with self.assertRaises(ValueError):conform_receipt(bad,plans,entries,kind)
            bad=deepcopy(plans);bad['spill76']['files']['precision.bed']='different'
            with self.assertRaises(ValueError):conform_receipt(m,bad,entries,kind)
            if kind=='follow76':
                bad=deepcopy(plans);bad['spill76']['exposure']+=.01
                with self.assertRaises(ValueError):conform_receipt(m,bad,entries,kind)

    def test_exposure_order_and_guard(self):
        from transmit import treatment,SWATCH
        style=dict(interlock=True,volume='split',deposit=True,packing=True,rings=2,facets=True,interface='triplet')
        timeline=[['precision','RA',n] for n in (112,140) for _ in range(3)]
        cfg=dict(glass_style=style,tracks={'precision':{}},fine_shutter=True,skin=True,
                 width=1920,samples=24,fps=30,glass='dice_precision',reserve_mib=12800,
                 effects=True,audio=False,vibration=False,timeline=timeline)
        self.assertIn('transmit.py',dispatch.scripts(cfg))
        for idx in (2,1,0,4,5,3,3,5,0):
            self.assertEqual(treatment(cfg,idx),SWATCH[idx%3])
        for override in [dict(audio=True),dict(vibration=True),dict(timeline=timeline[:-1]),
                         dict(timeline=timeline[:2]+timeline[3:]+timeline[-1:]),
                         dict(timeline=[['precision','FA',112]]*3)]:
            with self.assertRaises(ValueError):treatment(dict(cfg,**override),0)
        for override in [dict(audio=True),dict(vibration=True),dict(reserve_mib=12799),
                         dict(glass='dice_hero'),dict(glass_style=dict(style,facets=False)),
                         dict(glass_style=dict(style,interface='mystery'))]:
            with self.assertRaises(SystemExit):dispatch.scripts(dict(cfg,**override))
        for j in (-1,6):
            with self.assertRaises(ValueError):treatment(cfg,j)
        self.assertEqual(treatment(dict(cfg,glass_style=dict(style,interface='prism')),2),'all')


if __name__ == "__main__":
    unittest.main()
