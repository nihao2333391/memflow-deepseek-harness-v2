"""全景读取。所有输出共用同一个数据库读事务与截止日。"""
import contextlib
from collections import defaultdict
from datetime import date, timedelta
import json
import re

from relay.analysis.overview import sources
from relay.analysis.daily import fingerprint
from relay.domain.overview import INACTIVE, PENDING, explicit_use
from relay.store import group as project_name, binding, db, digest, get, now, rows
from relay.store.overview import access, allowed_summary, manager, permitted, ready, stamp


class Stale(ValueError):
    pass


def versions(c, until):
    result=defaultdict(dict)
    for row in c.execute("""select kind,object_key,operation,payload,effective_at from overview_history
        where kind not in ('messages','events','overview_facts') and effective_at<? order by seq""",(until,)):
        group=result[row['kind']]
        if row['operation']=='delete':
            group.pop(row['object_key'],None)
        else:
            value=json.loads(row['payload'])
            if row['kind']=='task_edges':
                value['effective_at']=row['effective_at']
            group[row['object_key']]=value
    return result


def visible_sources(c, until):
    src=sources(c)
    visible={}
    for mid,m in src.items():
        if m['sent']>=until:
            continue
        if m['known']<until:
            visible[mid]=m
            continue
        # Preserve the first published title, never the later extraction.
        old=c.execute("""select payload,known_at,operation from overview_history where
              kind='messages' and object_key=? and known_at<? order by seq desc limit 1""",
              (str(mid),until)).fetchone()
        if old and old['operation']!='delete':
            record=json.loads(old['payload'])
            visible[mid]={**record,'known':old['known_at'],'sent':m['sent'],'current_rev':m['rev']}
        elif m['kind'] in ('file','video','voice','image','chatHistory') and m['rev']==1:
            visible[mid]={**m,'known':m['sent'],'material':'','state':'正文待核','current_rev':-1}
    return visible


def event_map(c, src, until):
    """Corrections reflect the original record. A later assignment stays in its own period."""
    events={}
    pieces=defaultdict(list)
    for fact in c.execute("""select event_ids,refs,task_id,detail,source_revision from overview_facts
                where known_at<? and kind!='待核' order by known_at""",(until,)):
        refs=json.loads(fact['refs'])
        rev=json.loads(fact['source_revision'])
        ids=json.loads(fact['event_ids'])
        if len(ids)==1 and all(i in src and src[i]['rev']==rev.get(str(i)) for i in refs):
            pieces[ids[0]].append((fact['task_id'],refs,fact['detail']))
    rules=access(c)
    for e in rows(c,'select id,task,kind,fact,refs,decision,created from events'):
        if e['decision'] in INACTIVE:
            continue
        e['refs']=json.loads(e['refs'])
        if not e['refs'] or any(not permitted(rules,i) for i in e['refs']):
            continue
        old=c.execute("""select payload from overview_history where kind='events'
            and object_key=? and recorded_at<? order by seq desc limit 1""",(str(e['id']),until)).fetchone()
        if old:
            e.update(json.loads(old[0]))
            e['refs']=json.loads(e['refs'])
        else:
            first=c.execute("""select payload from overview_history where kind='events'
                and object_key=? order by seq limit 1""",(str(e['id']),)).fetchone()
            if first:
                original=json.loads(first[0])
                e.update(task=original['task'],decision=original['decision'])
        if e['decision'] in INACTIVE:
            continue
        if not set(e['refs'])<=src.keys():
            # A single extracted event can span several days. Its combined text
            # and later replies must never be used to explain the earlier part.
            visible=[(refs,text) for task,refs,text in pieces[e['id']]
                     if task==e['task'] and set(refs)<=set(e['refs'])]
            if not visible:
                continue
            e.update(refs=sorted({i for refs,_ in visible for i in refs}),
                     fact='。'.join(text.rstrip('。') for _,text in visible),partial=True)
        e['known']=max(src[r]['known'] for r in e['refs'])
        if any(src[r]['current_rev']!=src[r]['rev'] for r in e['refs']):
            # Preserve a file receipt, not facts learned from a later extraction.
            if e['kind']!='材料':
                continue
            e.update(kind='材料线索',fact='收到材料，正文待核',decision='已记录')
        if e['kind']=='本人纠错':
            original=re.match(r'更正事件 (\d+) · ',e['fact'])
            if original:
                old_event=c.execute("""select id,refs,fact from events where id=? and decision='已更正'""",
                                    (int(original[1]),)).fetchone()
                if old_event and json.loads(old_event['refs'])==e['refs']:
                    e['correction']={'previous':old_event['fact'],'at':e['created']}
        events[e['id']]=e
    return events


