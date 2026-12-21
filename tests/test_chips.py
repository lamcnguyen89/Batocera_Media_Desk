"""Exercise chiptune indexing, playlist state, WAV streaming and simulated Kodi playback."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web import app

import tempfile,shutil
from unittest.mock import Mock, patch
from media_engine import chip
from flask import Flask

def test():
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        chip.DB=tmp/'test.db'
        chip.CACHE=tmp/'cache'
        chip.KODI_STAGE=tmp/'stage'
        # Use one real module to cover the decoder without touching the production catalog.
        sample=next(Path('/userdata/music').rglob('*.xm'))
        root=tmp/'library'
        root.mkdir()
        t=root/'test.xm'
        shutil.copyfile(sample,t)
        (root/'outside.xm').symlink_to(sample)
        (root/'.ignored.xm').touch()
        (root/'notes.txt').touch()
        app.roots['BatoceraMusic']=root
        web=Flask('test')
        fake=Mock()
        chip.register(web,app.path,fake)
        chip.scan(root)
        c=web.test_client()
        data=c.get('/chips').json
        assert len(data['tracks'])==1
        i=data['tracks'][0]['id']
        url=f'/chips/{i}/'
        assert c.post(url+'mark',json={'fav':True}).status_code==200
        assert c.post(url+'mark',json={'played':True}).status_code==200
        m={'title':'Round trip','tracks':[i]}
        mid=c.post('/chips/mix',json=m).json['id']
        assert c.post('/chips/mix',json=m).status_code==409
        assert c.post('/chips/mix',json={'id':mid,'title':'Edited','tracks':[i]}).status_code==200
        assert c.get('/chips').json['mixes'][0]['title']=='Edited'
        info=c.post(url+'prepare').json
        wav=c.get(url+'audio',headers={'Range':'bytes=0-43'})
        assert wav.status_code==206 and wav.data[:4]==b'RIFF' and len(wav.data)==44
        assert c.post(url+'kodi').status_code==200
        stage=chip.KODI_STAGE/info['file']
        fake.assert_called_once_with('Player.Open',item={'file':str(stage)})
        assert stage.is_file()
        t.rename(root/'.hidden.xm');chip.scan(root)
        assert not c.get('/chips').json['tracks']
        assert c.get(url+'audio').status_code==404
        (root/'.hidden.xm').rename(t);chip.scan(root)
        row=c.get('/chips').json['tracks'][0]
        assert row['id']==i and row['fav']==row['plays']==1
        c.post('/chips/mix',json={'id':mid,'remove':True})
        assert not c.get('/chips').json['mixes']
        with patch.object(app, 'env_password_hash', app.generate_password_hash('test')):
            guarded=app.app.test_client()
            assert guarded.get('/chips').status_code==401
            assert guarded.get(url+'audio').status_code==401
            assert guarded.post('/chips/mix',json=m).status_code==403
        print('Chiptune tests passed')
if __name__=='__main__':test()
