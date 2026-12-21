"""Client for the Kodi web server configured on the Batocera device."""
import base64,json,urllib.request,xml.etree.ElementTree as ET
from . import settings
profile=settings.path('KODI_PROFILE_DIR','/userdata/system/.kodi/userdata')
rpc_url=settings.get('KODI_RPC_URL','http://127.0.0.1:8080/jsonrpc')

def playlist_batches(items):
    """Split Kodi playlist items by serialized request size while keeping their original order."""
    # Leave room for the JSON-RPC envelope in a 32 KiB Kodi request.
    budget=30*1024
    batch=[]
    size=0
    for item in items:
        item_size=len(json.dumps(item))+2
        if batch and size+item_size>budget:
            yield batch
            batch=[]
            size=0
        batch.append(item)
        size+=item_size
    if batch:
        yield batch

def rpc(method,**params):
    """Send one authenticated JSON-RPC request to Kodi and return its result.

    Read Kodi's web-server credentials from its profile and report remote errors to the caller.
    """
    s={i.get('id'):i.text for i in ET.parse(profile/'guisettings.xml').iter('setting')}
    token=base64.b64encode((s['services.webserverusername']+':'+s['services.webserverpassword']).encode()).decode()
    req=urllib.request.Request(rpc_url,json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params)).encode(),{'Content-Type':'application/json','Authorization':'Basic '+token})
    with urllib.request.urlopen(req,timeout=5) as r:
        data=json.load(r)
    if 'error' in data: raise ValueError(data['error']['message'])
    return data['result']
