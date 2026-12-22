"""Exercise the main HTTP routes, file manager and Kodi playback commands."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web import app

import errno,tempfile,os
import json
from unittest.mock import Mock,call,patch
c=app.app.test_client()
app.env_password_hash=app.generate_password_hash('test')
assert c.get('/status').status_code==401
with patch.object(app,'project_title','Batocera <Audio> & Video'):
    page=c.get('/')
    assert page.status_code==200
    assert b'<title>Batocera &lt;Audio&gt; &amp; Video</title>' in page.data
    assert b'alt="">Batocera &lt;Audio&gt; &amp; Video</strong>' in page.data
    assert b'data-action="kodi">Launch Kodi Media Library</button>' in page.data
for filename in ('static/chips.css', 'static/chips.js', 'static/Batocera_Wallpaper.jpg', 'static/favicon.ico'):
    with c.get('/' + filename) as response:
        assert response.status_code == 200
        assert response.data == (Path(app.app.root_path) / filename).read_bytes()
headers={'X-Desk':'1'}
assert c.post('/power/kodi',headers=headers,json={'password':'test'}).status_code==401
with tempfile.TemporaryDirectory() as tmp:
 os.chdir(tmp)
 app.catalog.DB=Path(tmp)/'db'/'media-library.db'
 app.shuffle_file=Path(tmp)/'config'/'audio-shuffle.json'
 app.audio_shuffle=False
 assert c.post('/login',json={'password':'test'}).status_code==403
 assert c.post('/login',headers=headers,json={'password':'wrong'}).status_code==401
 assert c.post('/login',headers=headers,json={'password':'test'}).json=={}
 assert c.get_cookie(app.app.config['SESSION_COOKIE_NAME']).secure is False
 assert c.get('/status').json['login_required'] is True
 with patch.object(app,'rpc') as power_rpc, patch.object(app,'attempts',{}):
    assert c.get('/power/shutdown').status_code==405
    assert c.post('/power/shutdown',json={'password':'test'}).status_code==403
    assert c.post('/power/unknown',headers=headers,json={'password':'test'}).status_code==404
    assert c.post('/power/restart',headers=headers,json={}).status_code==400
    for action in ('exit','shutdown','restart'):
       response=c.post('/power/'+action,headers=headers,json={'password':'wrong'})
       assert response.status_code==403 and response.json['error']=='Incorrect password.'
    power_rpc.assert_not_called()
    for action in ('exit','shutdown','restart'):
       assert c.post('/power/'+action,headers=headers,json={'password':'test'}).status_code==200
    assert power_rpc.call_args_list==[call('Application.Quit'),call('System.Shutdown'),call('System.Reboot')]
    power_rpc.reset_mock()
    for _ in range(6):
       assert c.post('/power/exit',headers=headers,json={'password':'wrong'}).status_code==403
    assert c.post('/power/exit',headers=headers,json={'password':'test'}).status_code==429
    assert c.post('/login',headers=headers,json={'password':'test'}).status_code==429
    power_rpc.assert_not_called()
 with (patch.object(app,'attempts',{}), patch.object(app,'kodi_launcher',None),
       patch.object(app,'rpc') as power_rpc, patch.object(app.subprocess,'run') as find_process,
       patch.object(app.subprocess,'check_output',return_value=b'123\n'),
       patch.dict(os.environb,{b'HOME':b'/'}),
       patch.object(Path,'read_bytes',return_value=b'HOME=/userdata/system\0WAYLAND_DISPLAY=wayland-0\0XDG_RUNTIME_DIR=/var/run\0'),
       patch.object(app.subprocess,'Popen') as spawn, patch.object(app.threading,'Thread')):
    def launch(password='test',request_headers=headers):
       return c.post('/power/kodi',headers=request_headers,json={'password':password})
    assert launch(request_headers={}).status_code==403
    assert launch('wrong').status_code==403
    find_process.assert_not_called()
    find_process.return_value.returncode=0
    assert launch().json=={'message':'Kodi is already running.'}
    find_process.side_effect=[Mock(returncode=1),Mock(returncode=0)]
    assert launch().status_code==409
    spawn.assert_not_called()
    find_process.side_effect=None
    find_process.return_value.returncode=1
    spawn.return_value.poll.return_value=None
    response=launch()
    assert response.status_code==202 and response.json=={'message':'Kodi is starting on Batocera.'}
    assert spawn.call_args.args==(['/usr/bin/batocera-es-swissknife','--kodi'],)
    assert spawn.call_args.kwargs['env'][b'HOME']==b'/userdata/system'
    assert spawn.call_args.kwargs['env'][b'WAYLAND_DISPLAY']==b'wayland-0'
    assert spawn.call_args.kwargs['start_new_session'] is True
    assert launch().status_code==202
    assert spawn.call_count==1
    power_rpc.assert_not_called()
 assert c.post('/logout',headers=headers,json={}).status_code==200
 assert c.get('/status').status_code==401
 assert c.post('/power/exit',headers=headers,json={'password':'test'}).status_code==401
 app.env_password_hash=None
 c=app.app.test_client()
 assert c.post('/login',headers=headers,json={'password':'test'}).status_code==404
 assert c.post('/power/shutdown',headers=headers,json={'password':'test'}).status_code==404
 assert c.post('/power/kodi',headers=headers,json={'password':'test'}).status_code==404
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
 destination_root=Path(tmp)/'roms'
 destination_root.mkdir()
 app.roots['ROMs']=destination_root
 def paste(source,path='',root='ROMs',cut=False,code=200):
    query=dict(op='paste',root=root,path=path,sourceRoot='Music',sourcePath=source,cut=int(cut))
    result=c.post('/files',query_string=query,headers=headers,json={})
    assert result.status_code==code,(query,result.status_code)
 paste('test','test',root='Music',code=400)
 paste('../test',code=400)
 paste('missing',code=404)
 paste('test')
 assert (destination_root/'test/new.mp3').read_bytes()==b'hello'
 assert (root/'test/new.mp3').read_bytes()==b'hello'
 paste('test/new.mp3','test',cut=True,code=409)
 assert (root/'test/new.mp3').read_bytes()==b'hello'
 (root/'move.txt').write_text('move me')
 paste('move.txt','test',cut=True)
 assert (destination_root/'test/move.txt').read_text()=='move me'
 assert not (root/'move.txt').exists()
 (root/'cross-volume.txt').write_text('cross-volume move')
 rename=Path.rename
 def cross_volume_rename(source,destination):
    if source==root/'cross-volume.txt' and destination.parent==destination_root:
       raise OSError(errno.EXDEV,'test cross-volume rename')
    return rename(source,destination)
 with patch.object(Path,'rename',cross_volume_rename):
    paste('cross-volume.txt',cut=True)
 assert (destination_root/'cross-volume.txt').read_text()=='cross-volume move'
 assert not (root/'cross-volume.txt').exists()
 (root/'cross-volume.txt').write_text('keep the original if publishing fails')
 (destination_root/'cross-volume.txt').unlink()
 def fail_publish(source,destination):
    if source.parent.name.startswith('.paste-') and destination.parent==destination_root:
       raise OSError(errno.EIO,'test failed publication')
    return cross_volume_rename(source,destination)
 with patch.object(Path,'rename',fail_publish), patch.object(app.app.logger,'warning'):
    paste('cross-volume.txt',cut=True,code=500)
 assert (root/'cross-volume.txt').read_text()=='keep the original if publishing fails'
 assert not (destination_root/'cross-volume.txt').exists()
 assert not list(root.glob('.paste-*')) and not list(destination_root.glob('.paste-*'))
 # Check Kodi commands without replacing any real playback on the device.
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
 app.rpc.reset_mock()
 # A large catalog should start with a small queue and load the rest in order.
 tracks=['test/new.mp3','test/last.mp3']*700
 with patch.object(app.threading,'Thread') as worker:
    assert c.post('/control',headers=headers,json=dict(op='play-list',root='Music',tracks=tracks,position=777)).status_code==200
 queue=worker.call_args.kwargs['args'][0]
 assert worker.return_value.start.called
 queued=[entry.kwargs['item'] for entry in app.rpc.call_args_list if entry.args==('Playlist.Add',)]
 assert [item['file'] for batch in queued for item in batch]==[str(root/track) for track in tracks[769:786]]
 assert app.rpc.call_args==call('Player.Open',item=dict(playlistid=0,position=8),options=dict(shuffled=False,repeat='off'))
 def kodi(method,**params):
    if method=='Playlist.GetItems':
       return {'limits':{'total':queue.loaded-queue.offset},'items':[queue.items[queue.offset]]}
    if method=='Player.GetProperties':
       return {'playlistid':0,'position':0}
    if method=='Playlist.Add':
       queued.append(params['item'])
 app.rpc.side_effect=kodi
 with patch.object(app.time,'sleep'):
    app.fill_audio_queue(queue)
 assert len(queued)>1
 assert [item['file'] for batch in queued for item in batch]==[str(root/track) for track in tracks[769:]]
 assert all(len(json.dumps(dict(method='Playlist.Add',params=dict(playlistid=0,item=batch),jsonrpc='2.0',id=1)).encode())<32768
            for batch in queued)
 with patch.object(app.threading,'Thread'):
    assert c.post('/control',headers=headers,json=dict(op='previous',id=0)).status_code==200
 assert app.audio_queue.offset==760
 app.rpc.reset_mock()
 app.fill_audio_queue(queue)
 app.rpc.assert_not_called()
 app.rpc.side_effect=lambda method,**params: [] if method=='Player.GetActivePlayers' else None
 assert c.post('/control',headers=headers,json=dict(op='shuffle',enabled=True)).json=={'playing':False}
 assert json.loads(app.shuffle_file.read_text()) is True
 app.rpc.reset_mock()
 with patch.object(app.threading,'Thread'):
    data=dict(op='play-list',root='Music',tracks=['test/new.mp3','test/last.mp3'],position=1)
    assert c.post('/control',headers=headers,json=data).status_code==200
 assert app.rpc.call_args_list==[
    call('Playlist.Clear',playlistid=0),
    call('Playlist.Add',playlistid=0,item=[dict(file=str(root/'test/last.mp3'))]),
    call('Player.Open',item=dict(playlistid=0,position=0),options=dict(shuffled=True,repeat='all')),
 ]
 assert app.audio_queue.items[1]['file']==str(root/'test/new.mp3')
 app.rpc.reset_mock()
 app.rpc.side_effect=[
    [{'type':'audio','playerid':0}],{'item':{'file':str(root/'test/last.mp3')}},'OK','OK',
 ]
 assert c.post('/control',headers=headers,json=dict(op='shuffle',enabled=False)).json=={'playing':True}
 assert app.rpc.call_args_list[-2:]==[
    call('Player.SetShuffle',playerid=0,shuffle=False),call('Player.SetRepeat',playerid=0,repeat='off'),
 ]
 assert json.loads(app.shuffle_file.read_text()) is False
 app.rpc.side_effect=None
 post('delete','test')
 assert not (root/'test').exists()
 post('restore',id=post('trash')[0][0])
 assert (root/'test/new.mp3').read_bytes()==b'hello'
 (root/'link').symlink_to('/tmp')
 post('list','link',code=403)
 post('list','../',code=400)
 post('delete',code=400)
 print('passed')
