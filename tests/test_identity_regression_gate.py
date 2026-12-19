"""The gate does not accept equal aggregate rates with relocated exposure."""
import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evaluation'/'ci'))
from identity_regressions import gate, separated_gate
from identity_date import date_shape


class GateInvariant(unittest.TestCase):
    def test_separated_identity_fields_and_business_controls(self):
        totals, errors = separated_gate()
        self.assertEqual(totals, {'identity': 225, 'business': 17})
        self.assertEqual(errors, [])

    def test_shared_calendar_evidence_never_depends_on_age_or_checksum(self):
        for digits,code in (('000229','3'),('20000229','8'),('18730214','9'),
                            ('19010228','2'),('19991231','*')):
            self.assertTrue(date_shape(digits,code))
        for digits,code in (('19000229','1'),('000229','1'),('20000229','2'),
                            ('20000101','9'),('20360230','4')):
            self.assertFalse(date_shape(digits,code))

    def test_same_total_with_new_fragment_or_path_still_fails(self):
        safe={'local':'hold','residual':{'copy':[],'reviewed_copy':[],
                                        'dispatch_raw':[],'dispatch_copy':[]}}
        base={'synthetic/a':copy.deepcopy(safe),'synthetic/b':copy.deepcopy(safe)}
        base['synthetic/a']['residual']['dispatch_raw']=[0]
        for target, path, fragment in (('a','dispatch_raw',1),('b','dispatch_raw',0),
                                       ('a','dispatch_copy',0)):
            new=copy.deepcopy(base)
            new['synthetic/a']['residual']['dispatch_raw']=[]
            new['synthetic/'+target]['residual'][path]=[fragment]
            self.assertEqual(len(gate(base,new)),1)

    def test_unreviewed_exposure_can_move_behind_review_but_never_send(self):
        old={'x':{'local':'normal','residual':{'copy':[0],'reviewed_copy':[],
                                              'dispatch_copy':[]}}}
        new={'x':{'local':'review','residual':{'copy':[],'reviewed_copy':[0],
                                              'dispatch_copy':[]}}}
        self.assertFalse(gate(old,new))
        new['x']['residual']['dispatch_copy']=[0]
        self.assertEqual(len(gate(old,new)),1)
