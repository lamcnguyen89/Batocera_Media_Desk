import base64,json,urllib.request,xml.etree.ElementTree as ET
from pathlib import Path
profile=Path('/userdata/system/.kodi/userdata')
def rpc(method,**params):
    s={i.get('id'):i.text for i in ET.parse(profile/'guisettings.xml').iter('setting')}
    token=base64.b64encode((s['services.webserverusername']+':'+s['services.webserverpassword']).encode()).decode()
    req=urllib.request.Request('http://127.0.0.1:8080/jsonrpc',json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params)).encode(),{'Content-Type':'application/json','Authorization':'Basic '+token})
    with urllib.request.urlopen(req,timeout=5) as r:
        data=json.load(r)
    if 'error' in data: raise ValueError(data['error']['message'])
    return data['result']
