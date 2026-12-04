import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).resolve().parents[1] / 'worlds/lightyear_frontier/logic.py'
spec = importlib.util.spec_from_file_location('lightyear_logic', path)
logic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(logic)


class FuelLogicTests(unittest.TestCase):
    def test_deliveries_need_the_oil_presser(self):
        data = {'natural_items': ['Stone', 'Wood', 'Wheat'],
                'constructs': {'OilPresser': ['Stone', 'Wood'], 'DeliveryStation': []},
                'recipes': {}, 'deliveries': {'Wheat_1': {'ingredients': ['Wheat'], 'previous': None}}}
        shuffled = {'OilPresser': 'Oil Presser'}
        self.assertFalse(logic.ProgressionLogic(data, shuffled, set()).delivery('Wheat_1'))
        self.assertTrue(logic.ProgressionLogic(data, shuffled, {'Oil Presser'}).delivery('Wheat_1'))


if __name__ == '__main__':
    unittest.main()
