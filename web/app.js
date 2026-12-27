'use strict'
const panel=window.memflowPanel
document.body.dataset.entrypoint=new URLSearchParams(location.search).get('surface')==='thread'?'thread':'main'
let route='',returnTo='mine',detailedBeforeTask=false,listPosition=null
function rememberList(actionId=0){
 if(view==='task')return
 returnTo=view
 detailedBeforeTask=detailed
 listPosition={actionId,sectionFilter,filter,top:$('#main').scrollTop}
}
function routePath(){return panel?route:location.hash.slice(1)}
function go(path){
 if(panel){route=path;return reroute()}
 location.hash=path
}
const $=s=>document.querySelector(s)
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
const fmt=s=>s?s.replace('T',' ').slice(5,16):'等待首次整理'
const paths={
 inbox:'M3 5h18v14H3z M3 13h5l2 3h4l2-3h5',
 check:'M4 13l5 5L20 6',
 pending:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18 M12 7v5l3 2',
 clock:'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
 file:'M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h5',
 arrow:'M5 12h14 M13 6l6 6-6 6',
 chevron:'M9 6l6 6-6 6',
 person:'M12 4a4 4 0 1 0 0 8 4 4 0 1 0 0-8 M4 21a8 6 0 0 1 16 0',
 gear:'M12 2l9 5v10l-9 5-9-5V7z M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8',
 search:'M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14 M15 15l6 6',
 sync:'M20 9a8 8 0 0 0-14-3L3 9m0-5v5h5 M4 15a8 8 0 0 0 14 3l3-3m0 5v-5h-5',
 chat:'M4 4h16v13H9l-5 4z M8 9h8 M8 13h4',
 flag:'M5 21V4q4-2 8 0t7 0v10q-4 2-7 0t-8 0',
 close:'M5 5l14 14 M5 19L19 5',
 tree:'M5 3v14h5 M5 7h5 M11 5h9v4h-9z M11 15h9v4h-9z'
}
function icon(name){return `<svg class="ic" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.75" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"></path></svg>`}
const tag=(s,cls='')=>`<span class="tag ${cls}">${esc(s)}</span>`
const empty=s=>`<p class="empty">${esc(s)}</p>`
const nav=(path,txt,cls='link')=>`<button class="${cls}" data-nav="${path}">${txt}</button>`
const btn=(op,txt,id=0,cls='link')=>`<button class="${cls}" data-act="${op}" data-id="${id}">${txt}</button>`
const art=(title,body,n='')=>`<section><div class="row"><h2>${esc(title)}</h2>${n}</div>${body}</section>`
const label={image:'图片',voice:'语音',video:'视频',chatHistory:'合并转发',file:'文件',text:'文字',quote:'引用'}

let data={status:{},tasks:[],actions:[]},extra=[],filter='',view='mine',index=0,selected=0,
 detailed=!!location.hash&&!['#mine','#'].includes(location.hash)&&!location.hash.startsWith('#task/'),noticeTimer,lastKey='',serial=0,sectionFilter='all'
