"""V2 新表。保留任务与原始事件，个人行动独立编号和版本。"""
SCHEMA = """
create table if not exists task_books (
  task integer primary key references tasks(id) on delete cascade,
  task_version integer not null, fields text not null, updated text not null
);
create table if not exists task_edges (
  task integer not null references tasks(id) on delete cascade,
  target integer not null references tasks(id) on delete cascade,
  kind text not null check(kind in ('parent','requires','related')),
  reason text not null, evidence text not null,
  origin text not null check(origin in ('agent','user','hidden')),
  primary key(task,target,kind), check(task<>target)
);
create unique index if not exists one_parent on task_edges(task)
  where kind='parent' and origin!='hidden';
create table if not exists personal_actions (
  id integer primary key, person text not null, task integer not null references tasks(id) on delete cascade,
  scope text not null, cycle integer not null default 1, bucket text not null,
  title text not null, reason text not null, evidence text not null, origin text not null,
  ver integer not null default 1, updated text not null, due text not null default '',
  unique(person,task,scope,cycle)
);
create unique index if not exists one_open_action on personal_actions(person,task,scope)
 where bucket in ('do','decide','wait','later');
create table if not exists action_log (
 id integer primary key, person text not null, action integer, task integer not null,
 operation text not null, before text not null, after text not null, created text not null
);
"""
