"""stdio MCP 服务器。工作台和只读工具共享当前项目标识。"""
import json
import os
import sys

from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from relay.store import URL, init, active, project, home
from relay.service.views import snapshot

TASK={'task_id':{'type':'integer','description':'工作编号'}}
EVENT={**TASK,'event_id':{'type':'integer','description':'变更事件编号'}}


def spec(name,description,props=None,required=()):
    return dict(name=name,description=description,inputSchema={'type':'object','properties':props or {},
                'required':list(required),'additionalProperties':False},
                annotations={'readOnlyHint':True,'destructiveHint':False,'openWorldHint':name=='recall_work'})


TOOLS=[spec('get_sync_status','接力来源、时间、后台和记忆状态'),
       spec('list_my_work','默认仅我的独立行动，按执行、判断、等待和稍后分组。all 显示项目树，pending 显示团队待核',
            {'scope':{'type':'string','enum':['mine','all','pending']},'query':{'type':'string'}}),
       spec('get_work_context','按编号查询任务书、父子和前置关系、个人行动、版本与依据',TASK,TASK),
       spec('preview_change','预览变更并返回本机工作台的核对链接',EVENT,EVENT),
       spec('confirm_change','只核对来自工作台的本人操作回执，工具本身无法批准变更',EVENT,EVENT),
       spec('recall_work','向已启用的项目 MemoraX 查询历史背景，仅用作线索',
            {'query':{'type':'string'}},['query'])]

def app_url(path='/'):
    return URL+'/?project='+home().name+'#'+path.lstrip('/')


def invoke(name,a):
    if home().name=='start' or not (home()/'relay.sqlite3').exists():
        return {'project':'尚未选择项目','url':URL,'next':'在 DSH 左侧打开接力 MemFlow，选择立即体验或接入自己的微信群'}
    data=snapshot()
    stats=data['status']
    stats['url']=app_url()
    for task in data['tasks']:
        task['url']=app_url('/task/'+str(task['id']))
    for action in data['actions']:
        action['url']=app_url('/task/'+str(action['task']))
    if name=='get_sync_status':
        return stats
    if name=='recall_work':
        from relay.memory import search
        return {'context':search(a['query']) or '项目记忆未配置、不可用或没有相关命中','verified':False}
    if name in ('list_my_work','open_workbench'):
        scope=a.get('scope','mine')
        query=a.get('query','').casefold()
        if scope=='mine':
            from relay.domain.personal import OPEN
            actions=[r for r in data['actions'] if r['bucket'] in OPEN and
                     query in json.dumps(r,ensure_ascii=False).casefold()]
            group={'do':'需要我做','decide':'需要我判断','wait':'正在等待','later':'稍后处理'}
            for r in actions:
                r['group']=group[r['bucket']]
            tasks=[{'id':t['id'],'title':t['title'],'ver':t['ver'],'mine':True,'url':t['url'],
                    'action':next(r['title'] for r in actions if r['task']==t['id'])}
                   for t in data['tasks'] if any(r['task']==t['id'] for r in actions)]
            return {'status':{k:stats[k] for k in ('project','source','latest','url','revision','personal_revision')},
                    'actions':actions,'tasks':tasks}
        tasks=[]
        for t in data['tasks']:
            if scope=='pending' and not t['pending']:
                continue
            if query and query not in json.dumps(t,ensure_ascii=False).casefold():
                continue
            tasks.append({k:t[k] for k in ('id','title','ver','area','parent','children','before','after','related',
                                          'path','status','pending','mine','url','rollup')})
        return {'status':stats,'tasks':tasks}
    t=next(x for x in data['tasks'] if x['id']==a['task_id'])
    if name=='get_work_context':
        refs=sorted({i for e in t['events'] if e['decision'] not in ('已排除','已更正') for i in e['refs']})
        return {'task':t,'actions':[x for x in data['actions'] if x['id'] in t['personal']],
                'message_ids':refs,'latest':stats['latest'],'note':'请在本机工作台查看原消息'}
    if name in ('preview_change','confirm_change'):
        e=next(e for e in t['events'] if e['id']==a['event_id'])
        return {'title':t['title'],'version':t['ver'],'event':e,'current':t['action'],
                'url':app_url('/task/'+str(t['id'])+'/'+str(e['id'])),'confirmed':e['decision']=='已确认'}
    raise ValueError()


def dispatch(method,p):
    if method=='initialize':
        return {'protocolVersion':p.get('protocolVersion','2025-06-18'),'capabilities':{'tools':{},'resources':{}},
                'serverInfo':{'name':'mfwechat','version':'2.0.0-rc.1'}}
    if method=='ping':
        return {}
    if method=='tools/list':
        return {'tools':TOOLS}
    if method=='resources/list':
        return {'resources':[]}
    if method=='resources/templates/list':
        return {'resourceTemplates':[]}
    if method=='tools/call':
        try:
            if p.get('name') not in {t['name'] for t in TOOLS}:
                raise ValueError()
            with project(active()):
                result=invoke(p['name'],p.get('arguments') or {})
            return {'structuredContent':result,'content':[{'type':'text','text':json.dumps(result,ensure_ascii=False)}]}
        except (ValueError,StopIteration,KeyError,TypeError,AttributeError):
            return {'isError':True,'content':[{'type':'text','text':'请重新核对项目、工作和事件编号'}]}
    raise LookupError()


if __name__=='__main__':
    # 安装器与服务负责建库。宿主发现工具、请求 HTML 时无需写库。

    for line in sys.stdin.buffer:
        req={}
        try:
            req=json.loads(line)
            if 'id' not in req:
                continue
            params=req.get('params') or {}
            result=dispatch(req['method'],params)

            reply={'result':result}
        except Exception as error:
            if not isinstance(req,dict):
                req={}
            if type(error) is LookupError:
                code,msg=-32601,'Method unavailable'
            elif type(error) is FileNotFoundError:
                code,msg=-32002,'Plugin resource unavailable'
            else:
                code,msg=-32603,'Plugin request failed'
            reply={'error':{'code':code,'message':msg}}
        sys.stdout.buffer.write((json.dumps({'jsonrpc':'2.0','id':req.get('id'),**reply})+'\n').encode())
        sys.stdout.buffer.flush()
