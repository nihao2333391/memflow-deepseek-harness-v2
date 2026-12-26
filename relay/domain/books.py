"""任务书是可追溯的工作摘要。关系与个人清单各有独立版本。"""
import json
from relay.store import binding,dump,get,now,put,rows,transaction
from relay.domain import personal

FIELDS=('goal','result','requirements','roles','deadline','acceptance','progress','next','priority','blocked','decision')
VALID="decision not in ('已排除','已更正')"


def evidence(c,task):
    me=binding(c).get('account')
    items=rows(c,f'select * from events where task=? and {VALID}',task)
    output={}
    for e in items:
        ids=json.loads(e['refs'])
        actors=[r[0] for r in c.execute('select actor from messages where id in (select value from json_each(?))',(e['refs'],))]
        if not ids or len(actors)!=len(set(ids)):
            continue
        output[e['id']]={**e,'actors':json.loads(e['actors']),'sent':bool(me and me in actors)}
    return output


def valid_link(c,task,target,kind):
    if task==target or kind not in ('parent','requires','related'):
        return False
    if c.execute('select count(*) from tasks where id in (?,?)',(task,target)).fetchone()[0]!=2:
        return False
    if kind=='related':
        return True
    # A 的父项为 B 时，B 的交付需要 A。前置工作与父子边统一方向检查循环。
    start,end=(target,task) if kind=='parent' else (task,target)
    return not c.execute("""with recursive links(a,b) as (
            select task,target from task_edges where kind='requires' and origin!='hidden'
            union select target,task from task_edges where kind='parent' and origin!='hidden'
            ), descendants(id) as (select ? union select b from links join descendants on links.a=descendants.id)
            select 1 from descendants where id=?""",(end,start)).fetchone()


def add_link(c,task,target,kind,reason,ids,origin):
    if not valid_link(c,task,target,kind):
        return False
    if kind=='parent' and c.execute("""select 1 from task_edges where kind='parent' and
            task=? and target<>? and origin!='hidden'""",(task,target)).fetchone():
        return False
    if kind=='related' and c.execute("""select 1 from task_edges where kind='related' and
            task=? and target=?""",(target,task)).fetchone():
        return False
    if origin=='agent' and c.execute("""select 1 from task_edges where task=? and target=?
            and (origin!='hidden' or kind=?)""",(task,target,kind)).fetchone():
        return False
    c.execute('insert or replace into task_edges values(?,?,?,?,?,?)',
              (task,target,kind,reason[:180],dump(ids),origin))
    return True


def edit_link(task,ver,target,kind,op,text,relation_ver):
    with transaction() as c:
        t=c.execute('select ver from tasks where id=?',(task,)).fetchone()
        if not t or t[0]!=ver or get(c,'book_revision',0)!=relation_ver:
            raise ValueError('任务关系已变化，请刷新后再核对')
        if op=='hide_link':
            if not c.execute("""update task_edges set origin='hidden' where task=? and target=?
                                and kind=? and origin!='hidden'""",(task,target,kind)).rowcount:
                raise ValueError('关系已变化，请重新核对')
        else:
            if kind=='parent':
                c.execute("update task_edges set origin='hidden' where kind='parent' and task=?",(task,))
            if not text.strip() or not add_link(c,task,target,kind,text.strip(),[],'user'):
                raise ValueError('请写明原因并检查关系是否重复或形成循环')
        put(c,'book_revision',relation_ver+1)
        return {'ok':True}


def apply_books(c,books,versions):
    if get(c,'paused',False):
        raise ValueError('整理已暂停')
    fresh={}
    for book in books:
        task=book['task']
        current=c.execute('select ver from tasks where id=?',(task,)).fetchone()
        if not current or versions.get(str(task))!=current[0] or task in fresh:
            continue
        ev=evidence(c,task)
        fields={}
        for f in book['fields']:
            ids=sorted(set(f['events']))
            if f['key'] not in FIELDS or not ids or not set(ids).issubset(ev) or not f['text'].strip():
                continue
            fields[f['key']]={'text':f['text'].strip()[:260],'events':ids}
        if not fields and ev:
            continue
        c.execute('insert or replace into task_books values(?,?,?,?)',(task,current[0],dump(fields),now()))
        c.execute("delete from task_edges where task=? and origin='agent'",(task,))
        personal.derive(c,task,book['actions'],ev)
        fresh[task]=(book,ev)
    # 先建立树，再添加跨分支关系。用户手工维护的边优先。
    for kind in ('parent','requires','related'):
        for task,(book,ev) in fresh.items():
            for link in book['links']:
                ids=sorted(set(link['events']))
                if link['kind']==kind and ids and set(ids).issubset(ev) and link['reason'].strip():
                    add_link(c,task,link['target'],kind,link['reason'],ids,'agent')
    if fresh:
        put(c,'book_revision',get(c,'book_revision',0)+1)
    return len(fresh)


def invalidate(c,task):
    """只撤销引用已离开当前任务的依据，保留手工关系。"""
    valid=set(evidence(c,task))
    personal.drop_stale(c,task,valid)
    for link in rows(c,"select * from task_edges where origin='agent' and task=?",task):
        if not set(json.loads(link['evidence'])).issubset(valid):
            c.execute('delete from task_edges where task=? and target=? and kind=?',(task,link['target'],link['kind']))
    put(c,'book_revision',get(c,'book_revision',0)+1)
