import unittest
from door_access_trials import validate_frame, validate_access_reversal, validate_actor, pending_door_cases


class DoorCriteriaTests(unittest.TestCase):
    def test_old_session_pass_does_not_skip_new_session_trial(self):
        case='door-open-close:AirlockSecurityLocked'
        events=[{'event':'case_started','case':case,'session':'old'},
                {'event':'result','case':case,'cleanupVerified':True,'session':'old'}]
        self.assertEqual(pending_door_cases(events,[case],'new'),[case])
        self.assertEqual(pending_door_cases(events,[case],'old'),[])

    def test_other_scenario_cannot_reuse_arena_with_unreconciled_fixtures(self):
        events=[{'event':'case_started','case':'door-open-close:AirlockSecurityLocked'},
                {'event':'stopped','case':'door-open-close:AirlockSecurityLocked','cleanupVerified':False}]
        with self.assertRaises(ValueError):
            pending_door_cases(events, ['door-ui-access:AirlockSecurityLocked'])
        events.append({'event':'reconciled','case':'door-open-close:AirlockSecurityLocked','note':'Verified removal'})
        self.assertEqual(pending_door_cases(events,['door-ui-access:AirlockSecurityLocked']), ['door-ui-access:AirlockSecurityLocked'])

    def test_open_flag_without_collision_and_airtight_change_is_not_success(self):
        validate_frame({'Door/State':'Open','Airtight/AirBlocked':False,'Physics/CanCollide':False}, 'Open')
        with self.assertRaises(ValueError):
            validate_frame({'Door/State':'Open','Airtight/AirBlocked':True,'Physics/CanCollide':True}, 'Open')

    def test_access_write_needs_both_allow_and_deny_to_reverse(self):
        validate_access_reversal({'Security':True,'Engineering':False}, {'Security':False,'Engineering':True})
        with self.assertRaises(ValueError):
            validate_access_reversal({'Security':True,'Engineering':False}, {'Security':True,'Engineering':True})

    def test_other_hand_universal_tool_or_mob_bypass_invalidates_access_test(self):
        actor={'components':['HandsComponent'],'containers':{'body_part_slot_right hand':['10'],'body_part_slot_left hand':[],'id':[]}}
        validate_actor(actor, ['10'])
        with self.assertRaises(ValueError):
            validate_actor({**actor,'containers':{**actor['containers'],'body_part_slot_left hand':['20']}}, ['10'])
        with self.assertRaises(ValueError):
            validate_actor({**actor,'components':['HandsComponent','BypassInteractionChecksComponent']}, ['10'])


if __name__ == '__main__':
    unittest.main()
