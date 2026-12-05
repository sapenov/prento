import json
from pathlib import Path
import tempfile
import unittest

import event_diagnostics as diagnostic


class EventDiagnosticsTest(unittest.TestCase):
    def validate_partial(self, status, stamps, uncertainty=None):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            stages={'producer':('intended','created','enqueued','dequeued','sent','terminal'),
                    'collector':('received',),'sink':('sink_completed',)}
            for pid,(role,choices) in enumerate(stages.items(),1):
                rows=[]
                for stage in choices:
                    if stage not in stamps:continue
                    row={'schema_version':1,'record_type':'event','role':role,'pid':pid,'id':1,
                         'stage':stage,'monotonic_ns':stamps[stage]}
                    if stage=='intended':row['uncertainty_ns']=1
                    if stage=='terminal':row['outcome']=status
                    if uncertainty and stage in uncertainty:row['uncertainty_ns']=uncertainty[stage]
                    rows.append(row)
                rows.append({'schema_version':1,'record_type':'trailer','role':role,'pid':pid,
                             'clock':'CLOCK_MONOTONIC','time_namespace':'time:[7]',
                             'event_count':len(rows),'overflow':False,'clock_error':False,'complete':True})
                (folder/f'{role}-{pid}-events.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
            diagnostic.validate_events(folder,[{'id':'1','status':status}])

    def test_partial_traces_reject_invalid_causality(self):
        valid={'intended':99,'created':100,'enqueued':101,'dequeued':102,'sent':103,
               'received':104,'sink_completed':105,'terminal':106}
        cases=[('producer_drop',{'intended':99,'created':100,'terminal':98}),
               ('producer_drop',{'intended':110,'created':100,'terminal':101}),
               ('failed_unknown',dict(valid,terminal=101)),
               ('failed_unknown',dict(valid,received=102)),
               ('failed_unknown',dict(valid,sink_completed=103)),
               ('failed_unknown',{k:v for k,v in valid.items() if k!='sent'}),
               ('failed_unknown',{k:v for k,v in valid.items() if k!='received'})]
        for status,stamps in cases:
            with self.subTest(status=status,stamps=stamps),self.assertRaises(ValueError):
                self.validate_partial(status,stamps)

    def test_unknown_completion_after_timeout_is_allowed(self):
        self.validate_partial('failed_unknown',{'intended':99,'created':100,'enqueued':101,
            'dequeued':102,'sent':103,'terminal':104,'received':105,'sink_completed':106})

    def test_drop_and_unknown_before_send_are_valid(self):
        self.validate_partial('producer_drop',{'intended':99,'created':100,'terminal':101})
        self.validate_partial('failed_unknown',{'intended':99,'created':100,'enqueued':101,
            'dequeued':102,'terminal':103})

    def test_non_scheduled_uncertainty_is_rejected(self):
        with self.assertRaises(ValueError):
            self.validate_partial('failed_unknown',{'intended':99,'created':100,'enqueued':101,
                'dequeued':102,'terminal':103}, {'created':2})

    def test_plan_produces_adjacent_matched_off_on_pairs(self):
        jobs=diagnostic.plan(['burst','slow'],[('push','fifo')],[42],2)
        self.assertEqual(len(jobs),16)
        for off,on in zip(jobs[::2],jobs[1::2]):
            self.assertEqual((off['events'],on['events']),('off','on'))
            for key in ('impl','scenario','admission','policy','seed','repeat'):
                self.assertEqual(off[key],on[key])

    def test_trace_integrity_and_namespace_are_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for i,role in enumerate(('producer','collector','sink'),1):
                event={'schema_version':1,'record_type':'event','role':role,'pid':i,'id':1,'stage':{'producer':'created','collector':'received','sink':'sink_completed'}[role],'monotonic_ns':100}
                trailer={'schema_version':1,'record_type':'trailer','role':role,'pid':i,'clock':'CLOCK_MONOTONIC','time_namespace':'time:[7]','event_count':1,'overflow':False,'clock_error':False,'complete':True}
                (folder/f'{role}-{i}-events.jsonl').write_text(json.dumps(event)+'\n'+json.dumps(trailer)+'\n')
            found=diagnostic.validate_events(folder)
            self.assertEqual(set(found),{'producer','collector','sink'})
            with self.assertRaisesRegex(ValueError,'PID'): diagnostic.validate_events(folder,child_pids={'producer':9,'collector':2,'sink':3})
            sink=folder/'sink-3-events.jsonl'
            rows=[json.loads(x) for x in sink.read_text().splitlines()]
            rows[-1]['time_namespace']='time:[8]'
            sink.write_text(''.join(json.dumps(row)+'\n' for row in rows))
            with self.assertRaisesRegex(ValueError,'namespace'): diagnostic.validate_events(folder)
            rows[-1]['time_namespace']='time:[7]';rows[-1]['complete']=False
            sink.write_text(''.join(json.dumps(row)+'\n' for row in rows))
            with self.assertRaisesRegex(ValueError,'incomplete'): diagnostic.validate_events(folder)

    def test_completed_trace_rejects_missing_duplicate_or_reordered_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            roles={'producer':['intended','created','enqueued','dequeued','sent','terminal'],
                   'collector':['received'],'sink':['sink_completed']}
            timestamps={'intended':99,'created':100,'enqueued':101,'dequeued':102,'sent':103,'received':104,'sink_completed':105,'terminal':106}
            def write(role,stages):
                pid={'producer':1,'collector':2,'sink':3}[role]
                rows=[]
                for stage in stages:
                    row={'schema_version':1,'record_type':'event','role':role,'pid':pid,'id':1,'stage':stage,'monotonic_ns':timestamps[stage]}
                    if stage=='intended':row['uncertainty_ns']=1
                    if stage=='terminal':row['outcome']='completed'
                    rows.append(row)
                rows.append({'schema_version':1,'record_type':'trailer','role':role,'pid':pid,'clock':'CLOCK_MONOTONIC','time_namespace':'time:[7]','event_count':len(stages),'overflow':False,'clock_error':False,'complete':True})
                (folder/f'{role}-{pid}-events.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
            for role,stages in roles.items():write(role,stages)
            outcomes=[{'id':'1','status':'completed'}]
            diagnostic.validate_events(folder,outcomes,{'producer':1,'collector':2,'sink':3})
            write('sink',[])
            with self.assertRaisesRegex(ValueError,'missing required'):diagnostic.validate_events(folder,outcomes)
            write('sink',['sink_completed','sink_completed'])
            with self.assertRaisesRegex(ValueError,'duplicate'):diagnostic.validate_events(folder,outcomes)
            timestamps['sink_completed']=90;write('sink',['sink_completed'])
            with self.assertRaisesRegex(ValueError,'out of order'):diagnostic.validate_events(folder,outcomes)


if __name__=='__main__':
    unittest.main()
