"""单用户回环工作台。只在明确提交时导入或运行一次分析。"""
import contextlib
import json
import mimetypes
import os
import secrets
import sqlite3
import struct
import subprocess
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qsl
from relay import ROOT,analysis,runner
from relay.service import workbench,overview
from relay.service.views import materials,evidence
from relay.sources.importer import unpack,describe,ingest,MAX_UPLOAD
from relay.sources.demo import example
from relay.sources import watch
from relay.store import (BASE,PORT,URL,init,home,project,active,atomic,digest,db,setting,
                         transaction,get,put,rows,stamp,now,valid,dump)

lock=threading.RLock()
nonce=secrets.token_urlsafe(32)
cache={}
busy=set()


def token():
    return digest(nonce,home().name)


def projects():
    result=[]
    for path in BASE.iterdir():
        if valid(path.name) and path.name!='start' and (path/'relay.sqlite3').is_file():
            with project(path.name):
                b=setting('binding',{})
                if b:
                    with contextlib.closing(db()) as c:
                        first,last=c.execute('select min(ts),max(ts) from messages').fetchone()
                    result.append(dict(dates=(stamp(first)[:10]+' 至 '+stamp(last)[:10]) if first else '',key=path.name,label=setting('label')+('（内置）' if path.name=='demo' else ''),group=b['username'],me=b['account']))
    return result


def details():
    with contextlib.closing(db()) as c:
        a,b=c.execute('select min(ts),max(ts) from messages').fetchone()
        first=c.execute('select min(ts) from messages where analyzed=0').fetchone()[0]
    return dict(key=home().name,first=stamp(a)[:10] if a else '',pending=stamp(first)[:10] if first else '',
                last=stamp(b)[:10] if b else '',folder=str(home()/'微信会话导出'),runner=runner.status(),
                busy=bool(busy),catalog=projects())


def parts(raw):
    if len(raw)<4:
        raise ValueError('文件数据不完整')
    n=struct.unpack('>I',raw[:4])[0]
    if n>1024*1024:
        raise ValueError('附件清单过长')
    sizes=json.loads(raw[4:4+n].decode())
    i=4+n
    items=[]
    for name,size in sizes:
        if not isinstance(name,str) or type(size)!=int or size<0 or i+size>len(raw):
            raise ValueError('文件长度无效')
        items.append((name,raw[i:i+size]))
        i+=size
    if i!=len(raw):
        raise ValueError('请重新选择文件')
    return items


def finish(key,rid,job):
    with project(key):
        try:
            job_result=job()
            stage,note=job_result or ('整理完成','已处理本次范围。可在待办和工作线核对')
        except subprocess.TimeoutExpired:
            stage,note='处理超时','未完成的内容保留，请检查连接再试'
        except (json.JSONDecodeError,UnicodeError,KeyError,TypeError,OverflowError):
            stage,note='等待重试','模型输出格式有误，请重试。已完成的步骤保留'
        except (ValueError,RuntimeError) as exc:
            stage,note='等待重试',str(exc)[:180]
        except Exception:
            stage,note='等待重试','检查本机目录、磁盘空间和 DSH 配置后重试'
        with lock:
            try:
                with transaction() as c:
                    c.execute('update runs set stage=?,note=?,ended=? where id=?',(stage,note,now(),rid))
            finally:
                busy.discard(key)


def background(stage,job):
    key=home().name
    with transaction() as c:
        rid=c.execute("insert into runs(started,stage,note) values(?,?,?)",(now(),stage,'正在处理本次请求')).lastrowid
    busy.add(key)
    threading.Thread(target=finish,args=(key,rid,job),daemon=True).start()
    return {'ok':True}


