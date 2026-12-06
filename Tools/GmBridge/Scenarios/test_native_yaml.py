import unittest
import yaml
from repair_room import native


class NativeYamlTests(unittest.TestCase):
    def test_on_off_enum_names_are_strings_including_nested_values_and_keys(self):
        for name in ['Off','On','Yes','No','OFF','ON','yes','no']:
            with self.subTest(name=name):self.assertEqual(name,native(name+'\r\n'))
        self.assertEqual({'Off':'On','values':['Off','On']},native('Off: On\nvalues: [Off, On]'))

    def test_real_booleans_stay_boolean_without_changing_pyyaml_safe_loader(self):
        for name,value in [('true',True),('True',True),('false',False),('False',False)]:
            with self.subTest(name=name):self.assertIs(value,native(name))
        self.assertIs(False,yaml.safe_load('Off'))

    def test_blood_data_keeps_native_type_as_opaque_data(self):
        value = native('- ReagentId: Blood\n  Quantity: 300\n  data:\n  - !type:DnaData\n    dna: ACGT\n')
        self.assertEqual(value[0]['Quantity'], 300)
        self.assertEqual(value[0]['data'], [
            {'$yamlTag': '!type:DnaData', '$value': {'dna': 'ACGT'}}])

    def test_opaque_type_supports_sequences_and_scalars_without_class_loading(self):
        self.assertEqual(native('!type:Samples [1, false]'),
            {'$yamlTag': '!type:Samples', '$value': [1, False]})
        self.assertEqual(native('!type:Identifier abc'),
            {'$yamlTag': '!type:Identifier', '$value': 'abc'})

    def test_python_object_tags_remain_rejected(self):
        with self.assertRaises(yaml.constructor.ConstructorError):
            native('!!python/object/apply:builtins.str [payload]')


if __name__ == '__main__':
    unittest.main()
