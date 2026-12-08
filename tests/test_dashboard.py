import unittest
from datetime import date

import dashboard


class DashboardTests(unittest.TestCase):
    def test_renders_real_counts_with_escaped_provenance(self):
        fixture = {'summary': [('all', 1, 4, 64, 16, 3, 0)],
                   'daily': [(date(2024, 4, 1), 'train', 4, 64, 16)],
                   'by_hour': [(6, 4, 1)], 'by_weekday_hour': [(1, 6, 4, 1)],
                   'by_category': [(7, 3, 4, 64, 16)]}
        page = dashboard.render(fixture, {'dataset': 'A < B'},
                                {'stores': 1, 'store_product_pairs': 4, 'cities': 1})
        self.assertIn('25.00%', page)
        self.assertIn('1 / 4 flagged hours', page)
        self.assertIn('A &lt; B', page)
        self.assertIn('MG 7 / Cat 3', page)
        self.assertIn('06:00', page)
