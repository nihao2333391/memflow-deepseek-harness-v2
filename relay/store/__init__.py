import contextlib
import datetime as dt
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

import re
from contextvars import ContextVar
from contextlib import contextmanager

BASE = Path(os.getenv('MF_WECHAT_ROOT') or Path(os.getenv('LOCALAPPDATA',Path.home()))/'MemFlow-WeChat').resolve()
PORT = int(os.getenv('MF_WECHAT_PORT','17869'))
URL = f'http://127.0.0.1:{PORT}'
current = ContextVar('project', default=None)


def valid(key):
    return isinstance(key,str) and bool(re.fullmatch(r'(?:start|demo|demo2|[a-f0-9]{24})',key))


def active():
    try:
        key=(BASE/'active').read_text(encoding='ascii').strip()
        if valid(key) and (BASE/key/'relay.sqlite3').is_file():
            return key
    except FileNotFoundError:
        pass
    return 'start'


@contextmanager
def project(key):
    if not valid(key):
        raise ValueError('项目编号无效')
    token=current.set(key)
    try:
        yield
    finally:
        current.reset(token)


def home():
    return BASE/(current.get() or active())


def group():
    return setting('label','接力 · 微信项目')


def files():
    return home()/'微信会话导出'/'附件'
def now():
    return dt.datetime.now().isoformat(timespec='seconds')


def stamp(ts):
    return dt.datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M:%S')


def digest(*parts):
    return hashlib.sha256(dump(parts).encode()).hexdigest()[:24]


def dump(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'))


def atomic(path, text):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(text.encode('utf-8') if isinstance(text,str) else text)
    os.replace(f.name,path)


def db():
    home().mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(home()/'relay.sqlite3',timeout=20)
    c.row_factory=sqlite3.Row
    c.execute('pragma foreign_keys=on')
    return c


def init(*, upgrade=True):
    existing=(home()/'relay.sqlite3').is_file()
    with contextlib.closing(db()) as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists settings(k text primary key,v text not null);
        create table if not exists messages(
          id integer primary key, uid text unique not null, ts integer, actor text, name text,
          kind text, body text, reply text, raw text, material text default '', path text default '',
          state text default '', analyzed integer default 0, rev integer default 1);
        create index if not exists message_time on messages(ts,id);
        create table if not exists runs(
          id integer primary key, started text, ended text, stage text, note text, added integer default 0);
        create table if not exists tasks(
          id integer primary key, title text unique, area text, summary text, action text, owner text,
          status text, due text, ver integer default 1, updated text, pinned integer default 0);
        create table if not exists events(
          id integer primary key, fingerprint text unique, task integer references tasks(id),
          kind text, fact text, refs text, actors text, proposal text, decision text,
          created text, revision integer, recall text default '');
        create table if not exists outbox(
          event integer primary key references events(id), content text, state text,
          ticket text default '', note text default '', changed text);
        create table if not exists audit(
          id integer primary key, task integer, event integer, operation text, before text, after text, created text);
        """)
        from relay.store.taskbook import SCHEMA
        if c.execute('pragma user_version').fetchone()[0]<2:
            c.executescript("begin immediate;"+SCHEMA+"pragma user_version=2;commit;")
        if (upgrade or not existing) and c.execute('pragma user_version').fetchone()[0]==2:
            from relay.store.overview import migrate
            migrate(c,existing)


@contextlib.contextmanager
def transaction():
    with contextlib.closing(db()) as c, c:
        c.execute('begin immediate')
        yield c


def get(c,k,default=''):
    r=c.execute('select v from settings where k=?',(k,)).fetchone()
    return json.loads(r[0]) if r else default


def put(c,k,v):
    c.execute('insert or replace into settings values(?,?)',(k,dump(v)))
    if k=='binding' and v and c.execute('pragma user_version').fetchone()[0]>=3:
        c.execute("insert or ignore into settings values('overview_binding',?)",(dump(v),))


def rows(c,sql,*params):
    return [dict(x) for x in c.execute(sql,params)]


def setting(key,default=''):
    with contextlib.closing(db()) as c:
        return get(c,key,default)


def check():
    if setting('paused',False):
        raise RuntimeError('已暂停，剩余内容保留至恢复后处理')


def progress(stage,note=''):
    with transaction() as c:
        c.execute("update runs set stage=?, note=? where ended is null",(stage,note))


def binding(c):
    return get(c,'binding',{})
