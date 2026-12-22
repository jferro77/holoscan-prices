import json, os, tempfile, unittest

import update


def archive(folder, groups):
    """groups: {group: [(product, print, market price)]}"""
    for group, rows in groups.items():
        os.makedirs(os.path.join(folder, str(group)))
        with open(os.path.join(folder, str(group), 'prices'), 'w', encoding='utf-8') as f:
            json.dump({'results': [{'productId': p, 'subTypeName': k, 'marketPrice': m} for p, k, m in rows]}, f)


class UpdateTest(unittest.TestCase):
    def test_weeks_one_by_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'out')
            weeks = [
                {7: [(20, 'Holofoil', 12.34), (20, 'Reverse Holofoil', None)], 8: [(5, 'Normal', 0.07)]},
                {7: [(20, 'Holofoil', None), (21, 'Unlimited Holofoil', 1.1)], 8: [(5, 'Normal', 0)]},
                # 5 moves to another group and 8 is left empty.
                {7: [(20, 'Holofoil', 4.35), (5, 'Normal', 0.09)]},
            ]
            for n, groups in enumerate(weeks):
                folder = os.path.join(tmp, str(n))
                archive(folder, groups)
                days, products = update.load(out)  # As on GitHub: a week, another day.
                update.add(days, products, f'2024-02-0{n + 1}', update.read_day(folder))
                update.save(out, days, products)
            self.assertEqual(os.listdir(os.path.join(out, 'g')), ['7.json'])
            with open(os.path.join(out, 'g', '7.json')) as f:
                data = json.load(f)
            self.assertEqual(data['days'], ['2024-02-01', '2024-02-02', '2024-02-03'])
            self.assertEqual(data['prices'], {
                '5': {'normal': [0, 7, None, 9]},
                '20': {'holofoil': [0, 1234, None, 435]},
                '21': {'unlimited-holofoil': [1, 110]},
            })
            with open(os.path.join(out, 'index.json')) as f:
                self.assertEqual(json.load(f), {'v': 1, 'updated': '2024-02-03', 'groups': {'7': [5, 15, 1]}})


if __name__ == '__main__':
    unittest.main()
