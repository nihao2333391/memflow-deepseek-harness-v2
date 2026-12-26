"""在已有事件和个人行动上生成任务书的阅读视图，不回写历史记录。"""
import datetime as dt
import re
import json
from relay.store import home, digest

def CACHE(): return home()/'reading-v2.json'


def reading_key(task,version,fields):
    return digest('reading-v2',task,version,fields)


def cached():
    try:
        data=json.loads(CACHE().read_text(encoding='utf8'))
        return data if isinstance(data,dict) else {}
    except (OSError, ValueError):
        return {}

PRIORITY=re.compile(r'优先级|优先顺序|排在.{1,30}之[前后]|优先于|优先做')
DONE=re.compile(r'^(?:本人|团队|项目组|[\u4e00-\u9fff]{2,4})?已(?:经)?(?:反馈|提供|共享|发送|提交|分享|上传|确认|完成|发布|交付|形成|合并|提出|有)')
PROGRESS=re.compile(r'已|正在|进行中|完成了|交付了|等待|卡在|受阻|暂缓|暂时|推迟|尚未')
UNCERTAIN=re.compile(r'可能|暂定|未定|未约定|待定|建议|拟定|预计|希望|争取|计划|目标|或许|待确认|个人意向|尚未')
DATE=re.compile(r'(?<!\d)(\d{4})[-年./](\d\d?)[-月./](\d\d?)(?:日)?(?!\d)')


def due_date(text):
    """只使用有明确年份的单个日期。相对时间应在整理消息时结合原始时间换算。"""
    dates=DATE.findall(text or '')
    if len(dates)!=1 or UNCERTAIN.search(text):
        return None
    try:
        return dt.date(*map(int,dates[0]))
    except ValueError:
        return None


def attention(task,actions,today):
    active=[a for a in actions if a['bucket'] in ('do','decide')]
    if not active or task['status']=='已完成':
        return ''
    fields=task['book']
    valid={e['id']:e for e in task['events'] if e['decision'] in ('已确认','已记录')}
    def supported(key):
        f=fields.get(key)
        if not task['book_current'] or not f or not f['events'] or not set(f['events'])<=valid.keys():
            return ''
        return f['text']
    for a in active:
        if a['bucket']=='do':
            if supported('blocked'):
                return supported('blocked')
            day=due_date(supported('deadline'))
            if day:
                remaining=(day-today).days
                if remaining<=1:
                    when=('今天','明天')[remaining] if remaining>=0 else '已过期，请核对进度'
                    return f'交付期限{"在" if remaining>=0 else ""}{when}，{a["title"].rstrip("。")}。'
        if supported('decision') and not re.search('昵称|核实身份|核对分工',a.get('reason','')):
            return supported('decision')
    return ''


def reading(task,actions,today):
    fields=task['book']
    def text(key):
        return fields.get(key,{}).get('text','').strip()
    progress=text('progress')
    priority=text('priority')
    if PRIORITY.search(progress):
        priority=priority or progress
        progress=''
    result=text('result')
    if DONE.search(result):
        progress=progress or result
        result=''
    if not PROGRESS.search(progress):
        progress=''
    # 保留原文中的指示和选项，仅按句子或明确列举的步骤拆分。
    steps=[]
    for section in (text('requirements'),result):
        for line in re.split(r'[。；\n]+',section):
            line=re.sub(r'^\s*\d+[、.．]\s*','',line.strip())
            if line and line not in steps and line!=text('goal').rstrip('。'):
                steps.append(line)
    return {'goal':text('goal'),'steps':steps,'priority':priority,'progress':progress,
            'notice':attention(task,actions,today)}
