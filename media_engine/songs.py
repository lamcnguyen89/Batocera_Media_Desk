import json,os,threading
from pathlib import Path
import mutagen
from flask import request,abort

scan_lock=threading.Lock()
def section(key):
    if key not in ('Music','Audiobooks'):abort(400)
    return key

def tags(p):
    try:
        data=mutagen.File(p,easy=True) or {}
        def field(k):
            return ' / '.join(str(x).strip() for x in data.get(k,[]) if str(x).strip())
        return [field('title') or p.stem,field('artist') or field('albumartist'),field('album')]
    except Exception:
        return [p.stem,'','']

def scan(root,folder,audio,key='Music'):
    cache=Path('tags.json' if key=='Music' else 'book-tags.json')
    with scan_lock:
        try: old=json.loads(cache.read_text())
        except (OSError,ValueError):old={}
        songs={}
        sources=[]
        for start,base in [('Kodi',folder),(key,root)]:
            if base.is_symlink():continue
            for parent,dirs,files in os.walk(base):
                dirs[:]=sorted(d for d in dirs if not d.startswith('.'))
                for f in sorted(files):
                    p=Path(parent)/f
                    if f.startswith('.') or p.is_symlink() or not p.is_file():continue
                    ext=p.suffix.lower()
                    if ext in ('.m3u','.m3u8'):
                        sources.append((start,base,p))
                    if start!=key or ext not in audio:continue
                    rel=str(p.relative_to(root))
                    try:st=p.stat()
                    except OSError:continue
                    stamp=[st.st_mtime_ns,st.st_size]
                    songs[rel]=old[rel] if old.get(rel,[None])[0]==stamp else [stamp,tags(p)]
        if songs!=old:
            tmp=cache.with_suffix('.tmp')
            tmp.write_text(json.dumps(songs))
            tmp.replace(cache)
        lists=[]
        for start,base,p in sources:
            try:
                if p.stat().st_size>16000000:continue
                lines=p.read_text(encoding='utf-8-sig',errors='replace').splitlines()
            except OSError:continue
            tracks=[]
            entries=0
            for line in lines:
                if not line or line.startswith('#'):continue
                entries+=1
                target=Path(os.path.normpath(p.parent/line.replace(chr(92),'/')))
                if target.is_relative_to(root):
                    rel=str(target.relative_to(root))
                    if rel in songs:tracks.append(rel)
            if tracks or not entries:
                lists.append(dict(title=p.stem,source=start+'/'+str(p.relative_to(base)),tracks=tracks))
        return dict(songs={k:v[1] for k,v in songs.items()},lists=lists)

def register(app,path,name,profile,audio):
    folder=profile/'playlists/music'
    @app.get('/songs')
    def catalog():
        key=section(request.args.get('root','Music'))
        return scan(path(key),folder,audio,key)

    @app.post('/playlists')
    def create_playlist():
        if not request.content_length or request.content_length>4000000:abort(413)
        data=request.json
        if not isinstance(data,dict) or not isinstance(data.get('title'),str):abort(400)
        key=section(data.get('root','Music'))
        title=name(data['title'].strip())
        filename=name(title+'.m3u8')
        tracks=data.get('tracks')
        if not isinstance(tracks,list) or not tracks:abort(400)
        lines=['#EXTM3U']
        for track in tracks:
            if not isinstance(track,str) or not track or len(track.splitlines())!=1:abort(400)
            p=path(key,track)
            if not p.is_file() or p.suffix.lower() not in audio:abort(400)
            lines.append(str(p))
        with scan_lock:
            if folder.resolve()!=folder:abort(403)
            folder.mkdir(parents=True,exist_ok=True)
            if any(x.stem.casefold()==title.casefold() for x in folder.iterdir() if x.suffix.lower() in ('.m3u','.m3u8')):abort(409)
            try:
                with (folder/filename).open('x',encoding='utf8') as f:
                    f.write('\n'.join(lines)+'\n')
            except FileExistsError:abort(409)
        return dict(source='Kodi/'+filename)
