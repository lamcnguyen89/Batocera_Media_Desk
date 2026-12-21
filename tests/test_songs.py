"""Exercise audio catalog sorting and M3U playlist persistence with temporary libraries."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web import app

import tempfile
from contextlib import chdir
from flask import Flask
with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
 app.catalog.DB=Path(tmp)/'db'/'media-library.db'
 app.songs.CONFIG_DIR=Path(tmp)/'config'
 app.songs.SORT_FILE=app.songs.CONFIG_DIR/'song-sorting.json'
 for key in ('Music','Audiobooks'):
    app.roots[key]=Path(tmp)/key
    app.roots[key].mkdir()
    (app.roots[key]/'Track.mp3').touch()
 folder=Path(tmp)/'playlists/music'
 folder.mkdir(parents=True)
 legacy=folder/'Existing.m3u8'
 legacy.write_text('#EXTM3U\n'+str(app.roots['Music']/'Track.mp3')+'\n',encoding='utf8')
 a=Flask('tests')
 app.songs.register(a,app.path,app.name,Path(tmp),app.audio)
 c=a.test_client()
 r=c.get('/songs').json
 assert r['lists']==[{'title':'Existing','source':'Kodi/Existing.m3u8','tracks':['Track.mp3']}]
 assert (app.songs.CONFIG_DIR/'tags.json').is_file()
 assert r['sort']==[['name','asc']]
 order=[['artist','desc'],['name','asc']]
 assert c.post('/songs/sort',json={'sort':order}).status_code==200
 assert c.post('/songs/sort',json={'root':'Audiobooks','sort':[['album','asc']]}).status_code==200
 assert c.post('/songs/sort',json={'sort':[['artist','asc'],['artist','desc']]}).status_code==400
 restarted=Flask('restarted')
 app.songs.register(restarted,app.path,app.name,Path(tmp),app.audio)
 reopened=restarted.test_client()
 assert reopened.get('/songs').json['sort']==order
 assert reopened.get('/songs?root=Audiobooks').json['sort']==[['album','asc']]
 keys=list(r['songs'])[:3][::-1]
 data=dict(title='Road Trip',tracks=keys)
 result=c.post('/playlists',json=data)
 assert result.status_code==200
 assert result.json=={'source':'Music/Road Trip.m3u8'}
 assert (app.roots['Music']/'Road Trip.m3u8').is_file()
 assert not (folder/'Road Trip.m3u8').exists()
 assert c.post('/playlists',json=data).status_code==409
 assert c.post('/playlists',json=dict(data,root='Audiobooks')).status_code==200
 assert c.post('/playlists',json=dict(title='../invalid',tracks=keys)).status_code==400
 assert c.post('/playlists',json=dict(title='invalid',tracks=['../foo.mp3'])).status_code==400
 assert next(x for x in c.get('/songs').json['lists'] if x['title']=='Road Trip')['tracks']==keys
 print('Round trip passed')
