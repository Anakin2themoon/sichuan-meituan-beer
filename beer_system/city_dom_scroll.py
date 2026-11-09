"""Optional scroll positioning on an already exposed, local city-picker WebView.

Never selects a city, changes business state, or reads account/page data. Native
click and native city/POI readbacks remain mandatory after the scroll.
"""
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from .device_gate import assert_device_allowed


def local_debug_target(url,port):
    try:
        parsed=urllib.parse.urlsplit(url)
        return (parsed.scheme=='ws' and parsed.hostname in {'localhost','127.0.0.1'} and
                parsed.port==port and parsed.path.startswith('/devtools/page/'))
    except ValueError:return False


def try_scroll_city(udid,package,city_name):
    """Called only while the native picker owns the device lock; fails closed."""
    if package!='com.sankuai.meituan' or not re.fullmatch(r'emulator-\d+',udid):return False
    if not isinstance(city_name,str) or not 1<=len(city_name)<=100 or any(ord(c)<32 for c in city_name):return False
    assert_device_allowed(udid)
    port=None;connections=[]
    def adb(args):
        return subprocess.check_output(['adb','-s',udid,*args],text=True,encoding='utf-8',errors='replace',timeout=8).strip()
    def evaluate(connection,expression,request_id):
        connection.send(json.dumps({'id':request_id,'method':'Runtime.evaluate',
            'params':{'expression':expression,'returnByValue':True}}))
        for _ in range(8):
            response=json.loads(connection.recv())
            if response.get('id')==request_id:
                value=response.get('result',{}).get('result',{}).get('value')
                return json.loads(value) if isinstance(value,str) else None
        return None
    try:
        import websocket
        pids=adb(['shell','pidof',package]).split()
        if len(pids)!=1 or not pids[0].isdigit():return False
        socket='webview_devtools_remote_'+pids[0]
        if not re.search(r'@?'+re.escape(socket)+r'\b',adb(['shell','cat','/proc/net/unix'])):return False
        number=adb(['forward','tcp:0','localabstract:'+socket])
        if not number.isdecimal() or not 1<=int(number)<=65535:return False
        port=int(number)
        targets=json.load(urllib.request.urlopen('http://127.0.0.1:'+str(port)+'/json/list',timeout=4))
        name=json.dumps(city_name,ensure_ascii=False)
        predicate=("document.body&&document.body.innerText.includes('当前定位城市')&&"
            "e&&e.textContent.trim()==="+name+"&&e.getBoundingClientRect().width>0")
        probe="JSON.stringify((()=>{const e=document.getElementById("+name+");return {candidate:!!("+predicate+")}})())"
        candidates=[]
        for target in targets[:12]:
            url=target.get('webSocketDebuggerUrl','')
            if not local_debug_target(url,port):continue
            try:
                connection=websocket.create_connection(url,timeout=2)
                connections.append(connection)
                result=evaluate(connection,probe,1)
                if result and result.get('candidate'):candidates.append(connection)
            except Exception:continue
        if len(candidates)!=1:return False
        assert_device_allowed(udid)
        scroll=("JSON.stringify((()=>{const e=document.getElementById("+name+");if(!("+predicate+
            "))return {scrolled:false};e.scrollIntoView({block:'center',inline:'nearest'});"
            "const r=e.getBoundingClientRect();return {scrolled:r.top>=0&&r.bottom<=innerHeight}})())")
        result=evaluate(candidates[0],scroll,2)
        return bool(result and result.get('scrolled'))
    except Exception:return False
    finally:
        for connection in connections:
            try:connection.close()
            except Exception:pass
        if port is not None:
            subprocess.run(['adb','-s',udid,'forward','--remove','tcp:'+str(port)],
                capture_output=True,timeout=5)