def post(path,raw):
    if path=='cancel':
        cache.clear()
        return {}
    if path=='pause' and home().name in busy:
        with transaction() as c:
            put(c,'paused',True)
        return {'ok':True}
    if busy:
        raise ValueError('正在整理，完成后可继续操作')
    if path in ('demo','reset-demo'):
        example(path=='reset-demo')
        cache.clear()
        return dict(key='demo2')
    if path=='preview':
        pack=unpack(parts(raw))
        cache.clear()
        code=secrets.token_urlsafe(16)
        cache[code]=(time.monotonic(),pack)
        timeout=threading.Timer(600,lambda:cache.pop(code,None))
        timeout.daemon=True
        timeout.start()
        groups=describe(pack)
        for item in groups:
            entries=pack[0][item['id']]['items']
            item['missing']=sum(1 for m in entries for ref in m['paths'] if not ref or ref.casefold() not in pack[1] and (pack[2]+'/'+ref).casefold() not in pack[1])
        return dict(code=code,groups=groups,folder=str(BASE))
    if path=='project-key':
        from relay.memory.credentials import save_key
        if not setting('enabled',False):
            raise ValueError('请先导入项目')
        save_key(raw.decode().strip())
        with transaction() as c:
            put(c,'memory_enabled',True)
        return {'ok':True}
    obj=json.loads(raw.decode())
    if not isinstance(obj,dict):
        raise ValueError('请核对提交内容')
    if path=='import':
        t,pack=cache.get(obj['code'],(0,None))
        if not pack or time.monotonic()-t>600:
            raise ValueError('预览已过期，请重新选择文件')
        result=ingest(pack,obj)
        cache.clear()
        return result
    if path=='switch':
        if obj['key'] not in [p['key'] for p in projects()]:
            raise ValueError('请重新选择项目')
        atomic(BASE/'active',obj['key'])
        cache.clear()
        return dict(key=obj['key'])
    if not setting('enabled',False):
        raise ValueError('请先打开示例或导入群聊')
    if path=='watch':
        return watch.configure(obj['path'].strip())
    if path=='scope':
        result=analysis.preview(obj['first'],obj['last'],obj.get('options'))
        result['consent']=digest(token(),result['fingerprint'])
        return result
    if path=='analyze':
        scope=analysis.preview(obj['first'],obj['last'],obj.get('options'))
        if obj['consent']!=digest(token(),scope['fingerprint']):
            raise ValueError('内容已更新，请重新确认分析范围')
        runner.preflight(scope['options']['model'])
        with transaction() as c:
            put(c,'paused',False)
        return background('准备分析',lambda:analysis.analyze(scope))
    if path=='action':
        a=workbench.Action(**obj)
        if a.op in ('pauseMemory','resumeMemory'):
            with transaction() as c:
                put(c,'memory_enabled',a.op=='resumeMemory')
            return {'ok':True}
        if a.op=='flush':
            from relay.memory import enabled,flush
            if not enabled():
                raise ValueError('请先配置并启用项目记忆')
            def sync():
                flush()
                with contextlib.closing(db()) as c:
                    counts=dict(c.execute('select state,count(*) from outbox group by state'))
                return ('记忆状态已更新','，'.join(f'{k} {v} 项' for k,v in counts.items()) or '没有需要同步的工作事件')
            return background('同步项目记忆',sync)
        return workbench.save(a) or {'ok':True}
    raise ValueError('未知操作')


