"""已有任务按版本增量整理。未生效的提议保留为线索。"""
import contextlib
from relay.analysis.books import generate,prepare_books
from relay.domain.books import apply_books
from relay.store import check,db,progress,transaction


def refresh():
    with contextlib.closing(db()) as c:
        remaining=[x[0] for x in c.execute("""select t.id from tasks t left join task_books b on t.id=b.task
                        where b.task_version is null or b.task_version<>t.ver order by t.id""")]
    for offset in range(0,len(remaining),12):
        check()
        group=remaining[offset:offset+12]
        progress('整理任务书',f'核对 {len(group)} 项工作的关系和个人行动')
        with contextlib.closing(db()) as c:
            c.execute('begin')
            payload=prepare_books(c,group)
            versions={str(t['id']):t['ver'] for t in payload['tasks'] if t['id'] in group}
        result=generate(payload)
        with transaction() as c:
            if len(result)!=len(group) or {b['task'] for b in result}!=set(group):
                raise ValueError('任务书编号与本次请求不一致')
            for book in result:
                allowed={e['E'] for e in payload['events'] if e['task']==book['task']}
                if any(not v['events'] or set(v['events'])-allowed for k in ('actions','fields','links') for v in book[k]):
                    raise ValueError('任务书引用的证据超出了对应工作范围')
            n=apply_books(c,result,versions)
        if n!=len(group):
            raise RuntimeError('部分任务依据已变化，下一轮继续整理')