def describe(group):
    if group[0].get('card'):
        card=group[0]['card']
        return card['phrase'],card['short']
    # Pending assignments remain inspectable without obscuring the day's actual work.
    group=[x for x in group if x['kind']!='待核'] or group
    first,last=group[0],group[-1]
    phrase,short=last['phrase'],last['short']
    if len(group)>1:
        if first['kind']=='交付' and last['kind']=='退回':
            phrase='提交后'+re.sub(r'^(提交后|评审要求|已退回[，,]?)','',phrase)
            short='提交后需修改'
        elif last['kind']=='交付' and any(x['kind']=='退回' for x in group):
            phrase,short='修改后已重交，待验收','重交待验'
        elif last['kind'] in ('通过','限定') and first['kind']=='交付':
            phrase='提交后'+phrase
            short=phrase
        elif first['short']!=short:
            phrase=first['short']+'，'+phrase
            short=first['short']+'，'+short
    if any(x in phrase and x not in short for x in ('待核','待验','仅','限定','退回','自报')):
        short=phrase
    return phrase,short


def line_state(change):
    kind=change['kind']
    if kind=='改派':
        return '待接手，原执行人继续负责'
    if kind=='接手':
        return '已接手'
    if kind=='交付':
        return '已提交，待验收'
    if kind=='退回':
        return '待修改'
    if kind=='通过':
        return '已通过'
    if kind=='限定':
        return change['phrase']
    return change['card']['short'] if change.get('card') else change['short']


def event_detail(event, src):
    return {'event':event['id'],'text':event['fact'],'decision':event['decision'],
            'correction':event.get('correction'),
            'sources':[{'id':m,'time':src[m]['sent'],'text':src[m]['body'],
                        'material':src[m].get('material') or '', 'state':src[m]['state']}
                       for m in sorted(event['refs'],key=lambda i:(src[i]['sent'],i))]}


def assignment_history(c, history, ev, until):
    """An initial, evidence-backed classification may be recovered from its first sources.
    Later administrative changes only apply on the actual decision date."""
    lines={r['id']:r for r in history['overview_lines'].values()}
    members=defaultdict(set)
    for m in history['overview_members'].values():
        if set(json.loads(m['evidence']))<=ev.keys():
            members[m['line_id']].add(m['task_id'])
    present=set(lines)
    for row in c.execute("""select object_key,payload,min(seq) from overview_history
        where kind='overview_members' and operation='insert' group by object_key"""):
        m=json.loads(row['payload'])
        if m['line_id'] in present:
            continue
        first=c.execute("""select recorded_at,payload from overview_history where kind='overview_lines'
                 and object_key=? order by seq limit 1""",(str(m['line_id']),)).fetchone()
        if not first or first['recorded_at']<until:
            continue
        proof=json.loads(m['evidence'])
        if not proof or not any(i in ev and ev[i]['task']==m['task_id'] and
                                ev[i]['kind']!='材料线索' for i in proof):
            continue
        if c.execute("""select 1 from overview_proposals where state='approve'
                and decided_at=? and exists(select 1 from json_each(overview_proposals.after)
                where key=?)""",(first['recorded_at'],json.loads(first['payload'])['name'])).fetchone():
            continue
        lines[m['line_id']]=json.loads(first['payload'])
        members[m['line_id']].add(m['task_id'])
    return lines,members


