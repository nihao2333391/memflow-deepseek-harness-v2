"""独立的项目凭据，所有发送均从已生效事件构造。"""
import json
import os
import urllib.request as http
from urllib.parse import quote
class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

from relay.store import check, setting, now, dump, digest, put, transaction, rows
from relay.privacy import clean, people
from relay.memory.credentials import local_key


def secret():
    return local_key().strip()


def enabled():
    return bool(secret()) and setting('memory_enabled',False)


def call(route,payload=None):
    check()
    if not enabled():
        raise RuntimeError('项目记忆未启用')
    b=setting('binding')
    if not b:
        raise RuntimeError('未绑定')
    if payload is not None:
        payload={**payload,'user_id':'mfwechat-'+digest(b['account'],b['username'])}
    request=http.Request('https://platform.memoraxai.com/v1/memories/'+route,
        data=dump(payload).encode() if payload is not None else None,
        headers={'Authorization':'Token '+secret(),'Content-Type':'application/json'})
    with http.build_opener(NoRedirect).open(request,timeout=50) as response:
        res=json.load(response)
        return res.get('data',res)


def search(query):
    if not query or not enabled():
        return ''
    with transaction() as c:
        q=clean(query,people(c))[:160]
    try:
        result=call('search',dict(query=q,mode='fast',output_mode='summary',top_k=4))
        hits=result.get('data',result.get('memories',result.get('results',[]))) if isinstance(result,dict) else result
        b=setting('binding')
        subject='mfwechat-'+digest(b['account'],b['username'])
        with transaction() as c:
            obsolete={str(x[0]) for x in c.execute("select event from outbox where state='已失效'")}
            aliases=people(c)
        valid=[]
        import re
        for item in hits:
            if not isinstance(item,dict) or item.get('user_id')!=subject:
                continue
            body=clean(item.get('memory',''),aliases)
            if not body or obsolete.intersection(re.findall(r'事件\s*(\d+)',body)):
                continue
            if obsolete and not re.search(r'事件\s*\d+',body):
                continue
            valid.append(body[:800])
        return dump(valid) if valid else ''
    except Exception:
        return ''


def enqueue(c,eid):
    event=c.execute('select e.*,t.title from events e join tasks t on t.id=e.task where e.id=?',(eid,)).fetchone()
    if event['decision'] not in ('已记录','已确认'):
        return
    text=f"工作{event['task']} {event['title']} · 事件{eid} · 版本{event['revision']} · {event['kind']} · {event['fact']} · 依据 {event['refs']}"
    c.execute("insert or ignore into outbox(event,content,state,changed) values(?,?,'排队中',?)",
              (eid,clean(text,people(c)),now()))


def flush(limit=15,after=0):
    if not enabled():
        return
    with transaction() as c:
        batch=rows(c,"select * from outbox where event>? and state in ('排队中','已受理') order by state='已受理',changed,event limit ?",after,limit)
    for m in batch:
        check()
        if not enabled():
            return
        ticket=m['ticket']
        note=''
        with transaction() as c:
            changed=c.execute("""update outbox set state='需核验',changed=? where event=? and state=?""",
                              (now(),m['event'],m['state'])).rowcount
            if not changed:
                continue
        try:
            if ticket:
                data=call('add/status/'+quote(ticket,safe=''))
                state={'success':'处理成功','failed':'写入失败'}.get(data.get('status'),'已受理')
            else:
                data=call('add',dict(content_type='work',async_mode=True,mode='default',
                          session_id='memflow-event-'+str(m['event']),
                          messages=[{'role':'user','content':m['content']}]))
                ticket=data.get('task_id','')
                state='已受理' if ticket else '需核验'
        except Exception as exc:
            state='已受理' if ticket else '需核验'
            note=type(exc).__name__
        with transaction() as c:
            c.execute("""update outbox set state=?,ticket=?,note=?,changed=?
                         where event=? and state='需核验'""",(state,ticket,note,now(),m['event']))
        if state=='需核验':
            break
