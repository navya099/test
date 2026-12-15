"""Run with python test_landxml_gui.py beside landxml_gui.py and landxml_edits.py."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from landxml_gui import build_config, list_alignments
from landxml_edits import read_edit
from landxml import read_landxml


def fixture():
    alignments=[]
    for name,east,profile in [('center',100,True),('up',102,False),('down',98,False)]:
        prof='<Profile><ProfAlign><PVI>0 10</PVI><PVI>100 11</PVI></ProfAlign></Profile>' if profile else ''
        alignments.append(f'<Alignment name="{name}" staStart="0" length="100"><CoordGeom><Line length="100"><Start>0 {east}</Start><End>100 {east}</End></Line></CoordGeom>{prof}</Alignment>')
    return '<LandXML version="1.2"><Units><Metric linearUnit="meter"/></Units><CoordinateSystem ogcWktCode="test"/><Alignments>'+''.join(alignments)+'</Alignments></LandXML>'

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'복선.xml';self.path.write_text(fixture(),encoding='utf-8')
        self.ref={'path':self.path,'index':1}
        self.tracks=[{'path':self.path,'index':2,'id':'up','name':'상선','offset':0.1,'trim':(10,90)}, {'path':self.path,'index':3,'id':'down','name':'하선'}]
    def test_config(self):
        rows=list_alignments(self.path);self.assertEqual(len(rows),3);self.assertTrue(rows[0]['profile']);self.assertFalse(rows[1]['profile'])
        cfg=json.loads(json.dumps(build_config(self.ref,self.tracks),ensure_ascii=False))
        for i,row in enumerate(cfg):
            e=read_edit(row['edit'],self.path.parent,row['id'])
            self.assertEqual(e['profile']['reference']['alignment'],1)
            _,entries=read_landxml(row['path'],alignment_selector=row['alignment'],allow_missing_profile=True)
            self.assertEqual(len(entries),1);self.assertFalse(entries[0].vertical)
            if 'trim' in e: entries[0].trim(*e['trim'])
            self.assertEqual(entries[0].horizontal[0].start,10 if i==0 else 0)
        self.assertEqual(cfg[0]['edit']['profile']['reference']['elevation_offset_m'],0.1)
        self.assertNotIn('elevation_offset_m',cfg[0])
    def test_duplicate_alignment(self):
        self.tracks[0]['index']=1
        with self.assertRaises(ValueError):build_config(self.ref,self.tracks)
    def test_duplicate_id(self):
        self.tracks[1]['id']='up'
        with self.assertRaises(ValueError):build_config(self.ref,self.tracks)
    def test_invalid_trim(self):
        self.tracks[0]['trim']=(0,101)
        with self.assertRaises(ValueError):build_config(self.ref,self.tracks)
    def test_missing_reference_profile(self):
        self.ref['index']=2
        with self.assertRaises(ValueError):build_config(self.ref,self.tracks)
    def test_invalid_offset(self):
        self.tracks[0]['offset']='nan'
        with self.assertRaises(ValueError):build_config(self.ref,self.tracks)

if __name__=='__main__':unittest.main(verbosity=2)
