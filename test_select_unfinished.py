import tempfile
import unittest
from pathlib import Path
from structural_checkpoint import save
from structural_resume import identity
from schedule_subpartitions import run
from select_unfinished import select

class SelectionTests(unittest.TestCase):
    def test_combines_sources_and_preserves_pending(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'whole.json';ident=identity('23',99)
            save(p,dict(schema=1,identity=ident,completed={'0':{'rejected':1}}),ident)
            self.assertEqual(select('23',99,p,d)['pending'],[dict(mask=1,tokens=['2','3'])])
            run(['2','3'],99,Path(d)/'subpartitions_mask1',10)
            self.assertEqual(select('23',99,p,d),dict(reused=[0,1],pending=[]))
            with self.assertRaises(ValueError): select('23',98,p,d)

    def test_all_masks_preserve_digit_order_and_unique_cuts(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'whole.json';ident=identity('1234',99)
            save(p,dict(schema=1,identity=ident,completed={}),ident)
            result=select('1234',99,p,d)
            self.assertEqual(len(result['pending']),8)
            self.assertEqual(len({tuple(x['tokens']) for x in result['pending']}),8)
            for x in result['pending']:
                self.assertEqual(''.join(x['tokens']),'1234')
                self.assertEqual(len(x['tokens']),x['mask'].bit_count()+1)
            self.assertEqual(result['pending'][0]['tokens'],['1234'])
            self.assertEqual(result['pending'][-1]['tokens'],list('1234'))

    def test_corrupt_subpartition_cannot_be_reused(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'whole.json';ident=identity('23',99)
            save(p,dict(schema=1,identity=ident,completed={}),ident)
            directory=Path(d)/'subpartitions_mask1'
            run(['2','3'],99,directory,10)
            record=directory/'1_0.json'
            data=json.loads(record.read_text())
            data['identity']['sources']['strategy_probe.py']='stale'
            record.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                select('23',99,p,d)