def fact_list(c, ev, src, until, history):
    """Each accepted change has its own evidence version. Keep the last eligible wording."""
    latest={}
    history_hits=defaultdict(list)
    for hit in history['overview_impacts'].values():
        history_hits[hit['fact_id']].append(hit)
    initial=defaultdict(list)
    for row in c.execute("""select payload,min(seq) from overview_history
            where kind='overview_impacts' and operation='insert' group by object_key"""):
        h=json.loads(row['payload'])
        initial[h['fact_id']].append(h)
    for row in c.execute("""select payload,operation from overview_history
                                  where kind='overview_facts' order by seq"""):
        f=json.loads(row['payload'])
        if row['operation']=='delete':
            latest.pop(f['id'],None)
            continue
        if f['known_at']>=until:
            continue
        events=json.loads(f['event_ids'])
        refs=json.loads(f['refs'])
        rev=json.loads(f['source_revision'])
        if (not set(events)<=ev.keys() or not set(refs)<=src.keys() or
            any(ev[i]['kind']=='材料线索' for i in events) or
            any(ev[i]['task']!=f['task_id'] for i in events) or
            any(rev.get(str(m))!=src[m]['rev'] for m in refs)):
            continue
        hits=history_hits.get(f['id'],initial.get(f['id'],[]))
        latest[f['id']]={**f,'events':events,'refs':refs,'hits':hits}
    return list(latest.values())


def changes(c, ev, src, until, history, lines, memberships, gaps):
    facts=fact_list(c,ev,src,until,history)
    used=set()
    result=[]
    for f in facts:
        for hit in f['hits']:
            lid=hit['line_id']
            if lid not in lines:
                continue
            proof=json.loads(hit['evidence'])
            if not set(proof)<=ev.keys() or any(ev[i].get('partial') or ev[i]['decision'] in PENDING or
                                                ev[i]['kind']=='材料线索' for i in proof):
                continue
            condition_date=''
            if hit['relation_key']:
                edge=history['task_edges'].get(hit['relation_key'])
                if not edge or edge['origin']=='hidden' or edge['reason'][:200]!=hit['condition']:
                    continue
                if edge['origin']=='agent' and not explicit_use(
                        ev,json.loads(edge['evidence']),[edge['task'],edge['target']]):
                    continue
                condition_date=edge['effective_at']
            if f['task_id'] not in memberships[lid] and not hit['condition']:
                continue
            when=max([f['known_at'],condition_date]+[ev[e]['known'] for e in proof])
            if when>=until:
                continue
            kind=f['kind']
            phrase,short=hit['phrase'],hit['short_phrase']
            if f['effective_at'] and f['effective_at']>=until:
                kind='待生效'
                short=phrase=f['effective_at']+' 生效'
            elif f['effective_at'] and f['effective_at']>when[:10]:
                when=f['effective_at']
            if any(ev[i]['decision'] in PENDING for i in f['events']) and kind in ('通过','限定','退回','改派','接手'):
                kind='待核'
                short=phrase='记录待核'
            result.append(dict(lid=lid,item=f['item_key'],key=f['action_key'],kind=kind,known=f['known_at'],
                fingerprint=fingerprint(f,hit) if not hit['condition'] and not f['effective_at'] else '',
                version=f['version'],when=when,events=f['events'],refs=f['refs'],task=f['task_id'],
                phrase=phrase,short=short,detail=f['detail'],proof=proof,condition=hit['condition'],
                needs=hit['outcome'],happened=f['happened_at'],parsed=f['parsed_at'],
                effective=f['effective_at']))
            used.update(f['events'])
    # Existing V2 material stays discoverable during migration or model downtime.
    ignored=set(get(c,'overview_ignored',[]))
    for i,e in ev.items():
        if i in used or (i in ignored and e['kind']!='材料线索'):
            continue
        if e['kind']=='材料线索':
            gaps.add('部分材料当时仅有标题，正文待核')
        targets=[lid for lid,ts in memberships.items() if e['task'] in ts]
        if not targets:
            targets=[0]
        kind=e['kind']
        if e['decision'] in PENDING:
            kind='待核'
        text={'待核':'分工待核' if e['kind']=='分工' else '记录待核',
              '交付':'已提交，待验收','自报':'本人自报','建议':'提出建议','疑问':'提出问题',
              '材料线索':'收到材料，正文待核','材料':'收到材料','本人纠错':'已纠正原记录'}.get(kind,'记录进展')
        for lid in targets:
            result.append(dict(lid=lid,item='task-'+str(e['task']),key=digest(e['task'],kind,e['refs']),known=e['known'],
                kind=kind,version='',when=e['known'],events=[i],refs=e['refs'],task=e['task'],
                phrase=text,short=text,detail=e['fact'],proof=[],condition='',needs='',
                happened='',parsed=e['created'],effective='',unprocessed=True))
    # A relationship statement already visible in an impact's evidence need not
    # appear a second time as the very same sentence on the very same line.
    statements={(x['lid'],i,x['condition']) for x in result for i in x['proof'] if x['condition']}
    distinct=[x for x in result if x['condition'] or len(x['events'])!=1 or
              (x['lid'],x['events'][0],x['phrase']) not in statements]
    ordered=sorted(distinct,key=lambda x:(x['when'],min(x['refs']),x['events'][0]))
    apply_daily(ordered,get(c,'overview_daily',{}))
    return ordered


