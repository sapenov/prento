import csv
import json
from pathlib import Path
import tempfile
import unittest

import export_events


class EventExportTest(unittest.TestCase):
    def test_completed_and_dropped_rows_have_only_observed_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            roles={'producer':{'intended':90,'created':100,'enqueued':101,'dequeued':102,'sent':103,'terminal':106},
                   'collector':{'received':104},'sink':{'sink_completed':105}}
            for pid,(role,stages) in enumerate(roles.items(),1):
                rows=[]
                for stage,ns in stages.items():
                    event={'schema_version':1,'record_type':'event','role':role,'pid':pid,'id':1,'stage':stage,'monotonic_ns':ns}
                    if stage=='intended':event['uncertainty_ns']=2
                    if stage=='terminal':event['outcome']='completed'
                    rows.append(event)
                if role=='producer':
                    for stage,ns in (('intended',100),('created',110),('terminal',111)):
                        event={'schema_version':1,'record_type':'event','role':role,'pid':pid,'id':2,'stage':stage,'monotonic_ns':ns}
                        if stage=='intended':event['uncertainty_ns']=1
                        if stage=='terminal':event['outcome']='producer_drop'
                        rows.append(event)
                rows.append({'schema_version':1,'record_type':'trailer','role':role,'pid':pid,'clock':'CLOCK_MONOTONIC','time_namespace':'time:[7]','event_count':len(rows),'overflow':False,'clock_error':False,'complete':True})
                (folder/f'{role}-{pid}-events.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
            outcomes=[{'id':'1','class':'critical','bytes':'256','status':'completed'},
                      {'id':'2','class':'bulk','bytes':'32768','status':'producer_drop'}]
            job={'impl':'cpp','scenario':'steady','admission':'push','policy':'fifo','seed':42,'repeat':1}
            rows=export_events.assemble_rows(job,outcomes,folder,{'producer':1,'collector':2,'sink':3})
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]['scheduled_monotonic_ns'],90)
            self.assertEqual(rows[0]['scheduled_uncertainty_ns'],2)
            self.assertEqual(rows[0]['completed_monotonic_ns'],105)
            self.assertEqual(rows[1]['outcome'],'producer_drop')
            for field in ('enqueued_monotonic_ns','dequeued_monotonic_ns','sent_monotonic_ns','received_monotonic_ns','completed_monotonic_ns'):
                self.assertEqual(rows[1][field],'')
            self.assertEqual(rows[1]['time_namespace'],'time:[7]')

    def test_output_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'rows.csv';target.write_text('keep')
            with self.assertRaises(FileExistsError):export_events.write_rows(target,[])
            self.assertEqual(target.read_text(),'keep')


if __name__=='__main__':
    unittest.main()
