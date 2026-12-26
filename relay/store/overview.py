"""V3. Keep historical versions beside the existing V2 tables."""
import contextlib
import sqlite3
import uuid
from pathlib import Path

from relay.store import binding, digest, get, now, put


SCHEMA = """
create table overview_history(
 seq integer primary key, kind text not null, object_key text not null,
 recorded_at text not null, known_at text, effective_at text, operation text not null,
 payload text not null);
create index overview_versions on overview_history(kind,object_key,seq);
create table overview_lines(
 id integer primary key, name text unique not null, position integer not null,
 state text not null default 'active', revision integer default 1, created_at text not null);
create table overview_members(
 line_id integer references overview_lines, task_id integer references tasks on delete cascade,
 reason text, evidence text, primary key(line_id,task_id));
create index overview_by_task on overview_members(task_id);
create table overview_facts(
 id integer primary key, item_key text not null, action_key text unique not null, action_name text not null,
 task_id integer references tasks on delete cascade, event_ids text not null, refs text not null,
 happened_at text, known_at text not null, parsed_at text not null, effective_at text,
 kind text not null, result text not null, version text, detail text, source_revision text);
create index overview_by_date on overview_facts(known_at,item_key);
create table overview_impacts(
 fact_id integer references overview_facts on delete cascade, line_id integer references overview_lines,
 relation_key text, evidence text, phrase text, short_phrase text, condition text, outcome text,
 primary key(fact_id,line_id));
create index overview_by_line on overview_impacts(line_id,fact_id);
create table overview_proposals(
 id integer primary key, kind text, before text, after text, reason text, evidence text,
 base_revision integer, state text default 'pending', decided_by text, decided_at text,
 operation_id text unique, signature text unique);
"""

# Field whitelist: never copy raw exports, private actions, tokens or file paths.
OBJECTS = {
    'messages': ('id', 'id ts rev kind body material state'),
    'tasks': ('id', 'id title area status ver'),
    'events': ('id', 'id task kind fact refs decision created revision'),
    'task_books': ('task', 'task task_version fields updated'),
    'task_edges': ('task target kind', 'task target kind reason evidence origin'),
    'overview_lines': ('id', 'id name position state revision created_at'),
    'overview_members': ('line_id task_id', 'line_id task_id reason evidence'),
    'overview_facts': ('id', 'id item_key action_key action_name task_id event_ids refs happened_at known_at parsed_at effective_at kind result version detail source_revision'),
    'overview_impacts': ('fact_id line_id', 'fact_id line_id relation_key evidence phrase short_phrase condition outcome'),
}


def ready(c):
    return c.execute('pragma user_version').fetchone()[0] >= 3


def seq(c):
    return c.execute('select coalesce(max(seq),0) from overview_history').fetchone()[0]


def backup(c):
    """Another connection reads the committed snapshot while c holds the writer lock."""
    path = Path(c.execute('pragma database_list').fetchone()[2])
    target = path.with_name('relay-v2-' + uuid.uuid4().hex + '.sqlite3')
    with contextlib.closing(sqlite3.connect(str(path))) as source, \
            contextlib.closing(sqlite3.connect(str(target))) as dest:
        source.backup(dest)
        if dest.execute('pragma integrity_check').fetchall() != [('ok',)]:
            raise RuntimeError('项目库备份校验失败，保留旧库')
    return target


def track(c, table, keys, columns, baseline):
    """Triggers also cover old clients writing through the original V2 SQL."""
    def parts(prefix):
        key = "||':'||".join(prefix + k for k in keys)
        body = ','.join(f"'{k}',{prefix}{k}" for k in columns)
        return key, f'json_object({body})'

    key, body = parts('')
    c.execute(f"""insert into overview_history(kind,object_key,recorded_at,known_at,effective_at,operation,payload)
        select ?,{key},?,?,?,'baseline',{body} from {table}""", (table,baseline,baseline,baseline))
    for op in ('insert','update','delete'):
        key, body = parts('old.' if op == 'delete' else 'new.')
        clock = "strftime('%Y-%m-%dT%H:%M:%S','now','localtime')"
        known = clock
        if table == 'messages' and op == 'insert':
            known = "strftime('%Y-%m-%dT%H:%M:%S',new.ts,'unixepoch','localtime')"
        when = ''
        if op == 'update':
            when = 'when ' + ' or '.join(f'new.{k} is not old.{k}' for k in columns)
        c.execute(f"""create trigger history_{table}_{op} after {op} on {table} {when}
            begin
              insert into overview_history(kind,object_key,recorded_at,known_at,effective_at,operation,payload)
              values ('{table}',{key},{clock},{known},{known},'{op}',{body});
            end""")


def migrate(c, existing):
    with c:
        c.execute('begin immediate')
        if ready(c):
            return
        if existing:
            backup(c)
        for sql in SCHEMA.split(';'):
            if sql.strip():
                c.execute(sql)
        at = now()
        for table, (keys, fields) in OBJECTS.items():
            track(c, table, keys.split(), fields.split(), at)
        put(c, 'overview_baseline_at', at)
        put(c, 'overview_revision', 0)
        put(c, 'overview_cursor', 0)
        if binding(c):
            put(c, 'overview_binding', binding(c))
        c.execute('pragma user_version=3')


def access(c):
    """A source override is stricter than the project default. Never infer a grant."""
    bound = binding(c)
    if get(c,'overview_binding',bound) != bound:
        raise ValueError('项目绑定已变化，请重新核对访问范围')
    rules = get(c, 'overview_access', {})
    if not isinstance(rules,dict):
        raise ValueError('资料权限待核实')
    return rules


def permitted(rules, mid):
    return rules.get(str(mid),'full') == 'full'


def allowed_summary(rules, mid):
    rule = rules.get(str(mid))
    if isinstance(rule, dict) and rule.get('scope') == 'summary':
        return str(rule.get('summary') or '')
    return ''


def manager(c):
    b = binding(c)
    grant = get(c,'overview_manager',{})
    return bool(b.get('account') and b.get('username') and isinstance(grant,dict)
                and grant.get('account') == b['account'] and grant.get('username') == b['username']
                and grant.get('authorization'))


def stamp(c):
    return digest(seq(c), get(c,'revision',0),get(c,'book_revision',0),
                  get(c,'overview_revision',0),get(c,'overview_cursor',0),
                  binding(c),access(c),get(c,'overview_known',{}),manager(c))
