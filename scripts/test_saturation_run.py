import json
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import saturation_run as sat


class SaturationRunnerTest(unittest.TestCase):
    def test_matrix_has_paired_implementations_and_fixed_load(self):
        jobs = sat.plan()
        self.assertEqual(len(jobs),16)
        self.assertEqual({j['rate'] for j in jobs},{200,400})
        for i in range(0,len(jobs),2):
            a,b=jobs[i:i+2]
            self.assertEqual((a['impl'],b['impl']),('cpp','go'))
            for key in ('scenario','admission','policy','rate','seed','repeat','duration_ms'):
                self.assertEqual(a[key],b[key])
            self.assertEqual(a['scenario'],'steady')
            self.assertEqual(a['duration_ms'],30000)

    def test_offer_window_and_backlog_use_observed_timestamps(self):
        origin=1_000_000_000
        rows=[
            {'id':'1','producer':'0','class':'bulk','bytes':'1000','intended_ns':str(origin), 'send_ns':str(origin+1), 'end_ns':str(origin+20_000_000_000), 'status':'completed'},
            {'id':'2','producer':'0','class':'bulk','bytes':'1000','intended_ns':str(origin+1_000_000_000), 'send_ns':str(origin+2_000_000_000), 'end_ns':str(origin+35_000_000_000), 'status':'completed'},
            {'id':'3','producer':'0','class':'bulk','bytes':'1000','intended_ns':str(origin+2_000_000_000), 'send_ns':'0', 'end_ns':str(origin+2_000_000_001), 'status':'producer_drop'},
            {'id':'4','producer':'0','class':'bulk','bytes':'1000','intended_ns':str(origin+3_000_000_000), 'send_ns':str(origin+3_000_000_001), 'end_ns':str(origin+31_000_000_000), 'status':'failed_unknown'},
        ]
        result=sat.summarize(rows,30000)
        self.assertEqual((result['generated'],result['completed'],result['producer_drop'],result['failed_unknown']),(4,2,1,1))
        self.assertEqual((result['completion_during_offer'],result['completed_after_offer']),(1,1))
        self.assertEqual(result['steady_completed'],1)
        self.assertEqual(result['steady_bytes'],1000)
        self.assertAlmostEqual(result['steady_messages_per_second'],1/15)
        self.assertAlmostEqual(result['steady_megabytes_per_second'],1000/15/1_000_000)
        self.assertEqual(len(result['bins']),3)

    def test_plateau_requires_both_units_bins_backlog_and_known_outcomes(self):
        def result(msg=100,mb=3,drop=200,unknown=0):
            return {'generated':10000,'producer_drop':drop,'failed_unknown':unknown,'completed_after_offer':0,
                    'steady_messages_per_second':msg,'steady_megabytes_per_second':mb,
                    'bins':[{'messages_per_second':msg,'megabytes_per_second':mb} for _ in range(3)]}
        good=result()
        self.assertEqual(sat.assess(good,result(msg=105,mb=3.1))['status'],'observed_plateau_with_backlog')
        self.assertEqual(sat.assess(good,result(msg=120))['status'],'inconclusive')
        self.assertEqual(sat.assess(good,result(mb=4))['status'],'inconclusive')
        self.assertEqual(sat.assess(good,result(drop=0))['status'],'inconclusive')
        self.assertEqual(sat.assess(good,result(unknown=1))['status'],'inconclusive')
        changed=result();changed['bins'][1]['messages_per_second']=130
        self.assertEqual(sat.assess(good,changed)['status'],'inconclusive')

    def test_environment_evidence_requires_finite_limits_and_declared_image_digest(self):
        env={'cgroup_cpu_max':'400000 100000','cgroup_memory_max':'1073741824','runner_image':'sha256:'+'a'*64}
        self.assertTrue(sat.environment_eligible(env))
        for key,value in (('cgroup_cpu_max','max 100000'),('cgroup_memory_max','max'),('runner_image',None),('runner_image','tag:latest')):
            changed=dict(env);changed[key]=value
            self.assertFalse(sat.environment_eligible(changed))

    def test_offered_schedule_requires_all_seeded_messages_even_when_dropped(self):
        config={'duration_ms':20,'rate':100,'seed':42,'critical_fraction':.3,'producers':2,
                'critical_bytes':3,'bulk_bytes':5}
        rows=[{'id':'1','producer':'0','class':'critical','bytes':'3','intended_ns':'1000','status':'completed'},
              {'id':'2','producer':'1','class':'bulk','bytes':'5','intended_ns':'10001000','status':'producer_drop'}]
        sat.validate_offered(rows,config)
        with self.assertRaisesRegex(ValueError,'stopped'):
            sat.validate_offered(rows[:1],config)
        changed=[dict(row) for row in rows];changed[1]['class']='critical';changed[1]['bytes']='3'
        with self.assertRaisesRegex(ValueError,'seed'):
            sat.validate_offered(changed,config)

    def test_runner_pairs_jobs_and_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cpp=root/'cpp';go=root/'go';usage=root/'usage'
            for p in (cpp,go,usage):p.write_bytes(p.name.encode())
            usage.chmod(0o755)
            output=root/'out';calls=[]
            def fake_run(args,scenario,admission,policy,seed,repeat,dest):
                self.assertNotIn('PRENTO_PROFILE_DIR',os.environ)
                calls.append((args.impl,args.rate,args.duration_ms,args.usage_binary,args.go_metrics,args.exact_resources))
                case=dest/f'{scenario}-seed-{seed}-{admission}-{policy}-{repeat}';case.mkdir()
                (case/'run.json').write_text(json.dumps({'producer_summary':{'generated':1,'completed':1}}))
            dummy={'generated':1,'completed':1,'producer_drop':0,'failed_unknown':0,'completed_after_offer':0,
                   'steady_messages_per_second':1,'steady_megabytes_per_second':1,'bins':[]}
            with patch.dict(os.environ,{'PRENTO_PROFILE_DIR':'/should-not-be-used'}), patch.object(sat.bench,'run',side_effect=fake_run),patch.object(sat,'collect_trial',return_value=(dummy,{})):
                sat.run_sweep(output,cpp,go,usage)
                self.assertEqual(os.environ['PRENTO_PROFILE_DIR'],'/should-not-be-used')
            self.assertEqual([x[0] for x in calls[:2]],['cpp','go'])
            self.assertEqual([x[0] for x in calls[2:]],['cpp','go']*8)
            self.assertTrue(all(x[4] and x[5] for x in calls))
            self.assertTrue(all(x[2]==30000 for x in calls[2:]))
            manifest=json.loads((output/'saturation.json').read_text())
            self.assertEqual(manifest['status'],'execution_completed')
            self.assertEqual(manifest['validation'],'pending')
            before=(output/'saturation.json').read_bytes()
            with self.assertRaises(FileExistsError):sat.run_sweep(output,cpp,go,usage)
            self.assertEqual((output/'saturation.json').read_bytes(),before)

    def test_failure_is_retained_and_not_marked_complete(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cpp=root/'cpp';go=root/'go';usage=root/'usage'
            for p in (cpp,go,usage):p.write_bytes(p.name.encode())
            usage.chmod(0o755)
            def fail_after_log(args,scenario,admission,policy,seed,repeat,dest):
                case=dest/f'{scenario}-seed-{seed}-{admission}-{policy}-{repeat}';case.mkdir()
                (case/'producer.log').write_text('partial evidence')
                raise RuntimeError('deliberate')
            with patch.object(sat.bench,'run',side_effect=fail_after_log):
                with self.assertRaisesRegex(RuntimeError,'deliberate'):sat.run_sweep(root/'out',cpp,go,usage)
            manifest=json.loads((root/'out'/'saturation.json').read_text())
            self.assertEqual(manifest['status'],'failed')
            self.assertEqual(manifest['warmup']['jobs'][0]['status'],'failed')
            self.assertEqual(manifest['warmup']['jobs'][0]['partial_artifacts']['producer.log'],hashlib.sha256(b'partial evidence').hexdigest())

    def test_resource_sidecars_require_matching_unique_child_processes_and_launches(self):
        with tempfile.TemporaryDirectory() as root:
            case=Path(root);(case/'resources').mkdir()
            launcher={'path':'/tmp/launcher','sha256':'a'*64}
            commands={role:['/tmp/program',role] for role in ('producer','collector','sink')}
            launches={};files={};measurements={}
            for pid,role in enumerate(('producer','collector','sink'),1):
                path=case/'resources'/f'{role}.json'
                path.write_text(json.dumps({'schema_version':1,'child_pid':pid,'exec_errno':0,'exit_code':0,
                                            'term_signal':0,'wait_status':0,'cpu_seconds':.25,'peak_rss_kib':12}))
                files[role]={'path':f'resources/{role}.json','sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                measurements[f'{role}_cpu_seconds']=.25;measurements[f'{role}_peak_rss_kib']=12
                launches[role]=[launcher['path'],str(path),'--',*commands[role]]
            sat.validate_usage(case,files,measurements,launcher,commands,launches)
            altered={role:list(cmd) for role,cmd in launches.items()};altered['sink'][-1]='collector'
            with self.assertRaisesRegex(ValueError,'launch'):
                sat.validate_usage(case,files,measurements,launcher,commands,altered)
            data=json.loads((case/'resources'/'sink.json').read_text());data['child_pid']=1
            path=case/'resources'/'sink.json';path.write_text(json.dumps(data))
            files['sink']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,'child'):
                sat.validate_usage(case,files,measurements,launcher,commands,launches)


if __name__=='__main__':unittest.main()
