import unittest
from unittest.mock import Mock, patch
from power_light_trials import validate_light, validate_battery_flow, pending_power_cases, appearance_state, validate_unlit_fixture, PowerTrial
from repair_room import RepairError


class PowerCriteriaTests(unittest.TestCase):
    def test_new_root_remains_in_cleanup_ledger_when_anchoring_check_fails(self):
        client=Mock();client.case='power-apc-breaker:APCBasic';client.server_uid.return_value='70'
        client.call.side_effect=[{'entities':[]},None,{'entities':[{'entity':'80','prototype':'GeneratorBasic15kW','x':1.5,'y':2.5}]}]
        trial=PowerTrial(client,'apc-breaker',{'grid':'90'})
        with patch.object(trial,'fields',return_value={'MetaData/NetEntity':80,'MetaData/EntityPrototype/ID':'GeneratorBasic15kW','Transform/Anchored':False}):
            with self.assertRaises(RepairError):trial.place('GeneratorBasic15kW',[('generator',1.5,2.5)])
        self.assertEqual(trial.owned.get('generator'),'70','Known new UID must survive failed fixture validation')

    def test_zero_load_powered_flag_needs_live_control_and_exact_empty_or_broken_visual(self):
        empty={'powered':True,'lit':False,'lightEnabled':False,'clientLightEnabled':False,'load':0,
               'visual':'Empty','clientVisual':'Empty'}
        control={'powered':True,'lit':True,'lightEnabled':True,'clientLightEnabled':True}
        validate_unlit_fixture(empty,control,'Empty')
        with self.assertRaises(ValueError):validate_unlit_fixture(empty,{**control,'powered':False},'Empty')
        with self.assertRaises(ValueError):validate_unlit_fixture({**empty,'visual':'Off'},control,'Empty')

    def test_native_tagged_appearance_is_read_without_deserializing_arbitrary_types(self):
        self.assertEqual(appearance_state('enum.PowerDeviceVisuals.Powered: !type:Boolean True\n'
                                         'enum.PoweredLightVisuals.BulbState: !type:PoweredLightState On\n'),'On')
        with self.assertRaises(ValueError): appearance_state('Other: !type:Something On')

    def test_requested_on_or_load_alone_does_not_prove_light(self):
        state={'powered':True,'lit':True,'lightEnabled':True,'clientLightEnabled':True}
        validate_light(state,True)
        for key in state:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_light({**state,key:False},True)

    def test_powered_but_switched_off_is_distinct_from_power_loss(self):
        validate_light({'powered':True,'lit':False,'lightEnabled':False,'clientLightEnabled':False},False)
        with self.assertRaises(ValueError):
            validate_light({'powered':False,'lit':False,'lightEnabled':True,'clientLightEnabled':True},False)

    def test_fallback_requires_real_charge_decrease_and_restoration_increase(self):
        validate_battery_flow(500,400,'discharge')
        validate_battery_flow(500,600,'charge')
        with self.assertRaises(ValueError): validate_battery_flow(500,500,'discharge')
        with self.assertRaises(ValueError): validate_battery_flow(500,400,'charge')

    def test_unresolved_case_blocks_shared_arena_and_old_pass_does_not_skip(self):
        a='power-apc-breaker:APCBasic';b='power-bulb-replace:APCBasic'
        events=[{'event':'case_started','case':a,'session':'current'}]
        with self.assertRaises(ValueError): pending_power_cases(events,[b],'current')
        events.append({'event':'result','case':a,'session':'current','cleanupVerified':True})
        self.assertEqual(pending_power_cases(events,[a],'current'),[])
        self.assertEqual(pending_power_cases(events,[a],'new'),[a])


if __name__=='__main__': unittest.main()
