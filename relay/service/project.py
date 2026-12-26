"""给网页和插件同一棵树、同一份任务书以及独立的个人行动清单。"""
import json
from collections import defaultdict
from relay.domain.books import FIELDS
from relay.domain.reading import reading, cached, reading_key
from datetime import date
from relay.domain.personal import OPEN,person
from relay.store import binding,get,rows


def expand(c,tasks,stats,render):
    stats['personal_revision']=get(c,'personal_revision',0)
    stats['book_revision']=get(c,'book_revision',0)
    index={t['id']:t for t in tasks}
    valid={}
    source_tasks=defaultdict(set)
    for t in tasks:
        t.update(parent=None,children=[],before=[],after=[],related=[],links=[],shared=[],
                 book={},mine=False,personal=[],book_current=False)
        for key in ('action','pinned'):
            t.pop(key,None)
        ev={e['id']:e for e in t['events'] if e['decision'] not in ('已排除','已更正')}
        valid[t['id']]=ev
        for e in ev.values():
            for ref in e['refs']:
                source_tasks[ref].add(t['id'])
    summaries=cached()
    for row in c.execute('select * from task_books'):
        t=index[row['task']]
        is_current=row['task_version']==t['ver']
        t['book_current']=is_current
        fields=json.loads(row['fields'])
        summary=summaries.get(reading_key(t['id'],t['ver'],fields))
        if is_current and summary and set(summary['events'])<=valid[t['id']].keys():
            t['_summary']=summary
        for k,field in fields.items():
            if k in FIELDS and set(field['events']).issubset(valid[t['id']]):
                t['book'][k]={'text':render(field['text']),'events':field['events']}
    for t in tasks:
        for field,kinds in [('progress',('进度','交付','反馈','自报')),('result',('交付',)),('roles',('分工',))]:
            if field in t['book']:
                continue
            e=next((x for x in valid[t['id']].values() if x['kind'] in kinds),None)
            if e:
                t['book'][field]={'text':e['fact'],'events':[e['id']]}
        t['action']=t['book'].get('next',{}).get('text','下一步待核实')
    for edge in rows(c,"select * from task_edges where origin!='hidden' order by task,target"):
        src,dst,kind=edge['task'],edge['target'],edge['kind']
        a,b=index[src],index[dst]
        entry=dict(edge,reason=render(edge['reason']),evidence=json.loads(edge['evidence']))
        a['links'].append(entry)
        b['links'].append(entry)
        if kind=='parent':
            a['parent']=dst
            b['children'].append(src)
        elif kind=='requires':
            a['before'].append(dst)
            b['after'].append(src)
        else:
            a['related'].append(dst)
            b['related'].append(src)
    for t in tasks:
        shared=defaultdict(set)
        for e in valid[t['id']].values():
            for mid in e['refs']:
                for other in source_tasks[mid]-{t['id']}:
                    shared[other].add(mid)
        t['shared']=[{'id':i,'refs':sorted(ids)} for i,ids in sorted(shared.items(),key=lambda p:(-len(p[1]),p[0]))]
        chain=[]
        p=t['parent']
        while p and p not in chain and p!=t['id']:
            chain.insert(0,p)
            p=index[p]['parent']
        t['path']=[index[chain[0]]['area'] if chain else t['area']]+[index[i]['title'] for i in chain]
        t['ancestors']=chain
        t['rollup']={'children':len(t['children']),'completed':sum(index[i]['status']=='已完成' for i in t['children']),
                     'pending':sum(bool(index[i]['pending']) for i in t['children'])}
    actions=[]
    if binding(c):
        for a in rows(c,"""select * from personal_actions where person=? and bucket!='retired'
                           order by updated desc,id desc""",person(c)):
            t=index[a['task']]
            a.pop('person')
            a['evidence']=json.loads(a['evidence'])
            for k in ('title','reason','due'):
                a[k]=render(a[k])
            a.update(task_title=t['title'],path=t['path'],task_ver=t['ver'],url=t['url'])
            a['refs']=sorted({r for eid in a['evidence'] if eid in valid[t['id']] for r in valid[t['id']][eid]['refs']})
            if a['bucket'] in OPEN:
                t['mine']=True
                t['personal'].append(a['id'])
            actions.append(a)
    today=date.today()
    stats['notice_day']=today.isoformat()
    by_task=defaultdict(list)
    for a in actions:
        if a['bucket'] in OPEN:
            by_task[a['task']].append(a)
    for t in tasks:
        t['reading']=reading(t,by_task[t['id']],today)
        summary=t.pop('_summary',None)
        if summary:
            if summary.get('goal'):
                t['reading']['goal']=render(summary['goal'])
            t['reading']['steps']=[render(x) for x in summary['steps']]
            t['reading']['events']=summary['events']
        for a in by_task[t['id']]:
            if t['reading']['notice']:
                a['notice']=reading(t,[a],today)['notice']
    actions.sort(key=lambda a:(not a.get('notice'),OPEN.index(a['bucket']) if a['bucket'] in OPEN else len(OPEN)))
    stats['books_pending']=sum(not t['book_current'] for t in tasks)
    return {'status':stats,'tasks':tasks,'actions':actions}
