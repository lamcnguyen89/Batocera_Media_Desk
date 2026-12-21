import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web import app

import tempfile,os
from unittest.mock import Mock,call
c=app.app.test_client()
app.env_password_hash=app.generate_password_hash('test')
assert c.get('/status').status_code==401
for filename in ('index.html', 'static/chips.css', 'static/chips.js', 'static/Batocera_Wallpaper.jpg', 'static/favicon.ico'):
    url = '/' if filename == 'index.html' else '/' + filename
    with c.get(url) as response:
        assert response.status_code == 200
        assert response.data == (Path(app.app.root_path) / filename).read_bytes()
headers={'X-Desk':'1'}
with tempfile.TemporaryDirectory() as tmp:
 os.chdir(tmp)
 app.catalog.DB=Path(tmp)/'db'/'media-library.db'
 assert c.post('/login',json={'password':'test'}).status_code==403
 assert c.post('/login',headers=headers,json={'password':'wrong'}).status_code==401
 assert c.post('/login',headers=headers,json={'password':'test'}).json=={}
 assert c.get('/status').json['login_required'] is True
 assert c.post('/logout',headers=headers,json={}).status_code==200
 assert c.get('/status').status_code==401
 app.env_password_hash=None
 c=app.app.test_client()
 assert c.post('/login',headers=headers,json={'password':'test'}).status_code==404
 assert c.get('/status').json['login_required'] is False
 assert c.get('/status',environ_overrides={'REMOTE_ADDR':'203.0.113.10'}).status_code==403
 assert c.post('/control',json={}).status_code==403
 for k in ['Music','Audiobooks','Movies']:
    rows=c.get('/library?root='+k).json
    print(k,len(rows),sum(a[2] for a in rows))
    assert all(len(a)==4 for a in rows)
 root=Path(tmp)/'music'
 root.mkdir()
 app.roots['Music']=root
 def post(op,path='',name='',data=b'',code=200,id=''):
    r=c.post('/files',query_string=dict(op=op,root='Music',path=path,name=name,id=id),headers=headers,data=data)
    assert r.status_code==code,(op,r.status_code)
    return r.json
 post('mkdir',name='test')
 post('upload','test','abc.mp3',b'hello')
 post('upload','test','abc.mp3',b'hello',409)
 post('rename','test/abc.mp3','new.mp3')
 assert c.get('/download?root=Music&path=test/new.mp3').data==b'hello'
 app.rpc=Mock()
 for op in ('play','queue','Stop','PlayPause','previous','next','seek','volume','mute'):
    assert c.post('/control',headers=headers,json=dict(op=op,id=0,value=30,root='Music',path='test/new.mp3')).status_code==200
 assert app.rpc.call_count==9
 for key in ('Music','Audiobooks'):
    app.roots[key]=root
    app.rpc.reset_mock()
    (root/'test'/'last.mp3').touch()
    tracks=['test/missing.mp3','test/new.mp3','test/new.mp3','test/last.mp3']
    data=dict(op='play-list',root=key,tracks=tracks,position=2)
    assert c.post('/control',headers=headers,json=data).status_code==200
    items=[dict(file=str(root/track)) for track in tracks[1:]]
    assert app.rpc.call_args_list==[
        call('Playlist.Clear',playlistid=0),
        call('Playlist.Add',playlistid=0,item=items),
        call('Player.Open',item=dict(playlistid=0,position=1),options=dict(shuffled=False,repeat='off')),
    ]
    app.rpc.reset_mock()
    assert c.post('/control',headers=headers,json=dict(data,position=0)).status_code==404
    app.rpc.assert_not_called()
 post('delete','test')
 assert not (root/'test').exists()
 post('restore',id=post('trash')[0][0])
 assert (root/'test/new.mp3').read_bytes()==b'hello'
 (root/'link').symlink_to('/tmp')
 post('list','link',code=403)
 post('list','../',code=400)
 post('delete',code=400)
 print('passed')