const buckets={do:'需要我做',decide:'需要我判断',wait:'正在等待',later:'稍后处理'}
const scopes=['执行','核对','验收','协作','跟进']
const taskBy=id=>data.tasks.find(t=>t.id===id)
const current=()=>taskBy(index)
const active=a=>Object.hasOwn(buckets,a.bucket)
const own=()=>data.actions.filter(active)
const changes=()=>data.tasks.flatMap(t=>t.events.map(e=>({...e,title:t.title}))).sort((a,b)=>b.id-a.id)
const waiting=()=>changes().filter(e=>e.decision==='待确认')
const pathText=path=>path.map(esc).join('<span class="slash">/</span>')
const jump=(id,text,cls='link')=>nav('task/'+id,text||esc(taskBy(id)?.title),cls)
const groupIcon={do:'flag',decide:'pending',wait:'clock',later:'inbox'}
const score=t=>t.children.length?`<span class="subtotal">${t.rollup.completed}/${t.rollup.children} 子项完成</span>`:''
const stage=t=>tag(t.status,t.status==='已完成'?'good':t.status==='待核实'?'warn':'info')
function locationState(){
 const [v,i,e]=routePath().split('/')
 view=v|| (detailed?'overview':'mine');index=Number(i)||0;selected=Number(e)||0
 if(view==='overview'&&typeof overviewPane==='undefined')view='project'
 if(!detailed&&view!=='sync'&&view!=='mine'&&view!=='task')view='gate'
}
function setMode(full,path){
 detailed=full;
 filter='';sectionFilter='all';$('#search').value=''
 document.body.classList.remove('menu')
 $('#main').replaceChildren()
 const to=path||(full?'overview':'mine')
 if(routePath()===to){locationState();load(true)}
 else go(to)
}
function sidebar(){
 const s=data.status
 document.body.dataset.view=view
 $('.project').textContent=(s.project||'微信项目')+ (data.local.key.startsWith('demo')?' · 虚构示例':'')
 document.body.dataset.mode=detailed?'detail':'compact'
 document.querySelectorAll('[data-act=simple],[data-act=detail]').forEach(b=>b.setAttribute('aria-pressed',String(detailed===(b.dataset.act==='detail'))))
 $('#quick').innerHTML=detailed?[['overview','项目全景'],['mine','我的待办'],['pending','团队待核'],['project','任务树']].map(([key,name])=>nav(key,name,view===key?'here':'')).join(''):''
 if(panel){
   $('#health').disabled=true
   $('#settings').parentNode.hidden=true
   $('#sync').hidden=true
 }
 $('.refresh').innerHTML=icon('sync')
 $('#health').textContent=s.run?.stage&&!s.run.ended?s.run.stage:'本机与设置'
 $('#sync').textContent=data.local?.busy?'处理中':'分析'
 $('#sync').disabled=!!data.local?.busy||!s.bound
 if(!detailed){
  $('#nav').replaceChildren();$('#tree').replaceChildren();$('#count').textContent='';$('#settings').replaceChildren()
  return
 }
 $('#nav').innerHTML=[['overview','clock','项目全景'],['project','tree','任务树'],['mine','inbox','我的待办',own().length],['pending','pending','团队待核',waiting().length],['recent','clock','最近变化'],['files','file','群聊材料']].map(([v,ic,n,num])=>nav(v,icon(ic)+n+(num&&view!=='overview'?`<b>${num}</b>`:''),view===v?'active':'')).join('')
 $('#settings').innerHTML=icon('gear')+'整理与记忆'+`<small>${s.paused?'已暂停':s.schedule?'每 '+s.schedule+' 分钟':'手动'}</small>`
 if(view==='overview')$('#tree').replaceChildren()
 else tree()
}
function roots(){
 const groups=new Map()
 for(const t of data.tasks.filter(t=>!t.parent).sort((a,b)=>a.id-b.id)){
  if(!groups.has(t.area))groups.set(t.area,[])
  groups.get(t.area).push(t)
 }
 return [...groups]
}
function tree(){
 const position=$('#tree').scrollTop
 const closed=new Set([...document.querySelectorAll('#tree details:not([open])')].map(x=>x.dataset.branch))
 const match=t=>[t.title,t.area,...t.participants,t.summary,...Object.values(t.book).map(f=>f.text)].join(' ').toLowerCase().includes(filter.toLowerCase())
 const show=new Set()
 for(const t of data.tasks.filter(match))for(const n of [...t.ancestors,t.id]) show.add(n)
 const open=(key,expanded)=>filter||expanded||!closed.has(key)?'open':''
 function branch(t){
  if(!show.has(t.id))return ''
  const children=t.children.map(id=>branch(taskBy(id))).join('')
  const title=jump(t.id,`<span class="dot ${t.status==='已完成'?'ok':t.pending?'':'blue'}"></span><span title="${esc(t.title)}">${esc(t.title)}</span>`,(t.id===index?'active ':'')+'leaf')
  if(!children)return title
  return `<details data-branch="t${t.id}" ${open('t'+t.id,current()?.ancestors.includes(t.id))}><summary>${title}</summary><div class="children">${children}</div></details>`
 }
 $('#tree').innerHTML=roots().map(([name,ts],i)=>{
   const content=ts.map(branch).join('')
   return content?`<details data-branch="g${i}" ${open('g'+i,ts.some(t=>t.id===index||current()?.ancestors.includes(t.id)))}><summary>${esc(name)}</summary><div class="children">${content}</div></details>`:''
 }).join('')||empty(filter?'未找到相关工作':'等待分析结果')
 $('#count').textContent=show.size+' 项'
 $('#tree').scrollTop=position
 const activeLeaf=$('#tree .leaf.active')
 if(activeLeaf&&!filter){
  const treeBox=$('#tree').getBoundingClientRect()
  const row=activeLeaf.getBoundingClientRect()
  if(row.top<treeBox.top||row.bottom>treeBox.bottom)activeLeaf.scrollIntoView({block:'nearest'})
 }
}
function heading(title,desc,back=data.status.project,extra=''){
 return `<div class="top">${nav('project',esc(back))}<span>${data.status.source==='realtime'?'最新消息':'本机最新消息'} · ${fmt(data.status.latest)}</span></div><div class="row"><h1>${esc(title)}</h1>${extra}</div><div class="meta">${desc}</div>`
}
function actionRow(a){
 const archive=!active(a)
 const label=archive?'恢复':a.bucket==='decide'?'核对':'更新'
 return `<div class="todo">
 <button class="todo-open" data-act="inspect" data-id="${a.task}" data-action-id="${a.id}" aria-label="查看任务书 · ${esc(a.title)}">
 <strong>${esc(a.title)}</strong>
 <span class="lineage">${pathText([...a.path,a.task_title])}</span>
 ${a.notice?`<span class="due-notice">${esc(a.notice)}</span>`:''}
 ${a.due?`<span class="small">跟进备注 · ${esc(a.due)}</span>`:''}
 ${archive?tag(a.bucket==='done'?'已完成':'已移出'):''}
 </button>
 ${btn(archive?'restore_personal':'personal',label,a.id,'outline')}
 </div>`
}
function dashboard(){
 const list=own(),s=data.status,archive=data.actions.filter(a=>!active(a))
 if(sectionFilter==='archive'&&!archive.length)sectionFilter='all'
 const categories=Object.entries(buckets).filter(([key])=>list.some(a=>a.bucket===key))
 const notices=list.filter(a=>a.bucket==='decide')
 const head=`<div class="page-intro"><div><h1>我的待办</h1><p class="sub">${list.length?list.length+' 项个人行动':'当前没有需要你跟进的行动'}${notices.length?'，其中 '+notices.length+' 项需要核对':''}</p></div>
 ${archive.length?btn('archive',sectionFilter==='archive'?'返回待办':'已结束 '+archive.length):''}</div>`
 if(sectionFilter==='archive')return head+art('已结束的个人行动',archive.map(actionRow).join('')||empty('暂无已结束的行动'))
 return head+(panel?.intro?.()||'')+(list.length?categories.map(([k,name])=>{
  const items=list.filter(a=>a.bucket===k)
  return `<section class="todo-group ${k}"><div class="group-title">${icon(groupIcon[k])}<h2>${name}</h2><span>${items.length}</span></div>
  <div class="entries">${items.map(actionRow).join('')}</div></section>`
 }).join(''):empty('当你承接工作、收到明确的分工或等待反馈时，接力会在这里列出下一步。'))+
 `<p class="footnote">群消息覆盖至 ${fmt(s.latest)}　·　${s.source==='realtime'?'实时来源':'本机快照'}</p>`
}
function project(){
 const groups=roots()
 const total=data.tasks
 const pre=total.reduce((n,t)=>n+t.before.length,0)
 function node(t){
  return `<li>${jump(t.id,`<div><strong>${esc(t.title)}</strong>${score(t)}${t.mine?tag('与我有关','info'):''}</div><span>${stage(t)}${icon('chevron')}</span>`,'node')}
  ${t.before.length?`<div class="depends">前置工作 ${t.before.map(id=>jump(id)).join('')}</div>`:''}
  ${t.children.length?`<ul>${t.children.map(id=>node(taskBy(id))).join('')}</ul>`:''}</li>`
 }
 return heading('项目任务树',`<span>${total.length} 项工作</span><span>${total.filter(t=>t.parent).length} 个子项</span><span>${pre} 条前置关系</span>`)+
 `<p class="guide">沿树枝查看工作归属。选择一项工作，打开任务书和判断依据。</p>`+
 (groups.map(([name,ts])=>`<section class="branch"><h2>${esc(name)}</h2><ul>${ts.map(node).join('')}</ul></section>`).join('')||empty('等待项目形成第一项工作。'))
}
function refs(events){
 const ids=[...new Set(events)].filter(id=>changes().some(e=>e.id===id))
 return ids.length?`<button class="ref" data-act="refs" data-ids="${ids.join(',')}">${icon('file')} 依据 ${ids.length}</button>`:''
}
function relation(t){
 const labels={parent:['上级任务','子任务'],requires:['前置工作','后续工作'],related:['相关工作','相关工作']}
 const links=t.links.map(l=>{
  const direct=l.task===t.id,other=direct?l.target:l.task
  return `<div class="edge"><div class="row">${tag(labels[l.kind][direct?0:1])}${jump(other)}
  ${l.origin==='user'?tag('本人整理','good'):'<small>接力推断</small>'}</div>
  <p>${esc(l.reason)} ${refs(l.evidence)}</p></div>`
 }).join('')
 const common=t.shared.map(o=>`<div class="row">${jump(o.id)}<small>共用消息 ${o.refs.map(n=>'#'+n).join('、')}</small></div>`).join('')
 const summary=t.children.length?`<div class="rollup">${score(t)}　${t.rollup.pending} 个子项含待核变化</div>`:''
 return art('工作关系',summary+(links||'<p class="sub">暂未建立上下级或依赖关系。</p>')+
 (common?`<details class="fold"><summary>共同来源 · ${t.shared.length} 项工作</summary><p class="small">这些工作引用过相同的群消息。前置关系单独列出。</p>${common}</details>`:''),btn('relations','整理关系',t.id))
}
function work(t){
 if(!t)return empty('这项工作已更新，请回到任务树。')+nav('project','返回任务树')
 const actions=data.actions.filter(a=>a.task===t.id&&active(a))
 actions.sort((a,b)=>Number(b.id===listPosition?.actionId)-Number(a.id===listPosition?.actionId))
 const first=actions[0],f=t.book,r=t.reading||{}
 const title=first?.title||t.title
 const checking=first?.bucket==='decide'
 const badge=first?(checking?'待你确认':buckets[first.bucket]):t.status
 const fields={goal:'目标',result:'交付成果',requirements:'工作指导',roles:'分工',deadline:'期限',acceptance:'验收',progress:'进展',priority:'优先顺序',next:'团队下一步',blocked:'等待交付',decision:'待决定'}
 const goal=r.goal||f.goal?.text||''
 const who=checking?'接力建议由你跟进，等你核对归属。':
   first?.bucket==='wait'?'你正在等待这项工作的后续反馈。':
   first?.bucket==='later'?'你已把这项工作留到稍后处理。':
   first?'你负责跟进这项行动。':(f.roles?.text?.split(/[。；，]/)[0]||'')
 const description=[who,goal].filter(Boolean).map(t=>/[。！？]$/.test(t)?t:t+'。')
 const guide=r.steps||[f.requirements?.text,f.result?.text].filter(Boolean)
 const steps=guide.map(x=>`<li>${esc(x)}${/[。！？]$/.test(x)?'':'。'}</li>`).join('')
 const arrange=[['分工',f.roles?.text],['期限',f.deadline?.text],['验收',f.acceptance?.text],
   ['优先顺序',r.priority],['团队下一步',f.next?.text]].filter(x=>x[1])
 const events=[...t.events].sort((a,b)=>Number(b.id===selected)-Number(a.id===selected)||b.id-a.id)
 const files=[...new Set(events.filter(e=>!['已排除','已更正'].includes(e.decision)).flatMap(e=>e.refs))].map(id=>extra.find(f=>f.id===id)).filter(Boolean)
 const records=events.map(e=>{
   const used=Object.entries(f).filter(([,v])=>v.events.includes(e.id)).map(([k])=>k==='progress'&&r.priority&&!r.progress?'优先顺序':fields[k]).filter(Boolean)
   if(r.events?.includes(e.id))used.unshift('任务说明')
   return (used.length?`<small class="source-use">用于${esc([...new Set(used)].join('、'))}</small>`:'')+eventRow(e,true)
 }).join('')
 function fold(key,name,body,note='',open=false){
   return `<details class="drawer" data-fold="${t.id}-${key}" ${open?'open':''}><summary>${icon('chevron')}${name}<small>${esc(note)}</small></summary><div class="drawer-body">${body}</div></details>`
 }
 const back={overview:'项目全景',mine:'我的待办',pending:'团队待核',project:'任务树',recent:'最近变化',files:'群聊材料'}
 const trail=[esc(t.area),...t.ancestors.map(id=>jump(id)),esc(t.title)].filter(Boolean)
 const controls=actions.map((a,i)=>`<div class="task-actions">${i?'<strong>'+esc(a.title)+'</strong>':''}
    ${btn('personal',a.bucket==='decide'?'核对':'更新',a.id,i?'outline':'primary')}
    ${i===0&&t.pending?btn('review','核对变化 · '+t.pending,t.id,'outline'):''}
    ${i===0&&!t.pending&&events.length?btn('review','查看记录与纠错',t.id):''}</div>`).join('')
 return `<article class="reader">
 <div class="crumbs">${btn('returnList','‹ '+esc(back[returnTo]||'返回'))}
 <span class="lineage" aria-label="任务树位置">${trail.join('<span class="slash">/</span>')}</span></div>
 <div class="reader-kicker">任务书 #${t.id}<span>·</span>第 ${t.ver} 版 ${tag(badge,checking?'warn':'info')}${t.book_current?'':tag('依据已更新','warn')}</div>
 <h1>${esc(title)}</h1>
 ${r.notice?`<p class="alert">${icon('clock')}${esc(r.notice)}</p>`:''}
 <p class="purpose">${esc([...new Set(description)].join('')||'工作安排还需要补充依据。')}</p>
 ${first?.due?`<p class="sub">跟进备注 · ${esc(first.due)}</p>`:''}
 ${steps?`<div class="instructions"><h2>工作指导</h2><ol>${steps}</ol></div>`:''}
 ${r.progress?`<p class="actual"><strong>工作进展</strong>${esc(r.progress)}</p>`:''}
 ${controls||`<div class="task-actions">${t.pending?btn('review','核对变化 · '+t.pending,t.id,'primary'):''}${btn('newPersonal','加入我的待办',t.id,'outline')}</div>`}
 ${fold('arrange','分工、期限与验收安排',arrange.map(([k,v])=>`<p><b>${k}</b>${esc(v)}</p>`).join('')||empty('暂未约定具体安排'))}
 ${fold('sources','工作依据与核对',records||empty('等待原始依据'),events.length+' 条记录',!!selected)}
 ${fold('relations','工作关系',relation(t),t.links.length+' 项关联')}
 ${t.feedback.length?fold('reply','已反馈人员',esc(t.feedback.join('、')),t.feedback.length+' 人'):''}
 ${files.length?fold('files','相关材料',`<div class="grid">${files.map(fileCard).join('')}</div>`,files.length+' 份'):''}
 <div class="reader-end">${actions.length?btn('newPersonal','添加其他职责',t.id):''}${panel?'':btn('ask',icon('chat')+' 在 DSH 追问',t.id)}</div>
 </article>`
}

