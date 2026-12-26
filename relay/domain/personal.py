"""个人记录以本机绑定账号为主体。用户操作只影响个人表。"""
import json
import re
from relay.store import binding,digest,dump,get,put,now,transaction

OPEN=('do','decide','wait','later')
EXECUTION=('do','wait','later')
REVIEW={'follow':'do','unrelated':'removed'}
SCOPES=('执行','核对','验收','协作','跟进')


def person(c):
    b=binding(c)
    if not b.get('account') or not b.get('username'):
        raise ValueError('请先核对本机账号和目标群')
    return digest(b['account'],b['username'])


def clean_title(s):
    return re.sub(r'^(我可以|你可以|本人可以|建议我|建议你|你需要|我需要)(先)?','',s.strip()).strip()[:200]


def latest(c,task,scope):
    return c.execute("""select * from personal_actions where person=? and task=? and scope=?
                        order by cycle desc limit 1""",(person(c),task,scope)).fetchone()


def save(c,task,scope,bucket,title,reason,events,origin,*,previous=None,due='',op='derive'):
    owner=person(c)
    title=clean_title(title)
    if not title or scope not in SCOPES or bucket not in (*OPEN,'done','removed','retired'):
        raise ValueError('请选择行动分组并填写具体内容')
    if bucket in OPEN:
        conflict=c.execute("""select 1 from personal_actions where person=? and task=? and scope=?
                           and bucket in ('do','decide','wait','later') and id!=?""",
                           (owner,task,scope,previous['id'] if previous else 0)).fetchone()
        if conflict:
            raise ValueError('已有同一职责的行动，请直接更新')
    fields=(bucket,title,reason[:300],dump(sorted(set(events))),origin,now(),due)
    if previous:
        aid=previous['id']
        c.execute("""update personal_actions set bucket=?,title=?,reason=?,evidence=?,origin=?,updated=?,due=?,
                      ver=ver+1 where id=? and person=?""",(*fields,aid,owner))
    else:
        prior=latest(c,task,scope)
        cycle=prior['cycle']+1 if prior else 1
        aid=c.execute("""insert into personal_actions(bucket,title,reason,evidence,origin,updated,due,person,task,scope,cycle)
                       values(?,?,?,?,?,?,?,?,?,?,?)""",(*fields,owner,task,scope,cycle)).lastrowid
    result=dict(c.execute('select * from personal_actions where id=?',(aid,)).fetchone())
    c.execute("insert into action_log(person,action,task,operation,before,after,created) values(?,?,?,?,?,?,?)",
              (owner,aid,task,op,dump(dict(previous) if previous else {}),dump(result),now()))
    put(c,'personal_revision',get(c,'personal_revision',0)+1)
    result.pop('person')
    return result


def change(task,ver,op,aid=0,av=0,text='',bucket='',scope='',due='',decision=''):
    with transaction() as c:
        t=c.execute('select ver from tasks where id=?',(task,)).fetchone()
        if not t or ver!=t[0]:
            raise ValueError('任务书发生变化，请刷新后核对')
        if decision and op!='review_personal':
            raise ValueError('请单独提交核对结果')
        if op=='add_personal':
            if bucket not in EXECUTION:
                raise ValueError('请选择行动状态')
            return save(c,task,scope,bucket,text,'本人主动加入',[],'user',due=due,op=op)
        a=c.execute('select * from personal_actions where id=? and person=? and task=?',(aid,person(c),task)).fetchone()
        if not a or av!=a['ver']:
            raise ValueError('个人行动已变化，请刷新后再操作')
        if op=='review_personal':
            if a['bucket']!='decide':
                raise ValueError('这项行动已核对，请刷新后查看')
            if decision not in REVIEW or any((text,bucket,scope,due)):
                raise ValueError('请单独选择由我跟进或与我无关')
            bucket=REVIEW[decision]
        elif a['bucket']=='decide':
            raise ValueError('请先核对这项工作是否由你跟进')
        elif op=='restore_personal':
            if a['bucket'] not in ('done','removed'):
                raise ValueError('只有已完成或移出的行动可以恢复')
            last=c.execute("""select before from action_log where action=? and person=?
                              order by id desc limit 1""",(aid,a['person'])).fetchone()
            bucket='decide' if last and json.loads(last[0]).get('bucket')=='decide' else 'do'
        elif a['bucket'] not in EXECUTION:
            raise ValueError('该行动已结束')
        elif op=='finish_personal':
            bucket='done'
        elif op=='remove_personal':
            bucket='removed'
        elif op!='edit_personal' or bucket not in EXECUTION:
            raise ValueError('请选择行动状态')
        editing=op=='edit_personal'
        return save(c,task,a['scope'],bucket,text if editing else a['title'],
                    a['reason'],json.loads(a['evidence']),'user',previous=a,
                    due=due if editing else a['due'],op=op)


