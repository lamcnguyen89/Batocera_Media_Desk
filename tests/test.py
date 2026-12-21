import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web import app

import tempfile,os
from unittest.mock import Mock
c=app.app.test_client()
assert c.get('/status').status_code==401
for url, filename in [('/', 'index.html'), ('/static/chips.css', 'static/chips.css'), ('/static/chips.js', 'static/chips.js')]:
    with c.get(url) as response:
        assert response.status_code == 200
        assert response.data == (Path(app.app.root_path) / filename).read_bytes()
headers={'X-Desk':'1'}
with tempfile.TemporaryDirectory() as tmp:
 os.chdir(tmp)
 app.password.write_text(app.generate_password_hash('test'))
 Path('setup').touch()
 assert c.post('/login',json={'password':'test'}).status_code==403
 assert c.post('/login',headers=headers,json={'password':'test','new':'longpassword123'}).json=={}
 assert 'volume' in c.get('/status').json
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
 post('delete','test')
 assert not (root/'test').exists()
 post('restore',id=post('trash')[0][0])
 assert (root/'test/new.mp3').read_bytes()==b'hello'
 (root/'link').symlink_to('/tmp')
 post('list','link',code=403)
 post('list','../',code=400)
 post('delete',code=400)
 print('passed')