function toast(s){clearTimeout(noticeTimer);$('#toast').textContent=s;$('#toast').classList.add('show');noticeTimer=setTimeout(()=>$('#toast').classList.remove('show'),4000)}
async function api(path,payload,force){
 if(panel)return panel.api(path,payload,force)
 const r=await fetch('./api/'+path,payload?{method:'POST',headers:{'Content-Type':'application/json','X-Memflow':data.token},body:JSON.stringify(payload)}:{headers:data.local?{'X-Project':data.local.key}:{}})
 const d=await r.json();if(!r.ok)throw Error(d.detail||'需要刷新页面');return d
}
function eventRow(e,detail=false){
 const inactive=['已排除','已更正'].includes(e.decision)
 const to='task/'+e.task+'/'+e.id
 return `<div class="item" id="ev${e.id}"><div class="row">
 ${detail?tag(e.kind,'info'):nav(to,esc(e.title))}${e.decision==='已记录'?'':tag(e.decision,e.decision==='待确认'?'warn':'')}
 <span class="spacer"></span><small>${esc(e.refs.slice(0,4).map(i=>'#'+i).join(' '))}${e.refs.length>4?' 等':''}</small></div>
 <p>${esc(e.fact)}</p>
 ${detailed?`<div class="small">${esc(e.actors.join('、'))} · 事件 ${e.id} · v${e.revision} · ${esc(e.memory||'仅本地')} ${esc(e.recall)}</div>`:''}
 <div class="actions">
 ${e.decision==='待确认'?(detail?btn('accept','核对变化',e.id,'outline'):nav(to,'核对变化','outline')):''}
 ${btn('evidence','依据 · '+e.refs.length+' 条',e.id)}
 ${detail&&!inactive?btn('correct','纠错',e.id)+btn('move','调整归属',e.id)+btn('reject','排除',e.id):''}
 </div></div>`
}
function fileCard(f){
 return btn('file',`<span class="badge">${icon('file')}</span><div class="main"><h3>${esc(f.kind==='file'?f.body:label[f.kind]+' · #'+f.id)}</h3><small>${fmt(f.time)} · ${esc(f.state)}</small></div>${icon('chevron')}`,f.id,'card')
}
function render(){
 sidebar()
 const all=changes()
 const body=!data.status.bound&&view!=='sync'?welcome():view==='gate'?'<div class="page-intro"><h1>项目详情</h1></div><p class="sub">切换到详细模式查看项目关系、任务书和原始依据。</p><div class="actions">'+btn('openGate','切换详细模式',0,'primary')+nav('mine','返回我的待办')+'</div>':
 view==='project'?project():view==='mine'?(data.tasks.length?'':btn('settings','查看记录与分析设置',0,'outline'))+dashboard():view==='task'?work(current()):
 view==='sync'?settings():
 view==='files'?heading('群聊材料',`<span>已登记 ${extra.length} 项</span><span>点击查看提取结果和补齐状态</span>`)+
 art('需要核对',extra.filter(x=>['待补','图片待核','待授权转写','转写受限','提取受限'].includes(x.state)).map(fileCard).join('')||empty('已全部核对'))+
 art('全部材料',`<div class="grid">${extra.map(fileCard).join('')}</div>`):
 view==='pending'?heading('团队待核','这些是全项目的待核变化。个人清单只列出与你有关的行动。')+
 art('工作变化 · '+waiting().length,waiting().map(e=>eventRow(e)).join('')||empty('暂时没有新的变化需要确认')):
 heading('最近变化','按接力记录时间排列。点击依据可核对原消息时间。')+art('全项目 · '+all.length,all.map(e=>eventRow(e)).join(''))
 $('#main').innerHTML=`<div class="content">${body}</div>`
}
async function load(force=false){
 const seq=++serial
 try{
 if(view==='overview'){
  const state=await api('state')
  if(seq!==serial)return
  data=state
  if(state.status.bound)return overviewPane.load(seq,force)
  view='mine'
 }
 const next=await api(detailed||view==='task'?'state':'state?mode=compact',null,force)
 if(seq!==serial||next.unchanged)return true
 const requested=!panel&&new URLSearchParams(location.search).get('project')
 if(requested&&next.local.key!==requested){
   data=next;sidebar();$('#main').innerHTML=empty('该链接指向另一个项目。请切换到对应项目后再核对任务。')+btn('projects','切换项目',0,'outline');return true
 }
 const key=JSON.stringify(next.status)+routePath()+detailed+next.local.key
 if(!force&&key===lastKey){data.token=next.token;return}
 const list=view==='files'||view==='task'?await api('materials'):view==='sync'?await api('runs'):[]
 if(seq!==serial||$('#dialog').open&&!force)return
 const open=new Set([...document.querySelectorAll('#main details[open][data-fold]')].map(el=>el.dataset.fold))
 data=next;extra=list;render();lastKey=key
 if(view==='sync')checkWatch(false).catch(()=>{})
 const here=new URL(location.href)
 if(!panel&&here.searchParams.get('analyze')===data.local.key){
  here.searchParams.delete('analyze');history.replaceState(null,'',here)
  localOps.sync().catch(e=>toast(e.message))
 }
 for(const el of document.querySelectorAll('#main details[data-fold]'))if(open.has(el.dataset.fold))el.open=true
 return true
 }catch(e){
 if(seq!==serial)return
 const msg=panel?e.message:'读取失败，请刷新工作台。'+e.message
 if(!lastKey||!$('#main').childElementCount)$('#main').innerHTML=empty(msg)+btn('refresh','重新连接',0,'outline')
 toast(msg);return false
 }
}
function modal(title,body){
 const d=$('#dialog')
 d.innerHTML=`<div class="head row apart"><h2>${esc(title)}</h2><button data-act="close" aria-label="关闭">${icon('close')}</button></div><div class="inner">${body}<p id="err" role="alert"></p></div>`
 if(!d.open)d.showModal()
 d.scrollTop=0
}

