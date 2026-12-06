import unittest
from atmos_device_trials import validate_transfer, validate_stopped


class AtmosAssertions(unittest.TestCase):
    def test_transfer_requires_positive_balanced_gas(self):
        validate_transfer([10,30,0], [8,24,0], [0,0,0], [2,6,0])
        for after, gained in (([10,30,0],[0,0,0]), ([8,24,0],[2,5,0]), ([8,24,0],[2,6,1])):
            with self.assertRaises(ValueError):
                validate_transfer([10,30,0],after,[0,0,0],gained)

    def test_stop_requires_retained_gradient_and_stable_moles(self):
        validate_stopped([1,2,3],[1,2,3], reserve=10)
        for values,reserve in (([1,2,4],10),([1,2,3],0)):
            with self.assertRaises(ValueError):
                validate_stopped([1,2,3],values,reserve=reserve)

    def test_nonfinite_measurement_or_reserve_is_not_stopped_proof(self):
        for before,after,reserve in (([float('nan')],[1],10),([1],[1],float('nan')),([1],[1],float('inf'))):
            with self.subTest(before=before,reserve=reserve),self.assertRaises(ValueError):
                validate_stopped(before,after,reserve=reserve)


if __name__=='__main__':unittest.main()
