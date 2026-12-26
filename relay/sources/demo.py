"""单独的离线虚构样本。只有用户选择体验时才生成。"""
import datetime as dt
import json
import uuid
from relay import ROOT
from relay.domain import commit, books
from relay.analysis.overview import prepare
from relay.analysis.daily import collect,validate
from relay.domain.overview import publish
from relay.sources.importer import unpack,describe,ingest
from relay.store import BASE,atomic,home,project,rows,transaction,get,put,setting,digest

# 工作线，任务书，个人分组，行动，父任务
TASKS=[
 ('黑客松报名','提交报名表','wait','等待同伴核对报名表与演示授权',0),
 ('参赛准备','核实场地和设备','','',0),
 ('赛题研究','核对双赛道要求','','',0),
 ('参赛产品开发','打通项目记忆流程','','',0),
 ('参赛产品开发','实现冲突检测与人工裁决','do','细化冲突提示与人工裁决交互',4),
 ('产品规划','明确参赛产品定位','','',0),
 ('产品规划','细化产品服务与工作流程','decide','核对场景细化和交接信息同步职责',6),
 ('产品规划','设计插件与网页产品形态','decide','核对职责范围 · 继续修改界面并核对展示效果',6),
 ('产品规划','调研任务管理界面设计','decide','同步参考截图和分层原型并把关简洁度',8),
 ('参赛产品开发','完善误判任务的云端同步方案','decide','完善误判任务的云端同步方案',4),
 ('产品规划','准备产品定位讨论稿','wait','等待团队反馈产品定位讨论稿',6),
 ('赛事交付','准备演示文稿','','',0),
 ('项目协作','核对资料库访问权限','','',0),
 ('联调验证','核对演示环境','','',0)]
# 发言所在日，任务，事件种类，本人发言，消息原文
STEPS=[
 (0,1,'建议',0,'建议小禾整理报名表，先确认参赛名单'),
 (0,2,'进度',0,'已登记参赛设备，投屏效果待测'),
 (0,6,'进度',0,'初步选定跨团队交接场景，待访谈核实'),
 (0,13,'进度',0,'已收集资料库协作账号，邀请待核'),
 (1,1,'进度',1,'我来做报名表，今天先核对参赛名单'),
 (1,3,'进度',0,'已整理双赛道适配方案，兼容性待核'),
 (1,4,'进度',0,'已验证消息导入原型，真实联调待验'),
 (1,6,'进度',0,'访谈已完成，需补充临时交接流程'),
 (1,13,'进度',0,'已发出资料库邀请，访问权限待核'),
 (2,1,'交付',1,'我已提交报名表，请同伴核对使用授权'),
 (2,4,'进度',0,'已分享信息归纳与存储方案，实施待核'),
 (2,8,'进度',0,'已分享首页原型，浏览顺序待讨论'),
 (2,12,'进度',0,'已列出演示大纲，开场先展示交接问题'),
 (3,1,'进度',0,'报名表只可用于内部演示，公开授权待核'),
 (3,7,'分工',0,'拟请小禾细化场景并同步交接信息，分工待核'),
 (3,11,'交付',1,'我已发出产品定位讨论稿，等待大家反馈'),
 (3,14,'进度',0,'已复现断网场景，恢复后的数据待核对'),
 (3,12,'进度',0,'已整理产品故事笔记，演示时长待核'),
 (4,5,'自报',1,'我负责冲突检测，正在细化人工裁决交互'),
 (4,8,'分工',0,'拟请小禾继续修改界面并核对效果，分工待核'),
 (4,9,'分工',0,'拟请小禾同步参考截图和分层原型，职责待核'),
 (4,12,'进度',0,'已确定内部演示顺序，需等待联调报告才能录屏'),
 (4,13,'进度',0,'已开放纪要目录，原始文件权限待核'),
 (5,4,'交付',0,'已提交离线原型，云端纠错同步待评估'),
 (5,10,'分工',0,'拟请小禾完善误判任务的同步方案，职责待核'),
 (5,2,'进度',0,'已预约研修室，答辩讨论时段待核'),
 (5,14,'交付',0,'已提交联调报告，演示录屏需要此报告'),
 (6,14,'进度',0,'离线重试结果已记录，异常提示待复查'),
 (6,12,'进度',0,'答辩页仍在修改，收尾范围待核'),
 (6,12,'进度',0,'已分享演示提纲，建议先讲用户痛点'),
 (6,4,'进度',0,'内置助手已可见，功能与联调验收待核'),
 (6,13,'进度',0,'会议纪要已归档，协作目录待复查')]


