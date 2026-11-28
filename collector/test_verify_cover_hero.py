"""Generated cover provenance is checked without inventing avatar pixel boxes."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import verify_daily_publication


class HeroCoverTests(unittest.TestCase):
    def fixture(self,root):
        directory=root/'collector/data/cover_assets'
        originals=root/'collector/data/poster_assets'
        directory.mkdir(parents=True); originals.mkdir(parents=True)
        keys=['hunter:8','hunter:9','hunter:7','survivor:20','survivor:16','survivor:5']
        catalog={'roles':{},'files':{}}
        sources=[]
        for index,key in enumerate(keys):
            filename=key.replace(':','_')+'.png'
            path=originals/filename
            Image.new('RGBA',(8,8),(index*31,90,120,255)).save(path)
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            catalog['roles'][key]={'icon':filename}
            catalog['files'][str(index)]={'file':filename,'png_sha256':digest}
            sources.append({'key':key,'file':path.relative_to(root).as_posix(),'sha256':digest})
        (originals/'avatars.json').write_text(json.dumps(catalog),encoding='utf-8')
        master=directory/'hero_master.png'
        Image.new('RGB',(12,16),'#19303b').save(master)
        manifest={'source':'image_gen','file':master.name,'sha256':hashlib.sha256(master.read_bytes()).hexdigest(),
                  'reference_keys':keys,'reference_sources':sources}
        summary={'cover_layout':'douyin_hero_v1','issue_number':3,'issue_label':'第三期','snapshot_date':'2026-11-10'}
        info={'size':[1080,1440],'role_frame_checks':[],
              'cover_character_checks':[{'camp':key.split(':')[0],'hero_id':int(key.split(':')[1])} for key in keys]}
        settings={'cover_layout':'douyin_hero_v1','issue_number':3,'issue_label':'第三期','snapshot_date':'2026-11-10'}
        self.save_manifest(root,summary,manifest)
        return summary,info,settings,manifest

    def save_manifest(self,root,summary,manifest):
        path=root/'collector/data/cover_assets/manifest.json'
        path.write_text(json.dumps(manifest),encoding='utf-8')
        summary['cover_art']={'manifest':path.relative_to(root).as_posix(),
                              'manifest_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}

    def test_six_original_references_need_no_pixel_level_boxes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); summary,info,settings,_=self.fixture(root)
            with patch.object(verify_daily_publication,'ROOT',root):
                result=verify_daily_publication.verify_cover_hero(summary,info,settings)
            self.assertEqual(result['original_reference_pngs_checked'],6)
            self.assertEqual(result['output_size'],[1080,1440])

    def test_master_artwork_change_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); summary,info,settings,_=self.fixture(root)
            path=root/'collector/data/cover_assets/hero_master.png'
            path.write_bytes(path.read_bytes()+b'x')
            with patch.object(verify_daily_publication,'ROOT',root),self.assertRaisesRegex(ValueError,'artwork checksum'):
                verify_daily_publication.verify_cover_hero(summary,info,settings)

    def test_invented_reference_role_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); summary,info,settings,manifest=self.fixture(root)
            manifest['reference_keys'][0]='hunter:5'
            self.save_manifest(root,summary,manifest)
            with patch.object(verify_daily_publication,'ROOT',root),self.assertRaisesRegex(ValueError,'roster'):
                verify_daily_publication.verify_cover_hero(summary,info,settings)

    def test_original_reference_checksum_cannot_be_relabelled(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); summary,info,settings,manifest=self.fixture(root)
            manifest['reference_sources'][0]['sha256']='0'*64
            self.save_manifest(root,summary,manifest)
            with patch.object(verify_daily_publication,'ROOT',root),self.assertRaisesRegex(ValueError,'original reference portrait checksum'):
                verify_daily_publication.verify_cover_hero(summary,info,settings)

    def test_approved_ratio_and_saved_date_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); summary,info,settings,_=self.fixture(root)
            info['size']=[1080,1920]
            with patch.object(verify_daily_publication,'ROOT',root),self.assertRaisesRegex(ValueError,'3:4'):
                verify_daily_publication.verify_cover_hero(summary,info,settings)
            info['size']=[1080,1440]; settings['snapshot_date']='2026-11-09'
            with patch.object(verify_daily_publication,'ROOT',root),self.assertRaisesRegex(ValueError,'saved settings'):
                verify_daily_publication.verify_cover_hero(summary,info,settings)


if __name__=='__main__':
    unittest.main()
