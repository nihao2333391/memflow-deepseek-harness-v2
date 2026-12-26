"""仅解析已验证的本机媒体。保留失败项，下次独立补齐。"""
import io
import json
import re
import subprocess
import time
import wave
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

import sys
import shutil
from relay.store import BASE,home,transaction,put,check,rows
from relay.runner import FLAGS

EXTRA=BASE/'components'
if EXTRA.is_dir():
    sys.path.append(str(EXTRA))

LIMIT=64*1024*1024


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth=0
        self.words=[]

    def handle_starttag(self,tag,attrs):
        self.depth+=int(tag in ('script','style','head','svg'))

    def handle_endtag(self,tag):
        if tag in ('script','style','head','svg'):
            self.depth=max(0,self.depth-1)

    def handle_data(self,data):
        if not self.depth and data.strip():
            self.words.append(data.strip())


def extract(p):
    if p.suffix=='.docx':
        with zipfile.ZipFile(p) as z:
            if sum(i.file_size for i in z.infolist())>100*1024**2:
                raise ValueError('文档过大')
        try:
            import docx
            doc=docx.Document(str(p))
            text=[f'段{i} {s.text}' for i,s in enumerate(doc.paragraphs,1) if s.text.strip()]
        except (KeyError,ImportError):
            # 部分导出文档含断开的媒体关系，直接从正文的 Word XML 恢复段落。
            import xml.etree.ElementTree as ET
            with zipfile.ZipFile(p) as z:
                root=ET.fromstring(z.read('word/document.xml'))
            text=[f'段{i} {s}' for i,node in enumerate(root.findall('.//{*}p'),1)
                  if (s:=''.join(n.text or '' for n in node.findall('.//{*}t')).strip())]
            doc=None
        for j,table in enumerate(doc.tables if doc else [],1):
            text.extend(f'表{j}行{i} '+' | '.join(s.text for s in row.cells)
                        for i,row in enumerate(table.rows,1))
        if not text:
            import tempfile
            from PIL import Image
            with tempfile.TemporaryDirectory() as temp,zipfile.ZipFile(p) as z:
                for item in z.infolist():
                    if item.filename.startswith('word/media/') and item.filename.endswith(('.png','.jpeg','.jpg')):
                        tmp=Path(temp)/'page.png'
                        with Image.open(io.BytesIO(z.read(item))) as image:
                            image.thumbnail((3000,3000))
                            image.convert('RGB').save(tmp)
                        section=recognize(tmp)
                        if section:
                            text.append(f'插图 {len(text)+1} '+section)
        return '\n'.join(text)
    if p.suffix=='.pdf':
        from pypdf import PdfReader
        doc=PdfReader(p)
        return '\n'.join(f'页{i} {t}' for i,page in enumerate(doc.pages[:120],1)
                         if (t:=page.extract_text().strip()))
    if p.suffix not in ('.html','.htm','.md','.txt','.csv'):
        return ''
    try:
        data=p.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        data=p.read_text(encoding='gb18030')
    if p.suffix in ('.html','.htm'):
        parser=VisibleText()
        parser.feed(data)
        return '\n'.join(parser.words)
    return data


def recognize(path):
    r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('ocr.ps1')),
                      str(path)],capture_output=True,timeout=30,creationflags=FLAGS)
    text=r.stdout.decode('utf-8',errors='ignore').strip() if not r.returncode else ''
    text=re.sub(r'(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff])','',text)
    return text



def transcribe(path, short):
    import numpy as np
    from faster_whisper import WhisperModel
    import imageio_ffmpeg
    # Standard input keeps the decoder away from network and playlist references.
    p=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-protocol_whitelist','pipe',
                      '-i','pipe:0','-vn','-t','61' if short else '600','-ac','1','-ar','16000','-f','s16le','pipe:1'],
                     input=path.read_bytes(),capture_output=True,timeout=150,creationflags=FLAGS,check=True)
    if not p.stdout or short and len(p.stdout)>60*32000:
        raise ValueError('请单独确认时长或核对音轨')
    model=WhisperModel('medium',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=4)
    segments,_=model.transcribe(np.frombuffer(p.stdout,dtype=np.int16).astype('float32')/32768,language='zh',beam_size=2)
    text='\n'.join(f'{s.start:.1f}–{s.end:.1f} 秒 {s.text}' for s in segments)
    return f'本机转写，覆盖前 {len(p.stdout)/32000:.1f} 秒\n'+text if text.strip() else ''


def forward(raw):
    items=raw.get('chatHistory') or raw.get('records') or raw.get('recordItem')
    if isinstance(items,dict):
        items=items.get('messages') or items.get('items')
    if not isinstance(items,list):
        return ''
    fragments=[]
    for i,x in enumerate(items,1):
        if isinstance(x,dict):
            author=x.get('senderDisplayName') or x.get('senderName') or '作者待核'
            when=x.get('createTime') or x.get('time') or '时间待核'
            body=x.get('content') or x.get('text') or '正文待补'
            fragments.append(f'转发条目 {i} · {author} · {when} · {body}')
    return '\n'.join(fragments)


def process(m, options, second=False):
    kind,mid=m['kind'],m['id']
    if kind not in ('file','chatHistory','image','voice','video') or m['material']:
        return False
    short=kind=='voice' and mid not in options['individual']
    if short:
        if not second or 'voice' not in options['types'] or m['state']!='同意转写':
            return False
    elif second or (mid not in options['individual'] if kind in ('voice','video') else kind not in options['types']):
        return False
    check()
    parts=[]
    errors=[]
    if kind=='chatHistory':
        parts=[forward(json.loads(m['raw']))]
    else:
        with transaction() as c:
            files=rows(c,'select * from media_files where mid=?',mid)
        for r in files:
            p=Path(r['path']).resolve()
            if not p.is_relative_to((home()/'微信会话导出').resolve()) or not p.is_file():
                errors.append('缺原件，请补齐后重试')
                continue
            try:
                if p.stat().st_size>LIMIT:
                    raise ValueError('材料超过本机提取上限')
                if kind=='image':
                    text=recognize(p)
                    if text:
                        text='图片文字识别，需人工核对\n'+text
                elif kind=='file':
                    text=extract(p)
                    if p.suffix not in ('.docx','.pdf'):
                        text='\n'.join(f'行{i} {t}' for i,t in enumerate(text.splitlines(),1) if t.strip())
                else:
                    text=transcribe(p,short)
                if text.strip():
                    parts.append(f'消息 #{mid} · 附件 {len(parts)+1}\n'+text)
                else:
                    errors.append('内容为空或格式暂不支持')
            except ImportError:
                errors.append('缺少可选组件，请运行安装材料组件')
            except Exception:
                errors.append('请核对文件、解码器、语音模型或文档加密状态')
    text='\n'.join(parts).strip()
    if len(text)>60000:
        text=text[:60000]+'\n[只提取前 6 万字]'
    state={'image':'图片待核','voice':'已转写','video':'已转写前10分钟'}.get(kind,'已提取')
    if not text or errors:
        state='提取受限' if kind not in ('voice','video') else '转写受限'
    with transaction() as c:
        put(c,'media_'+str(mid),'，'.join(errors) or ('' if text else '原始条目缺失，需补件'))
        changed=c.execute('update messages set material=?,state=?,rev=rev+?,analyzed=0 where id=? and rev=?',
                          (text,state,int(bool(text)),mid,m['rev'])).rowcount
        if not changed:
            raise RuntimeError('材料版本已变化，请再次预览')
    return bool(text)
