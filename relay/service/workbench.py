"""网页与两个插件入口共用的数据范围和人工操作。"""
import contextlib
import re
from pathlib import Path
from dataclasses import dataclass, fields
from relay.domain import edit, personal, books
from relay.service.views import snapshot,evidence
from relay.store import files, db
from relay.store.overview import access, permitted


@dataclass
class Action:
    op: str
    task: int = 0
    ver: int = 0
    eid: int = 0
    text: str = ''
    status: str = ''
    decision: str = ''
    target: int = 0
    action_id: int = 0
    action_ver: int = 0
    scope: str = ''
    due: str = ''
    proposal_id: int = 0
    base_revision: int = 0
    operation_id: str = ''

    def __post_init__(self):
        for f in fields(self):
            value=getattr(self,f.name)
            if type(value)!=f.type or (isinstance(value,str) and len(value)>dict(due=80,operation_id=90).get(f.name,500)):
                raise ValueError('输入格式或长度有误')


PERSONAL = {'review_personal','add_personal','edit_personal','finish_personal','remove_personal','restore_personal'}
RELATIONS = {'set_link','hide_link'}
EVENTS = {'accept','reject','correct','move'}


def save(a):
    if a.op=='review_line':
        from relay.domain.overview import review
        return review(a)
    if a.op in PERSONAL:
        return personal.change(a.task,a.ver,a.op,a.action_id,a.action_ver,a.text,a.status,a.scope,a.due,a.decision)
    if a.op in RELATIONS:
        return books.edit_link(a.task,a.ver,a.target,a.status,a.op,a.text,a.action_ver)
    if a.op in EVENTS:
        return edit(a.task,a.ver,a.op,eid=a.eid,text=a.text,status=a.status,target=a.target)
    raise ValueError('请选择可处理的工作事项')


def state(compact):
    data = snapshot(True)
    if not compact:
        return data
    fields = ('project','personal_revision','book_revision','revision','source','latest','access_revision',
              'notice_day','checked','paused','run','last_analysis')
    return {'status':{k:data['status'][k] for k in fields},'tasks':[],
            'actions':[{k:v for k,v in a.items() if k not in ('evidence','refs')} for a in data['actions']]}


def review_excerpt(text,title,handle):
    """按原文段落挑选摘录，优先同时提到姓名和行动的原句。"""
    terms={title[i:i+2] for i in range(len(title)-1) if title[i:i+2].isalnum()}
    # 纪要表格里同一个人的多条职责会用带圈序号换行。
    parts=re.split(r'\n(?!\s*[②-⑳])',text)
    best=(-1,'')
    for part in parts:
        line=part.strip()
        if not line:
            continue
        hit=line.find(handle) if handle else -1
        # 长段只比较实际展示区间，避免片段与命中内容脱节。
        starts={max(0,hit-65)} if hit>=0 else range(0,len(line),180)
        for start in starts:
            clip=line[start:start+230]
            overlap=sum(term in clip for term in terms)
            score=(4 if hit>=0 else 0)+overlap
            if score>best[0]:
                best=score,('…' if start else '')+clip+('…' if start+230<len(line) else '')
    return best


def review_context(aid):
    """只从本机绑定身份的待核行动回查同任务的有效依据。"""
    data=state(False)
    a=next((x for x in data['actions'] if x['id']==aid and x['bucket']=='decide'),None)
    if not a:
        raise ValueError('待核行动已变化，请刷新后查看')
    task=next(t for t in data['tasks'] if t['id']==a['task'])
    events=[{'id':e['id'],'fact':e['fact'],'refs':e['refs']} for e in task['events']
            if e['id'] in a['evidence'] and e['decision'] not in ('已排除','已更正')]
    messages=[]
    # 纪要可能是整份文档。优先截取提到本人昵称的段落。
    handle=a['reason'].partition('「')[2].partition('」')[0]
    for m in evidence(a['refs'],True):
        text='\n'.join(x.strip() for x in (m['body'],m['material']) if x and x.strip())
        score,excerpt=review_excerpt(text,a['title'],handle)
        messages.append((score,dict(id=m['id'],name=m['name'],time=m['time'],kind=m['kind'],text=excerpt)))
    messages=[m for _,m in sorted(messages,key=lambda pair:-pair[0])]
    return dict(task=a['task'],ver=a['task_ver'],action_ver=a['ver'],events=events,messages=messages)


def image_path(mid):
    with contextlib.closing(db()) as c:
        if not permitted(access(c),mid):
            raise ValueError('原图访问受限')
        row = c.execute("select path from messages where kind='image' and id=?",(mid,)).fetchone()
    if row and row[0]:
        path = Path(row[0]).resolve()
        if path.is_relative_to((files()/'图片').resolve()) and path.is_file():
            return path
    raise ValueError('原图暂不可用')
