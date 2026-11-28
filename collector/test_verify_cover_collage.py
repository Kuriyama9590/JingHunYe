import copy
import unittest

from verify_daily_publication import verify_cover_collage


class CoverCollageTests(unittest.TestCase):
    def fixture(self):
        summary={'cover_layout':'unframed_character_collage_v1','issue_number':3,'issue_label':'第三期',
                 'sides':{'hunter':{'roles':[{'hero_id':8}]},'survivor':{'roles':[{'hero_id':16}]}}}
        info={'role_frame_checks':[], 'cover_character_checks':[
            {'camp':'hunter','hero_id':8,'box':[0,300,500,900]},
            {'camp':'survivor','hero_id':16,'box':[450,500,1080,1440]}]}
        settings={'issue_number':3,'issue_label':'第三期','cover_layout':'unframed_character_collage_v1'}
        return summary,info,settings

    def test_complete_unframed_roster_may_overlap(self):
        self.assertEqual(verify_cover_collage(*self.fixture()),2)

    def test_omission_duplicate_and_invented_character_are_rejected(self):
        for mode in ('omitted','duplicate','invented'):
            summary,info,settings=self.fixture()
            if mode=='omitted': info['cover_character_checks'].pop()
            elif mode=='duplicate': info['cover_character_checks'][1]=copy.deepcopy(info['cover_character_checks'][0])
            else: info['cover_character_checks'][1]['hero_id']=1
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'roster'):
                verify_cover_collage(summary,info,settings)

    def test_character_cannot_be_cropped_outside_image(self):
        summary,info,settings=self.fixture()
        info['cover_character_checks'][0]['box'][0]=-1
        with self.assertRaisesRegex(ValueError,'cropped'):
            verify_cover_collage(summary,info,settings)

    def test_collage_cannot_restore_character_frames_or_wrong_issue(self):
        summary,info,settings=self.fixture()
        info['role_frame_checks']=[{'hero_ids':[8]}]
        with self.assertRaisesRegex(ValueError,'frames'):
            verify_cover_collage(summary,info,settings)
        info['role_frame_checks']=[]
        summary['issue_number']=4
        with self.assertRaisesRegex(ValueError,'saved image settings'):
            verify_cover_collage(summary,info,settings)

    def test_positive_issue_number_is_not_fixed_to_third_issue(self):
        summary,info,settings=self.fixture()
        summary.update(issue_number=4,issue_label='第四期')
        settings.update(issue_number=4,issue_label='第四期')
        self.assertEqual(verify_cover_collage(summary,info,settings),2)


if __name__=='__main__':
    unittest.main()
