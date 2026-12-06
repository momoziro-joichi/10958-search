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
