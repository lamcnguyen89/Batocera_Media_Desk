"""Exercise audiobook playlists and check the main browser script syntax."""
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
 keys=['Book/Chapter 03.mp3','Book/Chapter 01.mp3','Book/Chapter 02.mp3']
 for key in ('Music','Audiobooks'):
    app.roots[key]=Path(tmp)/key
    app.roots[key].mkdir()
 for key in keys:
    chapter=app.roots['Audiobooks']/key
    chapter.parent.mkdir(exist_ok=True)
    chapter.touch()
 a=Flask('books')
 app.songs.register(a,app.path,app.name,Path(tmp),app.audio)
 c=a.test_client()
 url='/songs?root=Audiobooks'
 data=dict(root='Audiobooks',title='Chapters',tracks=keys)
 result=c.post('/playlists',json=data)
 assert result.status_code==200
 assert result.json=={'source':'Audiobooks/Chapters.m3u8'}
 assert (app.roots['Audiobooks']/'Chapters.m3u8').is_file()
 assert c.post('/playlists',json=data).status_code==409
 assert c.post('/playlists',json=dict(data,root='Music',title='Other')).status_code==400
 assert c.post('/playlists',json=dict(data,root='ROMs')).status_code==400
 assert c.get(url).json['lists'][0]['tracks']==keys
 assert (app.songs.CONFIG_DIR/'book-tags.json').is_file()
 assert not any(l['title']=='Chapters' for l in c.get('/songs').json['lists'])
 print('Books passed')
# Use Batocera's JavaScriptCore library for a syntax check without starting a browser.
from ctypes import *
lib=CDLL('libjavascriptcoregtk-4.1.so')
p=c_void_p
lib.JSGlobalContextCreate.restype=p
lib.JSStringCreateWithUTF8CString.restype=p
lib.JSCheckScriptSyntax.argtypes=[p,p,p,c_int,p]
lib.JSCheckScriptSyntax.restype=c_bool
js=(Path(app.app.root_path) / 'index.html').read_bytes().split(b'<script>')[1].split(b'</script>')[0]
assert lib.JSCheckScriptSyntax(lib.JSGlobalContextCreate(None),lib.JSStringCreateWithUTF8CString(js),None,1,None)
print('Syntax OK')
