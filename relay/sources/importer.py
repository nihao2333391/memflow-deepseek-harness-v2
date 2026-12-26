"""只接收用户选择的明文文件。预览留在内存，提交后按项目归档。"""
import datetime
import io
import json
import os
import re
import stat
import zipfile
from collections import Counter
from pathlib import PurePosixPath
from relay.store import (BASE,atomic,project,home,files,init,now,stamp,digest,dump,
                         transaction,rows,put,get,binding)

MB=1024**2
MAX_UPLOAD=160*MB
LIMIT=32*MB


def safe(name):
    name=str(name).replace('\\','/')
    if (len(name)>500 or not name or any(ord(x)<32 or x in ':*?"<>|' for x in name)
            or any(x.strip(' .')=='' or x.endswith((' ','.')) for x in name.split('/'))):
        raise ValueError('附件路径越界或无效。请检查相对路径、绝对路径和远程链接')
    return name


def unpack(parts):
    if not parts or len(parts)>3001 or sum(len(v) for _,v in parts)>MAX_UPLOAD:
        raise ValueError('请选择一个导出文件，合计上限 160 MB')
    name,buf=parts[0]
    assets={}
    def add(path,content):
        path=safe(path)
        if path.casefold() in assets:
            raise ValueError('压缩包或附件列表中有同名路径')
        assets[path.casefold()]=content
    if name.lower().endswith('.zip'):
        if len(parts)>1:
            raise ValueError('ZIP 已包含附件，请只选择 ZIP')
        with zipfile.ZipFile(io.BytesIO(buf)) as z:
            entries=z.infolist()
            if len(entries)>3000 or sum(x.file_size for x in entries)>256*MB:
                raise ValueError('压缩包展开上限 256 MB、3000 项。请按时间分批导出')
            for x in entries:
                safe(x.filename.removesuffix('/'))
                if (x.flag_bits&1 or stat.S_IFMT(x.external_attr>>16) not in (0,stat.S_IFREG,stat.S_IFDIR)
                        or x.external_attr&0x400 or x.file_size>64*MB):
                    raise ValueError('不支持链接、加密包或超过 64 MB 的单个文件')
                if not x.is_dir():
                    add(x.filename,z.read(x))
        names=[n for n in assets if n.endswith('.json') and len(assets[n])<=LIMIT]
        candidates=[]
        for n in names:
            try:
                val=json.loads(assets[n].decode('utf-8-sig'))
            except (UnicodeError,ValueError):
                continue
            if (isinstance(val,dict) and 'messages' in val or isinstance(val,list) and val
                    and isinstance(val[0],dict) and any(k in val[0] for k in ('messages','createTime','timestamp'))):
                candidates.append(n)
        if len(candidates)!=1:
            raise ValueError('ZIP 需要恰好一份可识别的消息 JSON。可单独选择 JSON 和配套附件')
        name=candidates[0]
        buf=assets.pop(name)
        prefix=name.rpartition('/')[0]
    elif name.lower().endswith('.json'):
        prefix=''
        for p,v in parts[1:]:
            if len(v)>64*MB:
                raise ValueError('单个附件上限 64 MB')
            add(p,v)
    else:
        raise ValueError('请选择 UTF-8 JSON 或 ZIP。TXT 请重新导出为 JSON')
    if len(buf)>LIMIT:
        raise ValueError('消息 JSON 上限 32 MB，请按时间分批导出')
    obj=json.loads(buf.decode('utf-8-sig'))
    if isinstance(obj,list) and obj and isinstance(obj[0],dict) and 'messages' not in obj[0]:
        obj={'messages':obj}
    docs=obj if isinstance(obj,list) else [obj]
    groups={}
    count=0
    for doc in docs:
        if not isinstance(doc,dict) or not isinstance(doc.get('messages'),list):
            raise ValueError('缺少 messages 消息数组。请对照包内示例检查格式')
        account=ident(doc.get('account'))
        conv=doc.get('conversation') or {}
        if not isinstance(conv,dict):
            raise ValueError('conversation 应包含 username 和 name')
        for m in doc['messages']:
            count+=1
            if count>50000:
                raise ValueError('单次最多 5 万条。请分批导入')
            if not isinstance(m,dict):
                raise ValueError(f'第 {count} 条消息结构无效')
            group=ident(m.get('conversationUsername') or conv.get('username'))
            if not group:
                raise ValueError(f'第 {count} 条缺少群标识 conversationUsername 或 conversation.username')
            label=ident(m.get('conversationName') or (conv.get('name') if conv.get('username')==group else '') or group)
            gid=digest(account,group)
            g=groups.setdefault(gid,dict(id=gid,group=group,label=label,account=account,people={},marked=set(),items=[]))
            actor=ident(m.get('senderUsername') or m.get('senderId'))
            sent=m.get('isSent') in (True,1,'1','true')
            if sent:
                actor=actor or account
                if actor:
                    g['marked'].add(actor)
            if not actor:
                raise ValueError(f'第 {count} 条缺少发送者标识 senderUsername')
            who=ident(m.get('senderDisplayName') or m.get('senderName') or actor)
            g['people'][actor]=who
            t=m.get('createTime') or m.get('timestamp')
            try:
                ts=int(t)
                if ts>10**12:
                    ts//=1000
                if ts<=0:
                    raise ValueError()
                day=stamp(ts)[:10]
            except (TypeError,ValueError,OSError,OverflowError):
                raise ValueError(f'第 {count} 条需要 Unix 秒或毫秒时间 createTime')
            kind=ident(m.get('renderType') or m.get('type') or 'text')
            body=m.get('content') or m.get('text') or m.get('title') or m.get('chatHistory') or m.get('records')
            if not body and kind in ('text','1'):
                raise ValueError(f'第 {count} 条缺少正文 content')
            body=body if isinstance(body,str) else dump(body) if body else '['+kind+']'
            if m.get('quoteContent'):
                body+='\n↳ 引用 '+str(m['quoteContent'])
            if m.get('chatHistory') and m.get('content'):
                body+='\n合并转发 '+dump(m['chatHistory'])
            refs=m.get('offlineMedia') or m.get('attachments') or []
            if not isinstance(refs,list):
                raise ValueError('offlineMedia 应为附件列表')
            paths=[]
            for ref in refs:
                p=ref.get('path') if isinstance(ref,dict) else ref
                if p:
                    paths.append(safe(p))
                else:
                    paths.append('')
            if not paths and kind.lower() in ('file','image','voice','video'):
                paths=['']
            g['items'].append(dict(day=day,ts=ts,actor=actor,name=who,kind=kind,body=body,
                                   raw=m,paths=paths,reply=ident(m.get('quoteServerId'))))
    if not groups:
        raise ValueError('未发现消息，请检查导出范围')
    for g in groups.values():
        g['items'].sort(key=lambda x:x['ts'])
        if g['account']:
            g['people'].setdefault(g['account'],'导出账号')
    return groups,assets,prefix