def read(path,q):
    if path=='watch':
        with lock:
            return watch.poll()
    if path=='models':
        return runner.models()
    if path=='media':
        return analysis.select(q['first'],q['last'],dict(types=[],individual=[]))[-1]
    if path=='current':
        return dict(key=home().name)
    if path=='state':
        with lock:
            if active()!=home().name:
                raise ValueError('当前项目已切换，请刷新页面')
            return {**workbench.state(False),'local':details(),'token':token()}
    if path=='overview':
        return {**overview.query(days=int(q.get('days',7)),as_of=q.get('as_of',''),node=q.get('node',''),
                                 task=int(q.get('task',0)),revision=q.get('revision','')),'token':token()}
    if path=='materials':
        return materials()
    if path=='review':
        return workbench.review_context(int(q['ids']))
    if path=='evidence':
        return evidence([int(i) for i in q['ids'].split(',') if i.isdigit() and len(i)<12][:400],True)
    if path=='runs':
        with contextlib.closing(db()) as c:
            return rows(c,'select * from runs order by id desc limit 20')
    if path=='messages':
        with contextlib.closing(db()) as c:
            page=max(0,int(q.get('page',0)))
            items=rows(c,'select id,ts,name,body,state from messages order by ts desc,id desc limit 40 offset ?',page*40)
            for r in items:
                r['time']=stamp(r.pop('ts'))
            return items
    raise ValueError('地址无效')


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,obj,status=200,mime='application/json'):
        body=obj if isinstance(obj,bytes) else dump(obj).encode()
        self.send_response(status)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type',mime)
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def handle_local(self):
        u=urlsplit(self.path)
        h=self.headers
        if (h.get('Host')!=URL.split('//')[1] or h.get('Origin',URL)!=URL or
                h.get('Sec-Fetch-Site')=='cross-site' and u.path.startswith('/api/')):
            return self.send({},403)
        if u.path=='/api/health':
            return self.send(dict(app='memflow-wechat',version='2.0.0-rc.2',instance=digest(str(BASE),str(ROOT))))
        if u.path in ('/','/app.js','/overview.js','/import.js','/style.css','/import.css','/mark.svg',
                      '/replay.html','/replay.js','/replay.css'):
            f=ROOT/'web'/(u.path[1:] or 'index.html')
            mime={'.js':'text/javascript','.css':'text/css','.html':'text/html','.svg':'image/svg+xml'}
            return self.send(f.read_bytes(),mime=mime[f.suffix]+'; charset=utf-8')
        if not u.path.startswith('/api/'):
            return self.send({},404)
        path=u.path[5:]
        if self.command=='POST':
            if h.get('Origin')!=URL or h.get('X-Memflow')!=token():
                return self.send({'detail':'当前项目已切换，请刷新页面'},403)
            n=int(h.get('Content-Length',-1))
            if n<0 or n>(MAX_UPLOAD+1024**2 if path=='preview' else 65536):
                return self.send({'detail':'文件过大，请按日期分批导出'},413)
            raw=self.rfile.read(n)
            with lock:
                if active()!=home().name:
                    raise ValueError('当前项目已切换，请刷新页面')
                if path=='stop':
                    if busy:
                        raise ValueError('正在处理，请完成后退出')
                    self.send({'ok':True})
                    self.wfile.flush()
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                    return
                result=post(path,raw)
        elif path.startswith('image/'):
            if h.get('Sec-Fetch-Site')!='same-origin':
                return self.send({},403)
            f=workbench.image_path(int(path.split('/')[-1]))
            return self.send(f.read_bytes(),mime=mimetypes.guess_type(f.name)[0] or 'application/octet-stream')
        else:
            if h.get('X-Project',home().name)!=home().name:
                raise ValueError('其他窗口已切换项目，请刷新')
            result=read(path,dict(parse_qsl(u.query)))
        return self.send(result)

    def do_GET(self):
        with project(active()):
            try:
                self.handle_local()
            except (BrokenPipeError,ConnectionResetError):
                pass
            except (zipfile.BadZipFile,UnicodeError,json.JSONDecodeError,NotImplementedError,RecursionError):
                self.send({'detail':'请检查 ZIP 完整性和 JSON 编码。使用 UTF-8 格式'},400)
            except (ValueError,RuntimeError) as exc:
                self.send({'detail':str(exc)[:200]},409)
            except (KeyError,TypeError,IndexError,OverflowError,AttributeError):
                self.send({'detail':'字段或日期无效，请核对示例格式'},400)
            except (OSError,sqlite3.Error,subprocess.TimeoutExpired):
                self.send({'detail':'请检查磁盘空间、文件占用及 DSH 安装状态。可重新操作'},500)
            except Exception:
                self.send({'detail':'本次操作失败。请检查文件格式和程序版本'},500)

    do_POST=do_GET


def serve():
    with ThreadingHTTPServer(('127.0.0.1',PORT),Handler) as server:
        BASE.mkdir(exist_ok=True,parents=True)
        for key in {active(),'start',*[x.name for x in BASE.iterdir() if valid(x.name) and (x/'relay.sqlite3').exists()]}:
            with project(key):
                init()
                with transaction() as c:
                    c.execute("update runs set ended=?,stage='上次处理中断',note='请核对进度，重新确认剩余范围' where ended is null",(now(),))
        server.serve_forever()


if __name__=='__main__':
    serve()
