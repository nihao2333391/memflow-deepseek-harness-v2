"""桌面插件用 DSH 自带 CLI。分析进程使用独立、临时的配置目录。"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from relay import ROOT
from relay.store import dump,check

FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)


def cli():
    choices=[os.getenv('MF_WECHAT_DSH'),Path(os.getenv('LOCALAPPDATA',''))/'Programs/DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd',
             Path(os.getenv('ProgramFiles',''))/'DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd',shutil.which('dsh')]
    return next((str(Path(x).resolve()) for x in choices if x and Path(x).is_file()),'')


from contextvars import ContextVar

target=ContextVar('model',default='headless')


def bridge(path,body,timeout):
    import http.client
    conn=http.client.HTTPConnection('127.0.0.1',int(os.environ['MF_WECHAT_BRIDGE']),timeout=timeout)
    try:
        conn.request('POST','/'+path,dump(body).encode(),{'Authorization':os.environ['MF_WECHAT_SECRET']})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError('DSH 模型不可用，请检查登录、模型权限和额度。服务保持原选择')
        return json.load(response)
    finally:
        conn.close()


def models():
    choices=[]
    if os.getenv('MF_WECHAT_BRIDGE'):
        try:
            for entry in bridge('models',{},12):
                choices.append(dict(id='native:'+entry['provider']+':'+entry['model'],
                                    label='DSH · '+entry['provider']+' / '+entry['model']))
        except (KeyError,RuntimeError,OSError,ValueError,TypeError):
            pass
    if status()['ready']:
        choices.append(dict(id='headless',label='独立 DSH 命令行 · '+status()['endpoint']))
    return choices


def status():
    base=os.getenv('DEEPSEEK_BASE_URL') or 'https://api.deepseek.com/anthropic'
    result=dict(native=bool(os.getenv('MF_WECHAT_BRIDGE')),cli=bool(cli()),endpoint='需检查地址',ready=False)
    try:
        u=urlsplit(base)
        if u.hostname and (u.port is None or 0<u.port<=65535) and (u.scheme=='https' or u.scheme=='http' and u.hostname in ('127.0.0.1','localhost','::1')) and not (u.username or u.password or u.query or u.fragment):
            result['endpoint']=u.scheme+'://'+u.netloc
        else:
            return result
    except ValueError:
        return result
    result['ready']=bool(result['cli'] and os.getenv('DEEPSEEK_API_KEY','').strip())
    return result


def validate(obj,schema):
    kind=schema.get('type')
    if kind=='integer' and 'enum' in schema and obj not in schema['enum']:
        raise ValueError('任务或证据编号超出本次授权范围')
    if type(obj)!=dict(object=dict,array=list,string=str,boolean=bool,integer=int,number=float).get(kind) or ('enum' in schema and obj not in schema['enum']):
        raise ValueError('模型返回类型或选项错误')
    if kind=='object':
        if set(schema['required'])-obj.keys() or obj.keys()-schema['properties'].keys():
            raise ValueError('模型返回字段不完整或有多余字段')
        for k,v in obj.items():
            validate(v,schema['properties'][k])
    elif kind=='array':
        for item in obj:
            validate(item,schema['items'])


def environment(temp):
    keep={'SYSTEMROOT','WINDIR','SYSTEMDRIVE','PATH','PATHEXT','COMSPEC','TEMP','TMP','LOCALAPPDATA','APPDATA',
          'USERPROFILE','PROGRAMFILES','PROGRAMFILES(X86)','DEEPSEEK_API_KEY','DEEPSEEK_BASE_URL'}
    env={k:v for k,v in os.environ.items() if k.upper() in keep}
    env.update(DSH_HOME=str(Path(temp)/'dsh'),DSH_AGENTS_HOME=str(Path(temp)/'agents'))
    return env


def command():
    return [cli(),'--profile','headless','--patch',str(ROOT/'contracts'/'restricted.yml')]


def preflight(selected='headless'):
    if selected!='headless':
        if selected not in {x['id'] for x in models()}:
            raise ValueError('所选 DSH 模型已变化，请重新选择')
        return
    s=status()
    if not s['cli']:
        raise ValueError('请安装 DeepSeek Harness 桌面版或设置 MF_WECHAT_DSH')
    if not s['ready']:
        raise ValueError('请在本机配置 DEEPSEEK_API_KEY，检查服务地址，退出工作台后重新打开。导入与查阅仍可使用')
    with tempfile.TemporaryDirectory(prefix='mf-check-') as temp:
        r=subprocess.run(command()+['--dump-config'],capture_output=True,timeout=35,env=environment(temp),cwd=temp,creationflags=FLAGS)
        config=r.stdout.decode('utf8','replace')
        import re
        if r.returncode or not re.search(r'(?m)^- id: headless-runner\s*$',config):
            raise ValueError('DSH headless 配置不可用。请检查版本和命令路径')
        for block in re.split(r'(?m)^- id: ',config)[1:]:
            name=block.splitlines()[0].strip()
            if (name.startswith('tool-') and name not in ('tool-registry-native','tool-registry-ptc','tool-result-pruner')
                    or name in ('mcp-manager','agent-instructions','skill-filesystem')) and not re.search(r'(?m)^  disabled: true\s*$',block):
                raise ValueError('DSH 仍启用了工具，分析已停止。请检查版本和 restricted.yml')


def generate(payload,prompt,contract,timeout):
    check()
    schema=json.loads((ROOT/'contracts'/contract).read_text(encoding='utf-8'))
    # Keep the model within the same evidence identifiers the domain will check again.
    def constrain(node,key=''):
        if node.get('type')=='string' and key in ('fact','title','phrase','short','name','line','result','detail','item','text','reason') or (contract=='overview.json' and key=='action'):
            node['minLength']=1
        if node.get('type')=='array':
            if key in ('refs','ids','impacts','books','topics','fields') or key=='lines' and contract=='overview_daily.json' or key=='events' and contract!='analysis.json':
                node['minItems']=1
            if key=='refs' and contract=='analysis.json':
                node['items']['enum']=[m['id'] for m in payload['messages']]
            constrain(node['items'],key)
        for field,prop in node.get('properties',{}).items():
            if field=='task_id' and contract=='analysis.json':
                prop['enum']=[0]+[t['id'] for t in payload['tasks']]
            if field=='task' and contract in ('books.json','overview.json'):
                prop['enum']=payload['requested'] if contract=='books.json' else [t['id'] for t in payload['tasks']]
            if field=='events' and contract in ('books.json','overview.json'):
                prop['items']['enum']=[e.get('E',e.get('id')) for e in payload['events']]
            if field=='ids' and contract=='overview_daily.json':
                prop['items']['enum']=[r['id'] for r in payload['records']]
            constrain(prop,field)
    constrain(schema)
    text=prompt+'\n只返回一个符合下列 JSON Schema 的 JSON 对象，禁止解释、代码块或工具调用。\n'+dump(schema)+'\n资料如下\n'+dump(payload)
    if contract=='books.json':
        text+='\n请最后逐项核实。本人已提交并等他人核对时，写一条 bucket 为 wait 的行动，标题写等待谁反馈什么。绝不能为已提交的成果再次安排提交。不要把 today 或 day 填成期限。'
    if target.get().startswith('native:'):
        _,provider,model=target.get().split(':',2)
        raw=bridge('generate',dict(provider=provider,model=model,text=text),timeout)['output'].strip()
    else:
        with tempfile.TemporaryDirectory(prefix='mf-run-') as temp:
            cmd=command()+['--permission-mode','read-only','--approval-policy','never','-']
            p=subprocess.run(cmd,input=text.encode(),cwd=temp,env=environment(temp),
                             capture_output=True,timeout=timeout,creationflags=FLAGS)
            if p.returncode:
                err=p.stderr.decode(errors='ignore').lower()
                hint='分析凭据、模型权限和额度' if any(x in err for x in ('credential','unauthorized','quota','401','balance')) else '命令行版本、服务地址和网络'
                raise RuntimeError('DSH 分析失败，请检查'+hint)
            raw=p.stdout.decode('utf-8-sig').strip()
    check()
    if raw.startswith(chr(96)*3) and raw.endswith(chr(96)*3):
        raw=raw[3:-3].removeprefix('json').strip()
    result=json.loads(raw)
    validate(result,schema)
    return result