def apply_daily(records, daily):
    """Reuse only exact, visible versions. A changed or withdrawn source invalidates the phrase."""
    lookup={x['fingerprint']:x for x in records if x.get('fingerprint')}
    for day,data in daily.items():
        for topic in data['cards']:
            key=digest(day,sorted(k for card in topic for k in card['refs']))
            for card in topic:
                refs=card['refs']
                if not all(k in lookup and lookup[k]['when'][:10]==day for k in refs):
                    continue
                if len({lookup[k]['lid'] for k in refs})!=1:
                    continue
                for k in refs:
                    lookup[k].update(card=card,topic=key,card_id=digest(day,sorted(refs)))


def summarize(records, lines, dates, gaps):
    groups=defaultdict(list)
    state={}
    impacts={}
    by_task={}
    for x in records:
        key=(x['lid'],x.get('card_id',x['item']),x['when'][:10])
        groups[key].append(x)
        if x['kind'] not in ('待生效','待核') or x['lid'] not in state:
            state[x['lid']]=x
        if x['needs'] and x['condition'] and x['kind'] not in ('待生效','待核'):
            impacts[(x['lid'],x['task'],x['condition'])]=x
        if x['kind'] in ('交付','通过','限定','退回'):
            k=(x['task'],x['item'])
            if k not in by_task or x['known']>=by_task[k]['known']:
                by_task[k]=x
    waiting={}
    met=set()
    for x in impacts.values():
        last=by_task.get((x['task'],x['item']),x)
        same=not x['version'] or x['version']==last['version']
        ok=same and (last['kind']=='通过' or x['needs']=='提交' and last['kind'] in ('交付','限定'))
        if not ok:
            waiting[x['condition']]=x
        else:
            met.add((x['lid'],x['condition']))
    risk_keys={x['key'] for x in waiting.values()}
    nodes=defaultdict(list)
    index={}
    candidates=[]
    for (lid,item,day),group in groups.items():
        last=next((x for x in reversed(group) if x['kind']!='待核'),group[-1])
        phrase,short=describe(group)
        nid=digest(lid,item,day)[:24]
        risk=any(x['key'] in risk_keys and x['condition'] in waiting for x in group)
        node=dict(id=nid,date=day,phrase=phrase,short=short,risk=risk,topic=last.get('topic',digest(day,item)),
                  facts=list(dict.fromkeys(x['key'] for x in group)))
        if day in dates:
            nodes[lid].append(node)
        index[nid]=group
        if (not risk and not last.get('unprocessed') and last['kind'] not in ('待核','待生效')
                and (lid,last['condition']) not in met and lid in lines and lines[lid]['state']=='active'):
            # Only compare actual changes. A later question cannot replace a verified result.
            relevance=0 if last['kind']=='讨论' else 1 if last['kind']=='材料' else 2
            if last.get('card'):
                relevance={'成果':3,'进展':2,'讨论':0}[last['card']['level']]
            candidates.append((day,relevance,last['when'],nid,lines[lid]['name']+' · '+phrase,last))
    for lid,condition in met:
        if state[lid]['condition']==condition and condition not in waiting:
            state[lid]={**state[lid],'short':'前置条件已满足','kind':'进度'}
    reasons=[]
    seen=set()
    for condition,x in waiting.items():
        if x['lid'] in lines and lines[x['lid']]['state']=='active':
            state[x['lid']]=x
        subject=condition.rstrip('。')
        if x['needs']=='通过':
            subject=re.sub('需(?:要)?(.+?)通过$',r'仍等\1结果',subject)
            if '仍等' not in subject:
                subject+='，通过情况待核'
        else:
            subject+='，尚缺交付依据'
        reasons.append({'text':subject,'node':digest(
            x['lid'],x['item'],x['when'][:10])[:24],'date':x['when'][:10],'risk':True})
        seen.add(x['key'])
    topics=set()
    for _,_,_,nid,text,last in sorted(candidates,reverse=True):
        topic=last.get('topic',last['item'])
        if last['key'] not in seen and topic not in topics:
            reasons.append({'text':text,'node':nid,'date':last['when'][:10],'risk':False})
            seen.add(last['key'])
            topics.add(topic)
    first=[r['text'].rstrip('。') for r in reasons[:2]]
    if not first:
        first=['记录已到，正在整理项目进展' if '部分记录待整理' in gaps else '当前范围内暂无可核实的项目进展']
    summary={'full':'。'.join(first)+'。','brief':first[0]+'。','reasons':reasons,
             'partial':bool(gaps)}
    return nodes,index,state,summary


