"""只读取本人指定的本机目录第一层文件属性。"""
from pathlib import Path
import time
from relay.store import setting,put,transaction,home


def inventory(path):
    p=Path(path)
    if not p.is_absolute() or str(p).startswith('\\\\') or not p.is_dir():
        raise ValueError('请选择本机有效的导出目录')
    if p.is_symlink() or getattr(p,'is_junction',lambda: False)():
        raise ValueError('请选择直接目录')
    return {f.name:[f.stat().st_mtime_ns,f.stat().st_size] for f in p.iterdir()
            if f.suffix.lower() in ('.json','.zip') and not f.is_symlink() and f.is_file()}


def configure(path):
    value=dict(path=path,baseline=inventory(path),seen={}) if path else {}
    with transaction() as c:
        put(c,'watch',value)
    return {'ok':True}


def poll():
    config=setting('watch',{})
    if not config:
        return dict(path='',files=[])
    try:
        current=inventory(config['path'])
    except (OSError,ValueError):
        return dict(path=config['path'],files=[],error='目录失效，请重新选择')
    seen=config.get('seen',{})
    then=time.time()
    changes={k:v for k,v in current.items() if v[1] and config['baseline'].get(k)!=v}
    stable=[k for k,v in changes.items() if seen.get(k,[None])[0]==v and then-seen[k][1]>=4]
    new={k:seen[k] if seen.get(k,[None])[0]==v else [v,then] for k,v in changes.items()}
    if new!=seen:
        with transaction() as c:
            put(c,'watch',dict(config,seen=new))
    return dict(path=config['path'],files=stable)

