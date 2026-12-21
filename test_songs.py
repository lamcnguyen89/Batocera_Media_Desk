import app,tempfile
from flask import Flask
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
 a=Flask('tests')
 app.songs.register(a,app.path,app.name,Path(tmp),app.audio)
 c=a.test_client()
 r=c.get('/songs').json
 keys=list(r['songs'])[:3][::-1]
 data=dict(title='Road Trip',tracks=keys)
 assert c.post('/playlists',json=data).status_code==200
 assert c.post('/playlists',json=data).status_code==409
 assert c.post('/playlists',json=dict(title='../invalid',tracks=keys)).status_code==400
 assert c.post('/playlists',json=dict(title='invalid',tracks=['../foo.mp3'])).status_code==400
 assert next(x for x in c.get('/songs').json['lists'] if x['title']=='Road Trip')['tracks']==keys
 print('Round trip passed')