def ident(value):
    if value is None:
        return ''
    if type(value) not in (int,str) or len(str(value))>240:
        raise ValueError('账号、群、成员和编号需使用短文本或数字')
    return str(value).strip()


def describe(pack):
    result=[]
    for g in pack[0].values():
        people=[[k,v] for k,v in g['people'].items()]
        marked=g['marked'] | ({g['account']} if g['account'] else set())
        result.append(dict(id=g['id'],label=g['label'],group=g['group'],account=g['account'],
                           first=g['items'][0]['day'],last=g['items'][-1]['day'],count=len(g['items']),
                           people=people,suggest=next(iter(marked)) if len(marked)==1 else '',conflict=len(marked)>1))
    return result


def attachment(mid,path,assets,prefix):
    if not path:
        return '', '缺少附件路径'
    full=(prefix+'/'+path if prefix else path).casefold()
    content=assets.get(full,assets.get(path.casefold()))
    if content is None and not prefix:
        content=assets.get(PurePosixPath(path).name.casefold())
    if content is None:
        return '', '未找到配套附件'
    import hashlib
    ext=PurePosixPath(path).suffix.lower()
    category=next((k for k,v in {'图片':('.jpg','.jpeg','.png','.gif','.webp'),
                  '音频':('.mp3','.silk','.wav','.m4a','.ogg'),'视频':('.mp4','.mov','.mkv')}.items() if ext in v),'文件')
    if category=='文件' and ext not in ('.txt','.md','.html','.htm','.pdf','.docx','.xlsx','.pptx','.csv','.zip','.json'):
        ext='.bin'
    dest=files()/category/(str(mid)+'-'+hashlib.sha256(content).hexdigest()[:16]+ext)
    if not dest.exists():
        atomic(dest,content)
    return str(dest),''


