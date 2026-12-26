"""工作线与事实的唯一写入口。所有模型建议先按本地证据核对。"""
import json
import re
from datetime import date
from relay.store import binding, digest, dump, get, now, put, rows, transaction
from relay.store.overview import access, manager, permitted, ready, stamp

INACTIVE = {'已更正','已排除'}
PENDING = {'待确认','已核对 · 待团队确认'}


def ids(value, allowed):
    if not isinstance(value,list) or not value or any(type(x)!=int or x not in allowed for x in value):
        raise ValueError('全景引用超出本次可用范围')
    return sorted(set(value))


def label(value, limit=80):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError('全景说明为空或过长')
    return value.strip()


def day(value):
    return date.fromisoformat(value).isoformat() if value else ''


def line(c, name, at):
    name=label(name,36)
    existing=c.execute('select id,state from overview_lines where name=?',(name,)).fetchone()
    if existing:
        if existing['state']!='active':
            raise ValueError('该工作线已经撤下')
        return existing['id']
    return c.execute("""insert into overview_lines(name,position,created_at)
        select ?,coalesce(max(position),0)+1,? from overview_lines""",(name,at)).lastrowid


def members(c):
    return {r['name']:{'id':r['id'],'tasks':[x[0] for x in c.execute(
        'select task_id from overview_members where line_id=? order by task_id',(r['id'],))]}
        for r in c.execute("select id,name from overview_lines where state='active' order by position")}


def propose(c, change, ev, version):
    current=members(c)
    names=sorted(set(change['before']))
    if not names or any(n not in current for n in names):
        raise ValueError('原工作线已变化')
    before={n:current[n]['tasks'] for n in names}
    tasks={t for group in before.values() for t in group}
    after={label(g['name'],36):ids(g['tasks'],tasks) for g in change['after']}
    kind=change['kind']
    valid=((kind=='merge' and len(names)>=2 and len(after)==1) or
           (kind=='split' and len(names)==1 and len(after)>=2) or
           (kind=='retire' and len(names)==1 and not after))
    if (not valid or len(after)!=len(change['after']) or
        any(n in current and n not in before for n in after) or
        (after and {t for group in after.values() for t in group}!=tasks)):
        raise ValueError('请核对工作线调整范围')
    refs=ids(change['events'],ev)
    if any(ev[i]['task'] not in tasks for i in refs):
        raise ValueError('调整依据与工作线无关')
    signature=digest(kind,before,after,refs)
    c.execute("""insert into overview_proposals(kind,before,after,reason,evidence,base_revision,signature)
        values(?,?,?,?,?,?,?) on conflict(signature) do update set base_revision=excluded.base_revision
        where state='pending'""",(kind,dump(before),dump(after),label(change['reason'],300),
                                  dump(refs),version,signature))


def explicit_use(ev, proof, tasks):
    return any(i in ev and ev[i]['task'] in tasks and ev[i]['decision'] not in PENDING
               and ev[i]['kind'] not in ('建议','疑问','分工')
               and not re.search('可能|建议|推测|无需|不需要|不依赖|不再|待确认|是否|未明确',ev[i]['fact'])
               and re.search('需|依赖|用于|用作|前置|才能|等待|必须|通过后|提供给',ev[i]['fact'])
               for i in proof)