def sample(today):
    doc=dict(account='demo-me',conversation=dict(username='hack-demo@chatroom',name='AI 校园黑客松'),messages=[])
    for i,(day,tid,kind,mine,text) in enumerate(STEPS,1):
        when=dt.datetime.combine(today-dt.timedelta(days=6-day),dt.time(0,i))
        if day==6:
            when=min(when,dt.datetime.now())
        item=dict(serverIdStr=str(9000+i),createTime=int(when.timestamp()),senderUsername='demo-me' if mine else 'demo-lin',
                  senderDisplayName='小禾' if mine else '小林',isSent=bool(mine),renderType='text',content=text)
        if i==10:
            item.update(renderType='file',offlineMedia=['附件/报名表.txt'])
        doc['messages'].append(item)
    return doc


def example(reset=False):
    with project('demo2'):
        if (home()/'relay.sqlite3').exists() and setting('demo_ready') and not reset:
            atomic(BASE/'active','demo2')
            return
        if home().exists():
            home().rename(BASE/('example-backup-'+uuid.uuid4().hex))
        pack=unpack([('demo.zip',(ROOT/'examples'/'示例群聊.zip').read_bytes())])
        for item,raw in zip(next(iter(pack[0].values()))['items'],sample(dt.date.today())['messages'],strict=True):
            item['ts']=item['raw']['createTime']=raw['createTime']
            item['day']=dt.date.fromtimestamp(item['ts']).isoformat()
        g=describe(pack)[0]
        ingest(pack,dict(group=g['id'],me=g['suggest'],first=g['first'],last=g['last']),demo=True)
        seed()


def seed():
    with transaction() as c:
        batch=rows(c,'select * from messages order by id')
        version=get(c,'revision',0)
    events=[]
    for i,(_,t,k,mine,fact) in enumerate(STEPS,1):
        area,title,bucket,action,parent=TASKS[t-1]
        events.append(dict(task_id=0,title=title,area=area,kind=k,fact=fact,refs=[i],
                   actors=['我'] if mine or k=='分工' else [],owner='我' if mine else '',
                   action=action or title,due='',remember=False,used_memory=False))
    commit(batch,dict(events=events,media=[]),version)
    with transaction() as c:
        tasks={r['title']:r['id'] for r in rows(c,'select * from tasks')}
        tid=lambda t:tasks[TASKS[t-1][1]]
        plans=[]
        lines={}
        facts=[]
        for t,(area,title,bucket,action,parent) in enumerate(TASKS,1):
            ids=[i for i,s in enumerate(STEPS,1) if s[1]==t]
            last=ids[-1]
            ref=next((i for i in reversed(ids) if STEPS[i-1][3] or STEPS[i-1][2]=='分工'),last)
            links=[]
            if parent:
                links.append(dict(kind='parent',target=tid(parent),events=[ids[0]],reason='属于'+TASKS[parent-1][1]))
            if t==12:
                links.append(dict(kind='requires',target=tid(14),events=[22],reason='录屏需要联调报告'))
            fields=[dict(key=k,text=v,events=[r]) for k,v,r in [('goal',title,ids[0]),('progress',STEPS[last-1][4],last),
                      ('next',action or STEPS[last-1][4],ref),('requirements',STEPS[ids[0]-1][4],ids[0])]]
            actions=[dict(scope='执行',bucket=bucket,title=action,reason=STEPS[ref-1][4],events=[ref])] if bucket else []
            plans.append(dict(task=tid(t),fields=fields,actions=actions,links=links))
            line=lines.setdefault(area,dict(name=area,reason=area,tasks=[],events=[]))
            line['tasks'].append(tid(t))
            line['events'].append(ids[0])
        books.apply_books(c,plans,{str(r['id']):r['ver'] for r in rows(c,'select * from tasks')})
        payload=prepare(c)
        for i,(_,t,k,_,text) in enumerate(STEPS,1):
            area,title=TASKS[t-1][:2]
            impacts=[dict(line=area,phrase=text,short=text,evidence=[],requires=0,condition='',needs='')]
            if i==27:
                impacts.append(dict(line='赛事交付',phrase='联调报告已提交，录屏条件待核',short='录屏条件待核',
                       evidence=[22,27],requires=tid(12),condition='录屏需要联调报告',needs='提交'))
            facts.append(dict(task=tid(t),item=title+(' · 提纲' if i==30 else ''),action=text,events=[i],refs=[i],
                 happened='',effective='',kind={'分工':'待核','建议':'讨论','进度':'进展'}.get(k,k),
                 version='',result=text,detail=text,impacts=impacts))
    publish(payload,dict(lines=list(lines.values()),facts=facts,ignored=[],proposals=[]))
    with transaction() as c:
        saved={}
        for day,records in collect(c).items():
            topics=[]
            for i,r in enumerate(records.values(),1):
                text=r['text']
                topics.append(dict(lines=[dict(ids=[i],phrase=text,short=text,level='成果' if r['kind']=='交付' else '进展')]))
            saved[day]=dict(signature=digest(records),cards=validate(records,dict(topics=topics)))
        put(c,'overview_daily',saved)
        put(c,'demo_ready',True)