let draft

function reviewSources(ctx){
 const list=ctx.messages
 const record=m=>`<blockquote><small>${esc(m.name)} · ${esc(fmt(m.time))} · ${esc(label[m.kind]||m.kind)} #${m.id}</small>
 <p>${esc(m.text||'此条消息只有附件，可在任务书查看。')}</p></blockquote>`
 if(!list.length)return ctx.events.map(e=>`<p>事件 #${e.id} · ${esc(e.fact)}</p>`).join('')||
    '<p>原依据已变化，请回到任务书核实。</p>'
 return record(list[0])+(list.length>1?
  `<details><summary>其余 ${list.length-1} 条依据</summary>${list.slice(1).map(record).join('')}</details>`:'')
}
async function reviewPersonal(a){
 const request=draft={op:'review_personal',task:a.task,ver:a.task_ver,action_id:a.id,action_ver:a.ver}
 modal('核对这项工作是否由你跟进',`<div class="review-body">
 <span class="small">接力建议的行动</span><h3>${esc(a.title)}</h3>
 <h4>为什么可能与你有关</h4><p>${esc(a.reason||'群聊提到了可能与你相关的分工。')}</p>
 <h4>群聊或纪要依据</h4><div id="review-source" aria-live="polite">正在读取依据…</div>
 <fieldset disabled><legend>这项工作由你跟进吗？</legend>
 <label><input name="review" type="radio" value="follow">由我跟进</label>
 <label><input name="review" type="radio" value="unrelated">与我无关</label>
 </fieldset>
 <div class="actions"><button class="primary" data-act="commit" disabled>保存核对结果</button>${btn('close','取消')}</div></div>`)
 const source=$('#review-source')
 let ctx
 try{ctx=await api('review?ids='+a.id)}catch(error){
  if(source.isConnected)source.textContent=error.message+' 请关闭后刷新待办。'
  return
 }
 if(request!==draft||!source.isConnected||!$('#dialog').open)return
 if(ctx.task!==a.task||ctx.ver!==a.task_ver||ctx.action_ver!==a.ver){
   source.textContent='这项行动已更新，请关闭并刷新待办。'
   return
 }
 source.innerHTML=reviewSources(ctx)
 const choices=$('.review-body fieldset')
 choices.disabled=false
 choices.addEventListener('change',()=>{$('.review-body [data-act=commit]').disabled=false})
}
function personalForm(a,t){
 if(a?.bucket==='decide')return reviewPersonal(a)
 const used=new Set(data.actions.filter(b=>b.task===t.id&&active(b)).map(b=>b.scope))
 const available=scopes.filter(s=>!used.has(s))
 if(!a&&!available.length){toast('各项职责均已有个人行动，请直接更新');return}
 draft={op:a?'edit_personal':'add_personal',task:t.id,ver:a?a.task_ver:t.ver,action_id:a?.id||0,action_ver:a?.ver||0}
 const group=a?.bucket||'do'
 const title=a?'更新个人待办':'加入我的待办'
 const scope=a?'':`<label>我的职责<select id="scope">${available.map(x=>`<option>${esc(x)}</option>`).join('')}</select></label>`
 const fields=`<label>我要完成的行动<textarea id="value" maxlength="200" placeholder="写下你要跟进的具体事项">${esc(a?.title||'')}</textarea></label>
 <label>行动状态<select id="status">${Object.entries(buckets).filter(([k])=>k!=='decide').map(([k,v])=>`<option value="${k}" ${k===group?'selected':''}>${v}</option>`).join('')}</select></label>
 <label>跟进备注（选填）<input id="due" maxlength="80" value="${esc(a?.due||'')}" placeholder="收到新版原型后核对"></label>`
 modal(title,`<h3>${esc(t.title)}</h3>${scope}${fields}
 <p class="small">备注仅供自己查看。团队分工、期限和验收保持原样。</p>
 <div class="actions">${btn('commit',a?'保存修改':'加入待办',0,'primary')}
 ${a?btn('finish_personal','标记完成',a.id,'outline')+btn('remove_personal','移出待办',a.id):''}</div>`)
}
function relationForm(t){
 const direct=t.links.filter(l=>l.task===t.id)
 const existing=direct.map((l,i)=>`<div class="row apart"><span>${esc({parent:'上级',requires:'前置',related:'相关'}[l.kind])} · ${esc(taskBy(l.target).title)}</span>${btn('hideLink','移除',i)}</div>`).join('')
 draft={op:'set_link',task:t.id,ver:t.ver,action_ver:data.status.book_revision}
 modal('整理工作关系',`<h3>${esc(t.title)}</h3>${existing}
 <label>关系<select id="status"><option value="requires">依赖以下工作</option><option value="parent">属于以下上级任务（替换原上级）</option><option value="related">与以下工作相关</option></select></label>
 <label>另一项工作<select id="target">${data.tasks.filter(o=>o.id!==t.id).map(o=>`<option value="${o.id}">#${o.id}　${esc(o.title)}</option>`).join('')}</select></label>
 <label>原因<textarea id="value" maxlength="180" placeholder="写明上级目标或需要的成果"></textarea></label>
 <p class="small">保存在本机项目中。其他任务指向本项的关系可进入对方任务书调整。</p><div class="actions">${btn('commit','保存关系',0,'primary')}${btn('close','取消')}</div>`)
}
function showRefs(ids){
 const records=changes().filter(e=>ids.includes(e.id))
 modal('判断依据',records.map(e=>`<article class="item"><div class="row">${tag(e.kind,'info')}<span class="small">${esc(e.decision)}　事件 #${e.id}</span></div><p>${esc(e.fact)}</p>
 <p class="small">${esc(e.actors.join('、'))} ${esc(e.recall)}</p>
 ${btn('evidence',icon('chat')+' 查看原消息（'+e.refs.length+'）',e.id,'outline')}</article>`).join('')||empty('这条依据已更新，请刷新查看。'))
}
async function action(op,id,b){
 if(localOps[op])return localOps[op](id,b)
 if(op==='overview')return overviewPane.click(b)
 const t=current(),e=changes().find(x=>x.id===id)
 if(op==='detail'||op==='simple'||op==='mode'){setMode(op==='detail'||op==='mode'&&!detailed);return}
 if(op==='review'){
   const d=$('[data-fold="'+id+'-sources"]')
   d.open=true
   const next=Array.from(d.querySelectorAll('.item')).find(el=>el.querySelector('[data-act=accept]'))
   ;(next||d).scrollIntoView({block:'center',behavior:'smooth'})
   return
 }
 if(op==='refresh'){if(await load(true))toast('已刷新');return}
 if(op==='returnList'){setMode(returnTo!=='mine'||detailedBeforeTask,returnTo);return}
 if(op==='inspect'){
  rememberList(Number(b.dataset.actionId))
  if($('#dialog').open)$('#dialog').close()
  go('task/'+id);return
 }
 if(op==='openGate'){setMode(true,routePath());return}
 if(op==='settings'){if($('#dialog').open)$('#dialog').close();setMode(true,'sync');return}
 if(op==='archive'){sectionFilter=sectionFilter==='archive'?'all':'archive';render();return}
 if(op==='refs'){showRefs(b.dataset.ids.split(',').map(Number));return}
 if(op==='personal'||op==='newPersonal'){
  const a=op==='personal'?data.actions.find(a=>a.id===id):null
  return personalForm(a,a?{id:a.task,title:a.task_title}:t)
 }
 if(op==='relations'){relationForm(t);return}
 if(op==='hideLink'){
  const edge=t.links.filter(l=>l.task===t.id)[id]
  draft={...draft,op:'hide_link',target:edge.target,status:edge.kind}
  modal('移除这条关系？',`<p>${esc(t.title)} / ${esc(taskBy(edge.target).title)}</p><div class="actions">${btn('commit','确认移除',0,'primary')}${btn('close','取消')}</div>`);return
 }
 if(['finish_personal','remove_personal','restore_personal'].includes(op)){
  const a=data.actions.find(x=>x.id===id)
  draft={op,task:a.task,ver:a.task_ver,action_id:a.id,action_ver:a.ver}
  const title={finish_personal:'完成个人行动',remove_personal:'移出我的待办',restore_personal:'恢复个人行动'}[op]
  modal(title,`<h3>${esc(a.title)}</h3><p class="sub">只更新你的个人行动。原有团队记录和分工保留。</p><div class="actions">${btn('commit','确认'+title,0,'primary')}${btn('close','取消')}</div>`);return
 }
 if(op==='menu'){document.body.classList.toggle('menu');return}
 if(op==='close'){$('#dialog').close();return}
 if(op==='key'){
  modal('连接项目 MemoraX','<p>粘贴本项目独立的 API Key。接力用当前 Windows 用户的凭据保护功能保存在本机。保存后允许主动查询。点击同步后会向 MemoraX 发送提炼的事件。</p><label>项目 API Key<input id="key" type="password" autocomplete="off" maxlength="2048"></label><div class="actions">'+btn('saveKey','保存并启用',0,'primary')+btn('close','取消')+'</div>')
  return
 }
 if(op==='saveKey'){
 if(panel)return
  const input=$('#key')
  const res=await fetch('./api/project-key',{method:'POST',headers:{'Content-Type':'text/plain','X-Memflow':data.token},body:input.value.trim()})
  input.value=''
  if(!res.ok)throw Error('保存失败，请核对项目密钥格式')
  $('#dialog').close();toast('已保存。点击同步后再发送。');await load(true);return
 }
 if(op==='ask'){
 const task=data.tasks.find(t=>t.id===id)
 const text='请用接力插件查看 微信项目工作 #'+task.id+'「'+task.title+'」的当前版本。告诉我下一步、需要确认的变化和对应群消息依据。'
 modal('在 DSH 里追问',`<p>把下面的问题带入已安装接力插件的 DSH 对话。</p><textarea id="question" readonly>${esc(text)}</textarea>${btn('copy','复制问题',0,'primary')}`);return
 }
 if(op==='copy'){await navigator.clipboard.writeText($('#question').value);$('#dialog').close();toast('已复制，可以粘贴到 DSH');return}
 if(op==='file'||op==='evidence'){
 const ids=op==='file'?[id]:e.refs
 const ms=await api('evidence?ids='+ids.join(','))
 const f=op==='file'?extra.find(x=>x.id===id):null
 modal(op==='file'?'材料详情':'群聊依据 · '+ms.length+' 条',ms.map(m=>`<article class="item">
 <div class="row"><h3>${esc(m.name)}</h3>${tag(label[m.kind]||m.kind)}${m.state?tag(m.state):''}<small>#${m.id} · ${esc(m.time)}</small></div>
 <p>${esc(m.body)}</p>${m.reply?btn('file','回看引用 #'+m.reply,m.reply):''}
 ${m.kind==='image'&&['已归档','已识别','图片待核'].includes(m.state)?`<img class="original" ${panel?`data-image="${m.id}"`:`src="./api/image/${m.id}"`} alt="群聊原图 #${m.id}">`:''}
 ${m.material?`<details open><summary>提取内容</summary><pre>${esc(m.material)}</pre></details>`:''}
 ${m.state==='待补'?'<p>文件缺失或校验未通过，请重新导入含附件的文件。</p>':''}</article>`).join('')+
 (f?.reason?`<p>${esc(f.reason)}</p>`:'')+(f&&['待授权转写','暂缓','转写受限','提取受限'].includes(f.state)?btn('sync','选择材料与分析范围',0,'outline'):''));
 if(panel)for(const img of document.querySelectorAll('[data-image]')){
   try{img.src=await api('image?ids='+img.dataset.image)}catch(error){img.replaceWith(error.message)}
 }
 return
 }
 if(['accept','reject','correct','move'].includes(op)){
 draft={op,task:t.id,ver:t.ver,eid:id}
 const title={accept:'核对这项变化',reject:'排除这项判断',correct:'更正事件',move:'调整事件归属'}[op]
 let body=`<h3>${esc(t.title)} · v${t.ver}</h3><p class="sub">团队下一步 · ${esc(t.action)}</p>`
 body+=`<pre>${esc(e.fact)}</pre>`
 if(op==='accept'){
 const personal=e.kind==='个人承诺'&&e.proposal.owner==='我'&&e.actors.includes('我')
 body+=`<p>涉及 · ${esc(e.actors.join('、')||'待核')}　时间 · ${esc(e.proposal.due||'待核')}</p><p>${personal?'确认后更新我的行动和跟进备注。':'仅记录你已核对。团队分工、正式期限、验收和他人的承接继续待确认。'}</p>`
 }
 if(op==='correct')body+='<label>应如何理解这条记录？<textarea id="value" maxlength="400" placeholder="例如，我只是确认收到资料。"></textarea></label>'
 if(op==='reject')body+='<p>原消息会保留。这条判断退出当前依据，相关任务书将在下一轮更新。</p>'
 if(op==='move')body+=`<label>调整到<select id="target">${data.tasks.filter(x=>x.id!==t.id).map(x=>`<option value="${x.id}">${esc(x.title)}</option>`).join('')}</select></label>`
 modal(title,body+`<div class="actions">${btn('commit','确认'+(op==='accept'?'核对':'保存'),0,'primary')}${btn('close','取消')}</div>`);return
 }
 let payload={op,eid:id}
 if(op==='commit'&&draft.op==='review_personal'){
  const decision=$('input[name=review]:checked')?.value
  if(!decision)throw Error('请选择是否由你跟进')
  payload={...draft,decision}
 }else if(op==='commit'){
  payload={...draft,text:$('#value')?.value||'',due:$('#due')?.value||'',scope:$('#scope')?.value||'',
   status:$('#status')?.value||draft.status||'',target:Number($('#target')?.value||draft.target||0)}
 }
 if(op==='sync'&&data.status.paused)payload.op='resume'
 if(panel&&op!=='commit')throw Error('请直接在面板中确认要更新的事项。')
 const pendingForm=$('#dialog').firstElementChild
 const r=await api('action',payload)
 if($('#dialog').open&&pendingForm===$('#dialog').firstElementChild)$('#dialog').close()
 toast(payload.decision==='follow'?'已移入“需要我做”':payload.decision==='unrelated'?'已移出我的待办':payload.op==='finish_personal'?'已移入“已结束”':r.busy?'后台正在运行':payload.op==='sync'?'整理已启动':'已保存')
 if(!$('#dialog').open)await load(true)
 setTimeout(()=>{if(!$('#dialog').open)load()},1600)
}
document.addEventListener('click',async ev=>{
 const b=ev.target.closest('button')
 if(!b){if(!ev.target.closest('aside'))document.body.classList.remove('menu');return}
 if(b.dataset.nav){
   if(b.dataset.nav.startsWith('task/'))rememberList()
   document.body.classList.remove('menu')
   if(b.dataset.nav==='sync'&&!detailed){setMode(true,'sync');return}
   if(routePath()===b.dataset.nav){$('#main').scrollTop=0;return}
   sectionFilter='all'
   go(b.dataset.nav);return
 }
 if(panel&&!ev.isTrusted)return
 if(b.dataset.act){b.disabled=true;try{await action(b.dataset.act,Number(b.dataset.id),b)}catch(e){if($('#dialog').open){$('#err').textContent=e.message;$('#err').scrollIntoView({block:'nearest'})}else toast(e.message)}finally{b.disabled=false}}
})
$('#search').addEventListener('input',e=>{filter=e.target.value.trim();tree()})
$('#glass').innerHTML=icon('search')
async function reroute(){
 if($('#dialog').open)$('#dialog').close()
 const from=view
 if(from==='overview'&&typeof overviewPane!=='undefined')overviewPane.remember()
 locationState()
 const restore=from==='task'&&view===returnTo&&listPosition
 if(restore){
  sectionFilter=restore.sectionFilter
  filter=restore.filter
  $('#search').value=filter
 }
 const loaded=await load(true)
 if(!loaded)return
 if(view!=='overview')$('#main').scrollTop=restore?.top||0
 if(restore?.actionId)document.querySelector(`.todo-open[data-action-id="${restore.actionId}"]`)?.focus({preventScroll:true})
 if(selected)document.getElementById('ev'+selected)?.scrollIntoView({block:'center'})
}
if(!panel)window.addEventListener('hashchange',reroute)
if(!panel&&!location.hash&&detailed)history.replaceState(null,"","#overview")
if(panel){
 window.addEventListener('memflow-route',e=>{if(!$('#dialog').open&&route!==e.detail)setMode(true,e.detail)})
 panel.ready.then(path=>{if(path){detailed=true;route=path}}).catch(()=>{}).then(reroute)
}else reroute()
setInterval(()=>{if((!document.hidden||data?.local?.busy)&&!$('#dialog').open&&lastKey)load()},panel?15000:5000)