def record(c, f, ev, lines, src, at):
    event_ids=ids(f['events'],ev)
    task=f['task']
    if any(ev[i]['task']!=task for i in event_ids):
        raise ValueError('事项与事件归属不符')
    supported={r for i in event_ids for r in ev[i]['refs']}
    refs=ids(f['refs'],supported)
    if any(not set(ev[i]['refs']).intersection(refs) for i in event_ids):
        raise ValueError('每条变化都需要原始依据')
    known=max(src[m]['known'] for m in refs)
    occurred=day(f['happened'])
    effective=day(f['effective'])
    if occurred and occurred>known[:10]:
        raise ValueError('发生日期晚于记录依据')
    kind=f['kind']
    pending=any(ev[i]['decision'] in PENDING for i in event_ids)
    kinds={ev[i]['kind'] for i in event_ids}
    if kind in ('通过','限定','退回') and ('验收' not in kinds or pending):
        kind='待核'
    if kind=='交付' and '交付' not in kinds:
        kind='待核'
    if pending and kind not in ('材料','讨论'):
        kind='待核'
    if kind in ('改派','接手') and (pending or not kinds.intersection({'分工','决定','个人承诺'})):
        kind='待核'
    item=label(f['item'])
    action=label(f['action'])
    version=label(f['version']) if f['version'] else ''
    key=digest(item,kind,version,action)
    old=c.execute('select * from overview_facts where action_key=?',(key,)).fetchone()
    if old:
        # Keep a second source as evidence without changing the first known date.
        if old['task_id']!=task:
            raise ValueError('同一交付应通过影响引用原事项')
        prior=json.loads(old['event_ids'])
        if all(i in ev for i in prior):
            event_ids=sorted(set(event_ids+prior))
            refs=sorted(set(refs+json.loads(old['refs'])))
            known=min(known,old['known_at'])
    detail=label(f['detail'],480)
    result=label(f['result'],80)
    if kind=='待核':
        result='分工待核' if '分工' in kinds else '记录待核'
        detail='、'.join(ev[i]['fact'] for i in event_ids)[:480]
    revisions={str(m):src[m]['rev'] for m in refs}
    c.execute("""insert into overview_facts(item_key,action_key,action_name,task_id,event_ids,refs,happened_at,
        known_at,parsed_at,effective_at,kind,result,version,detail,source_revision)
        values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(action_key) do update set
        event_ids=excluded.event_ids,refs=excluded.refs,source_revision=excluded.source_revision,
        known_at=excluded.known_at,result=excluded.result,detail=excluded.detail,
        happened_at=excluded.happened_at,effective_at=excluded.effective_at""",
        (item,key,action,task,dump(event_ids),dump(refs),occurred,known,at,effective,kind,result,
         version,detail,dump(revisions)))
    fid=c.execute('select id from overview_facts where action_key=?',(key,)).fetchone()[0]
    if not f['impacts']:
        raise ValueError('缺少事项的工作线')
    for impact in f['impacts']:
        target=lines.get(impact['line'])
        if not target:
            raise ValueError('工作线待核对')
        local=task in target['tasks']
        proof=ids(impact['evidence'],ev) if impact['evidence'] else []
        condition=impact['condition'].strip()
        edge=impact['requires']
        link=None
        if edge and edge not in target['tasks']:
            raise ValueError('前置条件对应的工作线已变化')
        if not local or condition or edge:
            # A confirmed requires link, or an explicit use evidenced by a source.
            link=c.execute("""select * from task_edges where task=? and target=?
                and kind='requires' and origin!='hidden'""",(edge,task)).fetchone() if edge else None
            if not link and (not proof or not condition):
                continue
            if not link and not explicit_use(ev,proof,target['tasks']+[task]):
                continue
            if link:
                condition=link['reason']
                link_proof=json.loads(link['evidence'])
                if link['origin']=='agent' and not explicit_use(ev,link_proof,[edge,task]):
                    continue
                proof=sorted(set(proof+link_proof))
                if any(i not in ev or ev[i]['decision'] in PENDING for i in proof):
                    continue
        phrase=label(impact['phrase'],80)
        short=label(impact['short'],48)
        if kind=='待核':
            phrase=short=result
        if kind=='自报' and '自报' not in phrase:
            phrase=short='自报'+phrase
        if kind=='限定' and not re.search('限|仅',phrase):
            phrase=short='限定用途，详见验收'
        relation=f'{edge}:{task}:requires' if link else ''
        c.execute("""insert into overview_impacts values(?,?,?,?,?,?,?,?)
            on conflict(fact_id,line_id) do update set relation_key=excluded.relation_key,
            evidence=excluded.evidence,phrase=excluded.phrase,short_phrase=excluded.short_phrase,
            condition=excluded.condition,outcome=excluded.outcome""",
            (fid,target['id'],relation,dump(proof),phrase,short,condition[:200],impact['needs']))


