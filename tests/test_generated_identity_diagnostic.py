from copy import deepcopy
import unittest

from evaluation.ci import generated_identity_diagnostic as diagnostic


class GeneratedIdentityRegressionTest(unittest.TestCase):
    def setUp(self):
        self.report = {
            'seed': 1,
            'generator_version': diagnostic.VERSION,
            'counts': {
                'identity': {'total': diagnostic.FIXED_COUNT, **diagnostic.RECEIVER_CEILINGS},
                'business': {'total': 200, 'received': 200, 'value_hidden': 110,
                             'value_preserved': 90},
            },
        }

    def test_existing_baseline_with_complete_business_observations(self):
        self.assertEqual(diagnostic.check_cohort(self.report), [])

    def test_rejects_increase_in_each_receiver_metric(self):
        for key in ('sink_front', 'sink_rear', 'sink_any'):
            with self.subTest(metric=key):
                sample = deepcopy(self.report)
                sample['counts']['identity'][key] += 1
                self.assertTrue(any(key in issue for issue in diagnostic.check_cohort(sample)))

    def test_rolling_cohort_has_same_zero_receiver_ceiling(self):
        rolling = deepcopy(self.report)
        rolling['seed'] = 1000000001
        self.assertEqual(diagnostic.check_cohort(rolling), [])
        rolling['counts']['identity']['sink_any'] = 1
        self.assertTrue(any('sink_any' in issue for issue in diagnostic.check_cohort(rolling)))

    def test_rejects_missing_receiver_metric(self):
        del self.report['counts']['identity']['sink_rear']
        self.assertTrue(any('sink_rear' in issue for issue in diagnostic.check_cohort(self.report)))

    def test_rejects_excess_masking_or_missing_business_receiver_coverage(self):
        business = self.report['counts']['business']
        business.update(value_hidden=111, value_preserved=89)
        self.assertTrue(any('value_hidden' in issue for issue in diagnostic.check_cohort(self.report)))
        business.update(received=199, value_hidden=109)
        issues = diagnostic.check_cohort(self.report)
        self.assertTrue(any('held' in issue for issue in issues))
        self.assertTrue(any('incomplete' in issue for issue in issues))
