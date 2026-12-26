import contextlib
import json
import re
from relay.store import db, group, URL, binding,digest,get,rows,stamp
from relay.privacy import people,clean
from relay.memory import secret
from relay.store.overview import access, permitted, allowed_summary


def display(text,names):
    for alias,label in names.items():
        text=text.replace(alias,label)
    return text


def snapshot(local=False):
    with contextlib.closing(db()) as c:
        c.execute('begin')
        rules=access(c)
        aliases=people(c)
        names={t:n for t,n in aliases.values() if t!='我'} if local else {}
        ts=c.execute('select max(ts) from messages').fetchone()[0]
        latest=rows(c,'select * from runs order by id desc limit 1')
        totals=dict(c.execute("""select count(*) total, coalesce(sum(analyzed),0) analyzed,
              count(case when state in ('待补','转写受限','提取受限') then 1 end) gaps,
              count(case when path<>'' then 1 end) attachments,
              count(case when state in ('待授权转写','图片待核') then 1 end) media
              from messages""").fetchone())
        stats={**totals,'project':group(),'url':URL,'latest':stamp(ts) if ts else '',
               'access_revision':digest(rules),
               'checked':get(c,'checked'),'source':get(c,'source'),'paused':get(c,'paused',False),
               'schedule':get(c,'schedule',0),'enabled':get(c,'enabled',False),
               'last_analysis':get(c,'last_analysis'),'bound':bool(binding(c)),
               'revision':get(c,'revision',0),'run':latest[0] if latest else {},
               'memory_configured':bool(secret()),'memory_enabled':get(c,'memory_enabled',False),
               'memory':dict(c.execute('select state,count(*) from outbox group by state'))}
        tasks=rows(c,'select * from tasks order by updated desc,id desc')
        evs=rows(c,"""select e.*, coalesce(o.state,'') memory from events e
                       left join outbox o on o.event=e.id order by e.id desc""")
        groups={t['id']:t for t in tasks}
        for t in tasks:
            t.update(events=[],pending=0,participants=set(),feedback=set())
            t['url']=URL+'/#task/'+str(t['id'])
            for k in ['summary','action','title','owner','area','due']:
                t[k]=display(t[k],names) if local else clean(t[k],aliases)
        for e in evs:
            for k in ('actors','proposal','refs'):
                e[k]=json.loads(e[k])
            t=groups[e['task']]
            if e['decision'] not in ('已排除','已更正'):
                if e['decision']=='待确认':
                    t['pending']+=1
                t['participants'].update(e['actors'])
                if e['kind']=='反馈':
                    t['feedback'].update(e['actors'])
            e['actors']=[display(k,names) for k in e['actors']]
            for k in ('fact','recall'):
                e[k]=display(e[k],names) if local else clean(e[k],aliases)
            e['proposal']={k:display(v,names) for k,v in e['proposal'].items()}
            t['events'].append(e)
        by_id={r['id']:r for r in c.execute("select id,uid,actor,reply,body from messages")}
        parent={m['uid'][1:]:m for m in by_id.values() if m['uid'].startswith('s')}
        for t in tasks:
            # 只数明确的引用接龙及被引用的首条自报，排除赞赏和汇总。
            valid=[e for e in t['events'] if e['decision'] not in ('已排除','已更正')]
            related={i for e in valid if e['kind'] in ('自报','反馈') for i in e['refs']}
            for mid in related:
                m=by_id.get(mid)
                if not m or not re.fullmatch(r'\s*[+＋]\s*\d+\s*',m['body'].split('「引用」')[0]):
                    continue
                origin=parent.get(m['reply'])
                if not origin or origin['id'] not in related:
                    continue
                for entry in (m,origin):
                    if entry['actor'] in aliases:
                        t['feedback'].add(aliases[entry['actor']][0])
            for k in ('participants','feedback'):
                t[k]=sorted(display(x,names) for x in t[k])
        from relay.service.project import expand
        result=expand(c,tasks,stats,lambda value: display(value,names) if local else clean(value,aliases))
        if rules:
            # Task labels, cached prose and personal actions may carry derived private text.
            blocked={e['task'] for e in evs if any(not permitted(rules,r) for r in e['refs'])}
            result['tasks']=[t for t in tasks if t['id'] not in blocked]
            result['actions']=[a for a in result['actions'] if a['task'] not in blocked]
            for t in result['tasks']:
                for key in ('children','before','after','related','ancestors'):
                    t[key]=[i for i in t[key] if i not in blocked]
                t['shared']=[s for s in t['shared'] if s['id'] not in blocked]
                t['links']=[s for s in t['links'] if not blocked.intersection((s['task'],s['target']))]
                if t['parent'] in blocked:
                    t['parent']=None
                t['path']=[t['area']]+[groups[i]['title'] for i in t['ancestors']]
            for a in result['actions']:
                a['path']=groups[a['task']]['path']
        return result


def evidence(ids,local=False):
    ids=list(dict.fromkeys(ids))[:100]
    with contextlib.closing(db()) as c:
        rules=access(c)
        aliases=people(c)
        msgs=rows(c,'select id,ts,name,actor,body,kind,material,state,reply from messages where id in ('+
                  ','.join('?' for _ in ids)+') order by ts,id',*ids)
        for m in msgs:
            if not permitted(rules,m['id']):
                m.update(name='受限来源',body=allowed_summary(rules,m['id']),material='',state='访问受限',reply='')
            m['time']=stamp(m.pop('ts'))
            actor=m.pop('actor')
            reply=m.pop('reply')
            r=c.execute('select id from messages where uid=?',('s'+reply,)).fetchone() if reply else None
            m['reply']=r[0] if r and permitted(rules,r[0]) else None
            if not local:
                m['name']=aliases.get(actor,('群成员',))[0]
                m['body']=clean(m['body'],aliases)[:900]
                m['material']=clean(m['material'],aliases)[:1500]
        return [m for m in msgs if permitted(rules,m['id']) or allowed_summary(rules,m['id'])]


def materials():
    with contextlib.closing(db()) as c:
        rules=access(c)
        items=rows(c,"select id,name,ts,kind,body,state,length(material) size from messages where state!='' order by ts desc,id desc")
        for x in items:
            x['time']=stamp(x.pop('ts'))
            x['reason']=get(c,'media_'+str(x['id']))
            x['body']=x['body'][:110]
        return [x for x in items if permitted(rules,x['id'])]