def confirm(c,task,event,proposal):
    """判定过的个人承诺进入本人执行清单，项目负责人和期限保持原值。"""
    a=latest(c,task,'执行')
    if a and a['bucket'] in OPEN and a['origin']=='user':
        raise ValueError('已有本人维护的执行行动，请先核对当前行动')
    save(c,task,'执行','do',proposal.get('action') or '核对承诺的下一步','本人确认的个人承诺',
         [event],'confirmed',previous=a if a and a['bucket'] in OPEN else None,due=proposal.get('due',''))


def drop_stale(c,task,valid,keep=None):
    for a in c.execute("""select * from personal_actions where task=? and person=?
                          and bucket in ('do','decide','wait','later')""",(task,person(c))).fetchall():
        evidence=set(json.loads(a['evidence']))
        revoked=not evidence.issubset(valid)
        obsolete=keep is not None and a['scope'] not in keep and a['origin']=='agent'
        if not revoked and not obsolete:
            continue
        manual=a['origin']=='user'
        save(c,task,a['scope'],a['bucket'] if manual else 'retired',a['title'],
             '原依据已变化，保留本人记录' if manual else '依据已变更',list(evidence & valid),
             a['origin'],previous=a,due=a['due'],op='invalidate')


def mentioned(c,event):
    """昵称线索只供本人核对，要求在绑定账号中唯一且原始引用确有此称呼。"""
    me=binding(c).get('account')
    names=c.execute("""select distinct actor,json_extract(raw,'$.senderDisplayName') label
                       from messages where actor!=''""").fetchall()
    handles={s for a,label in names if a==me for s in re.findall(r'[一-龥]{2,8}',label or '')}
    for s in handles-{'本人','微信用户','同学','群主','管理员','老师','同学们','大家'}:
        if s not in event['fact'] or any(s in (label or '') and actor!=me for actor,label in names):
            continue
        if c.execute("""select 1 from messages where id in (select value from json_each(?))
                      and (instr(body,?)>0 or instr(material,?)>0)""",(event['refs'],s,s)).fetchone():
            return s
    return ''


def derive(c,task,items,events):
    """模型建议需要本人的发言或被明确点名的分工支撑。仅有 owner 推断不够。"""
    permitted={}
    for item in items:
        scope=item['scope']
        bucket=item['bucket']
        ids=set(item['events'])
        if not ids or not ids.issubset(events) or scope not in SCOPES or bucket not in OPEN:
            continue
        support=[events[i] for i in sorted(ids)]
        direct=[e for e in support if '我' in e['actors'] and e['kind'] in ('分工','个人承诺','验收','交付','进度','自报')]
        handle=next((h for e in support if (h:=mentioned(c,e))), '') if bucket=='decide' else ''
        if not direct and not handle:
            continue
        sent=[e for e in direct if e['sent']]
        assignment=[e for e in direct if e['kind'] in ('分工','个人承诺','验收')]
        if bucket=='wait' and not any(e['kind'] in ('交付','进度','自报','个人承诺') for e in sent):
            continue
        if scope=='验收' and not any('验收' in e['fact'] for e in assignment):
            continue
        if bucket=='decide' and not handle and not any(e['decision']=='待确认' for e in assignment):
            continue
        if handle:
            item={**item,'reason':f'群昵称「{handle}」与纪要对应，请核对后再决定是否承接。'}
        if bucket in ('do','later') and not any(e['decision']=='已确认' or
                  (e['kind'] in ('进度','自报') and e['sent'] and re.search('我.{0,8}(负责|接手|承接|来做|将)',e['fact']))
                  for e in direct):
            if not any(e['decision']=='待确认' for e in assignment):
                continue
            bucket='decide'
            item={**item,'title':'核对职责范围 · '+clean_title(item['title'])}
        if bucket=='decide':
            item={**item,'title':re.sub(r'^核对本人是否(负责|继续)?','',item['title'])}
        if not clean_title(item['title']):
            continue
        if scope in permitted:
            permitted[scope]['ids'].update(ids)
        else:
            permitted[scope]=dict(item,bucket=bucket,ids=ids)
    drop_stale(c,task,set(events),set(permitted))
    for scope,item in permitted.items():
        a=latest(c,task,scope)
        if a and a['bucket'] in OPEN and a['origin']!='agent':
            continue
        if a and a['bucket'] in ('done','removed'):
            if max(item['ids'])<=max(json.loads(a['evidence']) or [0]) or not json.loads(a['evidence']):
                continue
        if a and a['bucket'] in OPEN and a['bucket']==item['bucket'] and json.loads(a['evidence'])==sorted(item['ids']) and a['title']==clean_title(item['title']):
            continue
        save(c,task,scope,item['bucket'],item['title'],item['reason'],item['ids'],'agent',
             previous=a if a and a['bucket'] in OPEN else None)