def task_detail(tid, history, ev, tasks):
    if tid not in tasks:
        raise ValueError('该日期下无法查看这项任务')
    book=history['task_books'].get(str(tid))
    task=history['tasks'].get(str(tid))
    fields={}
    if book and task and book['task_version']==task['ver']:
        fields={k:v['text'] for k,v in json.loads(book['fields']).items()
                if v.get('events') and set(v['events'])<=ev.keys()
                and all(ev[i]['task']==tid for i in v['events'])}
    related=[e['reason'] for e in history['task_edges'].values()
             if tid in (e['task'],e['target']) and e['origin']!='hidden'
             and set(json.loads(e['evidence']))<=ev.keys()]
    return {'title':tasks[tid],'fields':fields,'relations':related,
            'facts':[e['fact'] for e in ev.values() if e['task']==tid],
            'gap':'' if fields else '缺少当日完整任务书，以下只列可核实的事实'}


def query(*,days=7,as_of='',node='',task=0,revision=''):
    if type(days)!=int or days not in (4,7) or type(task)!=int or task<0 or (node and task):
        raise ValueError('请核对日期范围或详情编号')
    today=date.today()
    if as_of and (not isinstance(as_of,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',as_of)):
        raise ValueError('日期格式应为 YYYY-MM-DD')
    try:
        end=date.fromisoformat(as_of) if as_of else today
        if end>today or end<date(1970,1,1):
            raise ValueError
    except ValueError:
        raise ValueError('请选择有效的历史日期') from None
    dates=[(end-timedelta(days=i)).isoformat() for i in reversed(range(days))]
    until=(end+timedelta(days=1)).isoformat() if as_of and end<today else now()+'~'
    with contextlib.closing(db()) as c:
        c.execute('begin')
        if not ready(c):
            raise ValueError('项目库待升级，个人待办与任务树仍可使用')
        if not binding(c):
            raise ValueError('请先核对本机项目绑定')
        rules=access(c)
        ver=digest(stamp(c),days,dates[-1],bool(as_of))
        if node or task:
            if revision!=ver:
                raise Stale('资料已变化，请刷新全景')
        elif revision==ver:
            return {'unchanged':True,'revision':ver}
        src=visible_sources(c,until)
        ev=event_map(c,src,until)
        history=versions(c,until)
        lines,links=assignment_history(c,history,ev,until)
        gaps=set()
        baseline=get(c,'overview_baseline_at','')
        if as_of and baseline>=until:
            gaps.add('缺少当日完整任务书和工作关系，按已有依据回看')
        if get(c,'overview_cursor',0)<c.execute("""select coalesce(max(seq),0) from overview_history
            where kind in ('messages','events','task_edges','task_books')
              and (operation!='baseline' or kind='events')""").fetchone()[0]:
            gaps.add('部分记录待整理')
        start=c.execute('select min(ts) from messages').fetchone()[0]
        coverage=date.fromtimestamp(start).isoformat() if start else ''
        if coverage and dates[0]<coverage:
            gaps.add('可查记录始于 '+coverage)
        for mid in rules:
            allowed=allowed_summary(rules,mid)
            if allowed and str(mid).isdigit():
                source=c.execute('select ts from messages where id=?',(int(mid),)).fetchone()
                if source and source[0] and date.fromtimestamp(source[0])<=end and not as_of:
                    gaps.add('授权摘要 · '+allowed)
        records=changes(c,ev,src,until,history,lines,links,gaps)
        if any(x['lid']==0 for x in records):
            lines[0]={'name':'归属待核','position':10**9,'state':'active'}
            links[0].update(x['task'] for x in records if not x['lid'])
        nodes,index,state,summary=summarize(records,lines,dates,gaps)
        tasks={e['task']:'任务 #'+str(e['task']) for e in ev.values()}
        for t in history['tasks'].values():
            if t['id'] in tasks:
                tasks[t['id']]=t['title']
        data=[]
        for lid,l in sorted(lines.items(),key=lambda pair:pair[1]['position']):
            if l['state']!='active' or not (links[lid] & tasks.keys() or nodes[lid]):
                continue
            data.append({'id':lid,'name':l['name'],'status':line_state(state[lid]) if lid in state else '暂无记录',
                'nodes':nodes[lid],'tasks':[{'id':i,'title':tasks[i]} for i in sorted(links[lid]) if i in tasks]})
        detail=None
        if task:
            detail=task_detail(task,history,ev,tasks)
        elif node:
            if not isinstance(node,str) or node not in index:
                raise Stale('这条变化已更新，请刷新')
            group=index[node]
            detail={'date':group[0]['when'][:10],'changes':[
                {'text':x['detail'],'task':x['task'],'title':tasks[x['task']],
                 'happened':x['happened'],'known':x['known'],'parsed':x['parsed'],
                 'effective':x['effective'],'condition':x['condition'],'version':x['version'],
                 'events':[event_detail(ev[i],src) for i in x['events']],
                 'proof':[event_detail(ev[i],src) for i in x['proof']]} for x in group]}
        proposals=[]
        if not as_of:
            for p in c.execute("select * from overview_proposals where state='pending'"):
                if set(json.loads(p['evidence']))<=ev.keys():
                    before=json.loads(p['before'])
                    pending=[tasks[i] for i in {i for group in before.values() for i in group}
                             if i in tasks and history['tasks'].get(str(i),{}).get('status')!='已完成']
                    proposals.append({'id':p['id'],'kind':p['kind'],'before':before,'open':pending,
                        'after':json.loads(p['after']),'reason':p['reason'],'base_revision':p['base_revision'],
                        'evidence':[ev[i]['fact'] for i in json.loads(p['evidence'])]})
        return {'project':project_name(),'revision':ver,'as_of':dates[-1],'dates':dates,'historical':bool(as_of),
                'coverage':coverage,'gaps':sorted(gaps),'summary':summary,'lines':data,'detail':detail,
                'proposals':proposals,'can_manage':not as_of and manager(c)}