def ingest(pack,choice,*,demo=False):
    groups,assets,prefix=pack
    g=groups.get(choice.get('group'))
    if not g:
        raise ValueError('请重新预览并选定群')
    me=ident(choice.get('me'))
    if not me or me not in g['people'] and not choice.get('confirmedIdentity') or g['account'] and g['account']!=me:
        raise ValueError('请选择本人账号，并核对导出文件中的 account')
    if g['marked'] and g['marked']!={me}:
        raise ValueError('本人标记有冲突，请核对导出文件后重新选择')
    a,b=(datetime.date.fromisoformat(choice[k]).isoformat() for k in ('first','last'))
    selected=[x for x in g['items'] if a<=x['day']<=b]
    if not selected:
        raise ValueError('所选日期范围内没有消息')
    bound=dict(account=me,username=g['group'])
    key='demo2' if demo else digest(me,g['group'])
    counter=Counter()
    report=dict(added=0,repeated=0,missing=0,filled=0,review=[],files=[],first=a,last=b)
    with project(key):
        init()
        folder=home()/'微信会话导出'
        with transaction() as c:
            if binding(c) and binding(c)!=bound:
                raise ValueError('项目绑定有变化，请核对来源')
            for k,v in dict(binding=bound,label=g['label'],source='本机导入',checked=now(),enabled=True).items():
                put(c,k,v)
            c.execute('create table if not exists media_files(mid integer,ref text,path text,error text,primary key(mid,ref))')
            for x in selected:
                m=x['raw']
                sid=ident(m.get('serverIdStr') or m.get('serverId'))
                lid=ident(m.get('localId'))
                has_id=sid not in ('','0')
                base='s'+sid if has_id else 'l'+digest(lid,m.get('createTime') or m.get('timestamp'),x['actor'],x['kind'],x['body'],x['reply'])
                counter[base]+=1
                uid=base if has_id else base+'-'+str(counter[base])
                row=c.execute('select * from messages where uid=?',(uid,)).fetchone()
                if row and any(row[k]!=x[k] for k in ('actor','ts','body','kind','reply')):
                    report['review'].append(dict(reason='同号内容冲突，原记录保留',uid=uid,candidate=m))
                    continue
                if row:
                    mid=row['id']
                    report['repeated']+=1
                else:
                    mid=c.execute('insert into messages(uid,ts,actor,name,kind,body,reply,raw) values(?,?,?,?,?,?,?,?)',
                          (uid,x['ts'],x['actor'],x['name'],x['kind'],x['body'],x['reply'],dump(m))).lastrowid
                    report['added']+=1
                if not has_id and lid in ('','0'):
                    report['review'].append(dict(reason='缺少原编号，已按内容和出现次序匹配，请核对',id=mid))
                if any(x['paths']):
                    c.execute("delete from media_files where mid=? and ref=''",(mid,))
                for p in x['paths']:
                    old=c.execute('select path from media_files where mid=? and ref=?',(mid,p)).fetchone()
                    dest,err=attachment(mid,p,assets,prefix)
                    if old and old[0] and os.path.isfile(old[0]):
                        if dest and dest!=old[0]:
                            report['review'].append(dict(reason='同名附件内容变化，原件保留',id=mid,path=dest))
                        dest,err=old[0],''
                    if dest and row and (not old or not old[0]):
                        report['filled']+=1
                        c.execute('update messages set rev=rev+1,analyzed=0 where id=?',(mid,))
                    c.execute('insert or replace into media_files values(?,?,?,?)',(mid,p,dest,err))
                media=rows(c,'select * from media_files where mid=?',mid)
                report['files'].extend(media)
                gaps=sum(bool(r['error']) for r in media)
                report['missing']+=gaps
                if media and (not row or gaps or row['state']=='待补' or not row['path']):
                    c.execute('update messages set path=?,state=? where id=?',
                              (next((r['path'] for r in media if r['path']),''),'待补' if gaps else '已归档',mid))
            stage='部分完成' if report['missing'] or report['review'] else '导入完成'
            note='新增 {added} 条，重复 {repeated} 条，补齐 {filled} 个附件，缺 {missing} 个附件'.format(**report)+f"。待核 {len(report['review'])} 项"
            rid=c.execute('insert into runs(started,ended,stage,note,added) values(?,?,?,?,?)',
                          (now(),now(),stage,note,report['added'])).lastrowid
            put(c,'revision',get(c,'revision',0)+1)
            report.update(stage=stage,note=note,folder=str(folder),run=rid)
            export(c,folder,report)
            watch=get(c,'watch',{})
            if watch:
                for name,info in list(watch.get('seen',{}).items()):
                    if name in choice.get('sourceNames',[]):
                        watch['baseline'][name]=info[0]
                        del watch['seen'][name]
                put(c,'watch',watch)
        atomic(BASE/'active',key)
        return dict(stage=stage,note=note,folder=str(folder),key=key)


def export(c,folder,report):
    records=[]
    lines=[]
    day=None
    for r in c.execute('select * from messages order by ts,id'):
        ts=stamp(r['ts'])
        if day!=ts[:10]:
            day=ts[:10]
            lines.append('\n【'+day+'】')
        lines.append(f"{ts[11:]}  {r['name']}  #{r['id']}\n{r['body']}")
        if r['reply']:
            lines.append('↳ 原消息编号 '+r['reply'])
        records.append(json.loads(r['raw']))
    b=binding(c)
    raw=dict(account=b['account'],conversation=dict(username=b['username'],name=get(c,'label')),messages=records)
    outputs={'聊天记录_按日期.txt':'\ufeff'+'\n'.join(lines),'聊天记录_原始.json':dump(raw),
             f"导入清单_{report['run']:06}.json":json.dumps(report,ensure_ascii=False,indent=2)}
    files().mkdir(parents=True,exist_ok=True)
    # 先全部写入临时文件，再替换。中途失败则恢复前一版。
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder) as td:
        from pathlib import Path
        temp=Path(td)
        for name,text in outputs.items():
            (temp/name).write_text(text,encoding='utf-8')
        replaced=[]
        try:
            for name in outputs:
                dest=folder/name
                old=temp/(name+'.bak')
                if dest.exists():
                    os.replace(dest,old)
                replaced.append((dest,old))
                os.replace(temp/name,dest)
        except OSError:
            for dest,old in reversed(replaced):
                if old.exists():
                    os.replace(old,dest)
                else:
                    dest.unlink(missing_ok=True)
            raise
