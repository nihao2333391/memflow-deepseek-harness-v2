"""模型给出候选更新，服务验证证据并执行版本检查。"""
import json
from relay.store import digest,dump,get,now,put,transaction,rows
from relay.privacy import people
from relay.memory import enqueue

REVIEW={'分工','期限','验收','决定','更正','个人承诺'}
STATES=('进行中','等待反馈','待验收','已完成','待核实')


def commit(batch,answer,version,recall=''):
    ids={m['id']:m['rev'] for m in batch}
    with transaction() as c:
        if get(c,'revision',0)!=version or get(c,'paused',False):
            raise RuntimeError('记录发生变化，等待重新分析')
        allowed={x[0] for x in people(c).values()}
        for event in answer['events']:
            refs=sorted(set(event['refs']))
            if not refs or not set(refs).issubset(ids):
                raise ValueError('证据编号超出本批范围')
            title=event['title'].strip()[:55]
            fact=event['fact'].strip()[:480]
            if not title or not fact:
                raise ValueError('缺少工作名称或事实')
            t=c.execute('select * from tasks where id=?',(event['task_id'],)).fetchone()
            if t is None:
                t=c.execute('select * from tasks where title=?',(title,)).fetchone()
            actors=sorted(set(event['actors']) & allowed)
            owner=event['owner'] if event['owner'] in allowed else ''
            kind=event['kind']
            review=kind in REVIEW
            decision='待确认' if review else '已记录'
            next_step=event['action'][:200]
            status='待验收' if kind=='交付' else ('待核实' if review else '进行中')
            if t is None:
                c.execute("""insert into tasks(title,area,summary,action,owner,status,due,updated)
                    values(?,?,?,?,?,?,?,?)""",(title,event['area'][:28] or '其他工作',fact,
                    '核实'+title+'的'+kind if review else next_step, '' if review else owner,status,'',now()))
                t=c.execute('select * from tasks where title=?',(title,)).fetchone()
            fp=digest(t['id'],kind,refs,fact)
            if c.execute('select 1 from events where fingerprint=?',(fp,)).fetchone():
                continue
            proposal={'action':next_step,'owner':owner,'due':event['due'][:70],'status':status}
            if not review and not t['pinned'] and t['status']!='已完成':
                c.execute("""update tasks set summary=?,action=?,owner=?,status=? where id=?""",
                          (fact,next_step or t['action'],t['owner'] or owner,
                           status if kind=='交付' or t['status']=='待核实' else t['status'],t['id']))
            c.execute('update tasks set updated=?,ver=ver+1 where id=?',(now(),t['id']))
            eid=c.execute("""insert into events(fingerprint,task,kind,fact,refs,actors,proposal,decision,created,revision,recall)
                            values(?,?,?,?,?,?,?,?,?,?,?)""",
                         (fp,t['id'],kind,fact,dump(refs),dump(actors),dump(proposal),decision,now(),t['ver']+1,
                          recall[:160] if event.get('used_memory') else '')).lastrowid
            if not review and event['remember'] and kind not in ('建议','疑问'):
                enqueue(c,eid)
        for m in batch:
            if c.execute('update messages set analyzed=1 where id=? and rev=?',(m['id'],m['rev'])).rowcount!=1:
                raise RuntimeError('材料版本已更新')
            if m['state']=='待判断':
                media=next((a for a in answer['media'] if a['id']==m['id']),{})
                length=int(json.loads(m['raw']).get('voiceLength') or 0)
                state='暂缓' if media.get('decision')=='skip' else '待授权转写'
                if media.get('decision')=='short' and m['kind']=='voice' and 0<length<=60000:
                    state='同意转写'
                c.execute('update messages set state=? where id=?',(state,m['id']))
                put(c,'media_'+str(m['id']),media.get('reason','需要核实材料用途')[:150])
        put(c,'revision',version+1)
        put(c,'last_analysis',now())


def edit(task_id,ver,op,*,eid=0,text='',status='',target=0):
    with transaction() as c:
        t=c.execute('select * from tasks where id=?',(task_id,)).fetchone()
        if not t or t['ver']!=ver:
            raise ValueError('任务已更新，请刷新后核对')
        before=dict(t)
        if op in ('accept','reject','correct','move'):
            e=c.execute('select * from events where id=? and task=?',(eid,task_id)).fetchone()
            if not e or e['decision'] in ('已排除','已更正'):
                raise ValueError('该事件已处理')
            if op=='accept':
                if e['decision']!='待确认':
                    raise ValueError('请先核对当前状态')
                proposal=json.loads(e['proposal'])
                if e['kind']!='个人承诺' or proposal.get('owner')!='我' or '我' not in json.loads(e['actors']):
                    # 只核对本机对群聊的理解，团队决定依然单列待核
                    c.execute("update events set decision='已核对 · 待团队确认' where id=?",(eid,))
                else:
                    c.execute("update events set decision='已确认' where id=?",(eid,))
                    from relay.domain.personal import confirm
                    confirm(c,task_id,eid,proposal)
                    enqueue(c,eid)
            elif op=='move':
                if target==task_id or not c.execute('select id from tasks where id=?',(target,)).fetchone():
                    raise ValueError('请指定另一项工作')
                c.execute('update events set task=? where id=?',(target,eid))
                c.execute('update tasks set ver=ver+1,updated=? where id=?',(now(),target))
                c.execute("update outbox set state='已失效' where event=?",(eid,))
            else:
                if op=='correct' and not text.strip():
                    raise ValueError('请填写更正内容')
                c.execute('update events set decision=? where id=?',('已排除' if op=='reject' else '已更正',eid))
                c.execute("update outbox set state='已失效' where event=?",(eid,))
                if op=='correct':
                    new=c.execute("""insert into events(fingerprint,task,kind,fact,refs,actors,proposal,decision,created,revision)
                    values(?,?,'本人纠错',?,?,?,'{}','已确认',?,?)""",
                    (digest(eid,ver,text),task_id,f'更正事件 {eid} · '+text[:400],e['refs'],e['actors'],now(),ver+1)).lastrowid
                    enqueue(c,new)
            if op in ('reject','correct','move'):
                last=c.execute("""select * from events where task=? and decision in ('已记录','已确认')
                                  order by id desc limit 1""",(task_id,)).fetchone()
                c.execute("update tasks set summary=? where id=?",
                          (last['fact'] if last else '现有依据已撤回',task_id))
            from relay.domain.books import invalidate
            invalidate(c,task_id)
            if op=='move':
                invalidate(c,target)
        elif op=='personal':
            raise ValueError('请刷新工作台，从个人待办中更新进度')
        else:
            raise ValueError('操作无效')
        c.execute('update tasks set ver=ver+1,updated=? where id=?',(now(),task_id))
        after=dict(c.execute('select * from tasks where id=?',(task_id,)).fetchone())
        c.execute('insert into audit(task,event,operation,before,after,created) values(?,?,?,?,?,?)',
                  (task_id,eid,op,dump(before),dump(after),now()))
        put(c,'revision',get(c,'revision',0)+1)
        return after
