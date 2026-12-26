import re
from relay.store import digest, binding


def people(c):
    me=binding(c).get('account')
    aliases={}
    for r in c.execute("select actor,name from messages where actor<>'' group by actor,name"):
        aliases[r['actor']]=('我' if r['actor']==me else '成员'+digest(r['actor'])[:5],r['name'])
    return aliases


def clean(s,aliases):
    text=str(s or '')
    for token,name in sorted(aliases.values(),key=lambda x:-len(x[1])):
        if name and len(name)>1 and name!='群成员':
            text=text.replace(name,token)
    text=re.sub(r'https?://\S+|[\w.+-]+@[\w.-]+\.\w+|wxid_[A-Za-z0-9_-]+|\b[A-Za-z0-9_-]{32,}\b','[引用]',text)
    text=re.sub(r'(?i)(?:token|secret|password|密码|验证码|api[_ -]?key)\s*[:=： ]+\S+|(?<!\d)1\d{10}(?!\d)|\d{15,}', '[隐去]',text)
    for key,(alias,_) in sorted(aliases.items(),key=lambda x:-len(x[0])):
        if len(key)>=3:
            text=text.replace(key,alias)
    text=re.sub(r'(?i)[a-z]:[\\/][^\r\n]*|\\\\[^\r\n]*|[\w.-]+@chatroom','[路径或群标识]',text)
    return text
