"""Music and audiobook metadata, M3U playlists and catalog preferences."""
import json,os,tempfile,threading
from pathlib import Path
import mutagen
from flask import request,abort
from . import CONFIG_DIR,catalog

SORT_FILE=CONFIG_DIR/'song-sorting.json'
SORT_FIELDS=('name','artist','album')
DEFAULT_SORT={'Music':[['name','asc']],'Audiobooks':[]}
sort_lock=threading.Lock()

def read_sorts():
    """Read per-library column preferences, falling back to defaults if the file is missing or malformed."""
    try:
        data=json.loads(SORT_FILE.read_text(encoding='utf-8'))
    except (FileNotFoundError,ValueError):
        return {}
    return data if isinstance(data,dict) else {}

def valid_sort(order):
    """Check that sort columns are recognized, unique and paired with valid directions."""
    return (isinstance(order,list) and len(order)<=len(SORT_FIELDS)
            and all(isinstance(item,list) and len(item)==2 and item[0] in SORT_FIELDS
                    and item[1] in ('asc','desc') for item in order)
            and len({field for field,_ in order})==len(order))

def section(key):
    """Limit the songs and playlist routes to the two supported audio libraries."""
    if key not in ('Music','Audiobooks'):abort(400)
    return key

def tags(p):
    """Read title, artist and album in display-column order with a filename fallback."""
    try:
        data=mutagen.File(p,easy=True) or {}
        def field(k):
            return ' / '.join(str(x).strip() for x in data.get(k,[]) if str(x).strip())
        return [field('title') or p.stem,field('artist') or field('albumartist'),field('album')]
    except Exception:
        return [p.stem,'','']

def scan(root,folder,audio,key='Music'):
    """Scan the library and load M3U playlists from both the media root and Kodi's music playlist folder.

    Reuse tags when file size and modification time match. Playlist entries refer to indexed relative paths.
    """
    cache=CONFIG_DIR/('tags.json' if key=='Music' else 'book-tags.json')
    with catalog.lock:
        try: old=json.loads(cache.read_text())
        except (OSError,ValueError):old={}
        songs={}
        sources=[]
        for start,base in [('Kodi',folder),(key,root)]:
            if base.is_symlink():continue
            for parent,dirs,files in catalog.walk(base):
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
            cache.parent.mkdir(mode=0o700,exist_ok=True)
            tmp=cache.with_suffix('.tmp')
            tmp.write_text(json.dumps(songs))
            tmp.replace(cache)
        # Keep playlist order and repeated tracks while resolving entries to this library.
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
    """Mount the audio catalog and playlist routes with the app's shared path validation."""
    folder=profile/'playlists/music'
    @app.get('/songs')
    def song_catalog():
        """Combine the stored catalog snapshot with the latest sort preference."""
        key=section(request.args.get('root','Music'))
        root=path(key)
        order=read_sorts().get(key)
        result=catalog.read(key, 'songs', root, folder, lambda: scan(root,folder,audio,key),
                            refresh=request.args.get('refresh')=='1')
        return dict(result,sort=order if valid_sort(order) else DEFAULT_SORT[key])

    @app.post('/songs/sort')
    def save_sort():
        """Validate and atomically replace the per-library sort settings."""
        if not request.content_length or request.content_length>1024:abort(413)
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or not valid_sort(data.get('sort')):abort(400)
        key=section(data.get('root','Music'))
        with sort_lock:
            saved=read_sorts()
            saved[key]=data['sort']
            SORT_FILE.parent.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=SORT_FILE.parent,
                                             prefix='.song-sorting-',delete=False) as f:
                tmp=Path(f.name)
                try:
                    json.dump(saved,f,indent=2)
                    f.write('\n')
                    f.flush()
                    tmp.replace(SORT_FILE)
                finally:
                    tmp.unlink(missing_ok=True)
        return {}

    @app.post('/playlists')
    def create_playlist():
        """Write a new M3U8 in the selected library and invalidate its cached catalog.

        Link the completed temporary file into place so duplicate names cannot overwrite an existing playlist.
        """
        if not request.content_length or request.content_length>4000000:abort(413)
        data=request.json
        if not isinstance(data,dict) or not isinstance(data.get('title'),str):abort(400)
        key=section(data.get('root','Music'))
        title=name(data['title'].strip())
        filename=name(title+'.m3u8')
        root=path(key)
        tracks=data.get('tracks')
        if not isinstance(tracks,list) or not tracks:abort(400)
        lines=['#EXTM3U']
        for track in tracks:
            if not isinstance(track,str) or not track or len(track.splitlines())!=1:abort(400)
            p=path(key,track)
            if not p.is_file() or p.suffix.lower() not in audio:abort(400)
            lines.append(str(p))
        with catalog.lock:
            if any(x.stem.casefold()==title.casefold() for x in root.iterdir() if x.suffix.lower() in ('.m3u','.m3u8')):abort(409)
            catalog.invalidate(key)
            try:
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=root,prefix='.playlist-') as f:
                    f.write('\n'.join(lines)+'\n')
                    f.flush()
                    os.link(f.name,root/filename)
            except FileExistsError:abort(409)
        return dict(source=key+'/'+filename)