def publish(payload, answer):
    with transaction() as c:
        if get(c,'paused',False) or stamp(c)!=payload['stamp']:
            raise ValueError('全景资料已变化，请重新整理')
        ev={e['id']:e for e in payload['events']}
        src={m['id']:m for m in payload['sources']}
        at=now()
        version=get(c,'overview_revision',0)+1
        current=members(c)
        assigned={t for l in current.values() for t in l['tasks']}
        for group in answer['lines']:
            name=label(group['name'],36)
            tasks=ids(group['tasks'],{e['task'] for e in ev.values()})
            proof=ids(group['events'],ev)
            if any(t not in {ev[i]['task'] for i in proof} for t in tasks):
                raise ValueError('工作线缺少对应任务的证据')
            if any(t in assigned and t not in current.get(name,{}).get('tasks',[]) for t in tasks):
                raise ValueError('调整既有归属需要负责人确认')
            lid=line(c,name,at)
            for t in tasks:
                links=[i for i in proof if ev[i]['task']==t]
                c.execute('insert or ignore into overview_members values(?,?,?,?)',
                          (lid,t,label(group['reason'],240),dump(links)))
            assigned.update(tasks)
        lines=members(c)
        covered=set(answer['ignored'])
        if not covered.issubset(ev):
            raise ValueError('排除范围已变化')
        for f in answer['facts']:
            record(c,f,ev,lines,src,at)
            covered.update(f['events'])
        if not set(payload['requested']).issubset(covered):
            raise ValueError('全景整理结果不完整')
        for p in answer['proposals']:
            propose(c,p,ev,version)
        sync_pending(c,version)
        ignored=(set(get(c,'overview_ignored',[]))-set(payload['requested'])) | set(answer['ignored'])
        put(c,'overview_ignored',sorted(ignored))
        put(c,'overview_revision',version)
        put(c,'overview_cursor',payload['cursor'])


def sync_pending(c,version):
    """Unrelated work should not permanently lock a pending decision."""
    current=members(c)
    for p in rows(c,"select * from overview_proposals where state='pending'"):
        before=json.loads(p['before'])
        if all(current.get(n,{}).get('tasks')==tasks for n,tasks in before.items()):
            c.execute('update overview_proposals set base_revision=? where id=?',(version,p['id']))
        else:
            c.execute("update overview_proposals set state='superseded' where id=?",(p['id'],))


def review(a):
    if a.decision not in ('approve','reject') or not a.operation_id.strip():
        raise ValueError('请明确选择确认或驳回')
    with transaction() as c:
        if not ready(c) or not manager(c):
            raise ValueError('请由已授权的项目负责人确认')
        rules=access(c)
        actor=digest(binding(c))
        p=c.execute('select * from overview_proposals where id=?',(a.proposal_id,)).fetchone()
        if p and p['operation_id']==a.operation_id and p['decided_by']==actor and p['state']==a.decision:
            return {'ok':True,'replayed':True}
        if not p or p['state']!='pending' or c.execute(
                'select 1 from overview_proposals where operation_id=?',(a.operation_id,)).fetchone():
            raise ValueError('该建议已处理，请刷新')
        before=json.loads(p['before'])
        after=json.loads(p['after'])
        current=members(c)
        if (get(c,'overview_revision',0)!=a.base_revision or p['base_revision']!=a.base_revision or
                any(current.get(n,{}).get('tasks')!=tasks for n,tasks in before.items())):
            raise ValueError('工作线已变化，请刷新核对')
        for i in json.loads(p['evidence']):
            e=c.execute('select decision,refs from events where id=?',(i,)).fetchone()
            if not e or e['decision'] in INACTIVE or not all(permitted(rules,r) for r in json.loads(e['refs'])):
                raise ValueError('工作线调整依据已失效')
        at=now()
        if a.decision=='approve':
            old=[current[n]['id'] for n in before]
            dest={n:line(c,n,at) for n in after}
            for lid in old:
                c.execute('delete from overview_members where line_id=?',(lid,))
                if lid not in dest.values():
                    c.execute("update overview_lines set state='retired',revision=revision+1 where id=?",(lid,))
            for name,tasks in after.items():
                for t in tasks:
                    c.execute('insert into overview_members values(?,?,?,?)',
                              (dest[name],t,p['reason'],p['evidence']))
            for lid in old:
                for hit in rows(c,"""select i.*,f.task_id from overview_impacts i
                            join overview_facts f on f.id=i.fact_id where i.line_id=?""",lid):
                    targets=[dest[n] for n,tasks in after.items() if hit['task_id'] in tasks]
                    if not targets and len(dest)==1:
                        targets=list(dest.values())
                    if not targets:
                        continue
                    for new in targets:
                        c.execute("""insert or ignore into overview_impacts select fact_id,?,relation_key,
                            evidence,phrase,short_phrase,condition,outcome from overview_impacts
                            where line_id=? and fact_id=?""",(new,lid,hit['fact_id']))
                    if lid not in targets:
                        c.execute('delete from overview_impacts where line_id=? and fact_id=?',(lid,hit['fact_id']))
        c.execute("""update overview_proposals set state=?,decided_by=?,decided_at=?,operation_id=?
                    where id=?""",(a.decision,actor,at,a.operation_id,p['id']))
        put(c,'overview_revision',a.base_revision+1)
        sync_pending(c,a.base_revision+1)
        return {'ok':True}
