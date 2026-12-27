'use strict'
let pendingUpload=null,analysisScope=null,openAnalysis=false
function welcome(){
 const r=data.local.runner
 return `<section class="welcome"><div class="eyebrow">接力  /  微信项目</div>
 <h1>从一段群聊，理清下一步</h1>
 <p>先用虚构的黑客松试一遍，或选一份自己的微信导出文件。<br>接力将记录保存在本机。你确认分析范围后，才会向模型发送文字。</p>
 <div class="actions">${data.local.catalog.length?btn('projects','继续已有项目',0,'outline'):''}${btn('replay','黑客松演示回放',0,'primary')}${btn('demo','立即体验',0,'outline')}${btn('upload','接入自己的微信群',0,'outline')}${btn('guide','怎样从微信导出？')}</div></section>
 <section class="trail"><div><b>01　选群与日期</b><p>打开 JSON 或 ZIP，核对群标识和本人身份。</p></div>
 <div><b>02　查阅本机记录</b><p>按日期合并正文。附件另存，缺失项可补齐。</p></div>
 <div><b>03　按需分析</b><p>在任务书中核对依据，决定要接手哪些事。</p></div></section>
 <div class="localbar">${tag('本机归档可用','good')} ${tag(r.cli?'已找到 DSH':'待安装 DSH',r.cli?'good':'warn')}
 ${tag(r.native?'DSH 模型按需检查':r.ready?'独立配置已就绪':'分析凭据待配置',r.ready?'info':'warn')} ${nav('sync','查看设置')}</div>`
}
function localBanner(){
 const s=data.status,l=data.local
 return `<div class="localbar">${l.key.startsWith('demo')?tag('虚构示例','info'):''} ${esc(l.first)} 至 ${esc(l.last)}
 · ${s.total} 条 · 已分析 ${s.analyzed} 条 ${btn('messages','查看原文')}${btn('projects','切换项目')}
 ${s.run?.stage?nav('sync',esc(s.run.stage)):''}</div>
 ${l.key.startsWith('demo')?'<p class="hint">试着在 DSH 里问「请用接力微信项目查一下，黑客松有哪些分工需要我核对？」</p>':''}
 ${!data.tasks.length?'<p class="hint">本机记录已就绪。点击下方“选择分析范围”选择日期和查看发送范围。</p>':''}`
}
function settings(){
 const s=data.status,l=data.local,r=l.runner
 return `<h1>本机与设置</h1>
 <div class="sync-block"><div class="row apart"><h2>${esc(s.project)}</h2>${btn('projects','切换项目')}</div>
 ${s.bound?localBanner()+'<p class="location">'+esc(l.folder)+'</p>':'<p>可以先体验示例。</p>'}
 ${btn('upload','接入自己的微信群',0,'outline')} ${btn('guide','导出指南')}</div>
 ${s.bound?`<div class="sync-block"><h2>本机更新检测</h2><p id="watchInfo">默认手动更新。启用后只检查指定目录内 JSON 和 ZIP 文件的名称、大小和修改时间。</p>
 <div class="localform"><label>微信导出目录<input id="watchPath" placeholder="粘贴本机文件夹完整路径"></label></div>
 ${btn('watch','启用或更换目录',0,'outline')} ${btn('unwatch','关闭检测')} ${btn('upload','手动更新')}</div>`:''}
 <div class="sync-block"><h2>DeepSeek Harness 分析</h2>
 <p>${r.native?'可选择桌面版已配置的模型。登录、服务地址与额度请在 DSH 对应提供方设置中核对。':'在 DSH 桌面版打开可选宿主模型。'} 独立命令行配置${r.ready?'已检测到':'可选，详见《先读我》'}。</p>
 <p class="sub">每次只分析你确认的范围。对话查询的结果可能进入对话模型，完整原文在本机查看。</p>${s.bound?(l.busy?btn('pause','暂停后续发送',0,'outline'):btn('sync','选择分析范围',0,'primary')):''}</div>
 ${s.bound?`<div class="sync-block"><h2>MemoraX 项目记忆　${tag(s.memory_enabled?'已启用':'已关闭')}</h2>
 <p>配置后可主动查询，点击同步会把提炼的工作事件发送到 platform.memoraxai.com。</p>
 ${btn('key',s.memory_configured?'更新项目凭据':'配置项目凭据',0,'outline')}
 ${s.memory_configured?btn(s.memory_enabled?'pauseMemory':'resumeMemory',s.memory_enabled?'暂停':'启用'):''}
 ${s.memory_enabled?btn('flush','同步工作事件'):''}</div>`:''}
 ${art('最近操作',extra.map(x=>`<p><b>${esc(x.stage)}</b>　${esc(x.started.replace('T',' '))}<br>${esc(x.note)}</p>`).join('')||empty('暂无记录'))}
 ${window.parent===window?btn('quit','退出工作台',0,'outline'):''}`
}
const options=(rows,selected)=>rows.map(([id,label])=>`<option value="${esc(id)}" ${id===selected?'selected':''}>${esc(label)}</option>`).join('')
const dates=(first,last)=>`<div class="datepair"><label>起始日<input id="first" type="date" value="${esc(first)}"></label><label>结束日<input id="last" type="date" value="${esc(last)}"></label></div>`
const range=()=>({first:$('#first').value,last:$('#last').value})
function selectedGroup(){
 const g=pendingUpload.groups.find(x=>x.id===$('#group').value)
 $('#range').innerHTML=`<p>全群共 ${g.count} 条，缺 ${g.missing} 个附件。项目保存在 ${esc(pendingUpload.folder)}。日期包含首尾两天，使用电脑时区。</p>${dates(g.first,g.last)}
 <label>我在群里的身份<select id="me">${options([['','请选择本人'],...g.people.map(([k,v])=>[k,v+' · '+k])],g.suggest)}</select></label>
 ${!g.suggest&&!g.conflict?`<label>本人没有发过言时，填写已核对的稳定账号标识<input id="manualMe" placeholder="请使用账号标识，勿用昵称" maxlength="160"></label>`:''}
 ${g.conflict?'<p>本人标记冲突，请重新核对源文件。</p>':''}
 <p class="sub">请确认群和账号标识。相同标识会合并到已有项目。</p>`
}
async function activate(key){
 const target=new URLSearchParams(location.search).get('project')
 if(target===key&&location.hash.startsWith('#task/')){location.reload();return}
 const u=new URL(location.href)
 u.searchParams.delete('project')
 if(openAnalysis)u.searchParams.set('analyze',key)
 u.hash='mine'
 history.replaceState(null,'',u)
 location.reload()
}
const localOps={
 replay(){
  const surface=document.body.dataset.entrypoint==='thread'?'thread':'main'
  location.assign('./replay.html?surface='+surface)
 },
 async pause(){await api('pause',{});toast('已请求暂停，已发出的请求可能仍会计费')},
 resetDemo(){modal('重置虚构示例','仅重置示例中的操作，保留本人导入的项目。'+btn('resetNow','确认重置',0,'primary'))},
 async resetNow(){const r=await api('reset-demo',{});activate(r.key)},
 async watch(){const path=$('#watchPath').value.trim();if(!path)throw Error('请填写导出目录');await api('watch',{path});await checkWatch(true)},
 async unwatch(){await api('watch',{path:''});await checkWatch(true)},
 guide(){
  modal('从微信到接力',`<p>按下面的步骤准备一个本人有权导出的群。</p><ol class="guide">
   <li>先定日期范围和附件类型。首次可选一天、几条文字和一个小附件。</li>
   <li>已有可读的 JSON 或 ZIP，可直接选文件。需要第三方导出工具时，先看包内《微信导出指南》。官网 wuuud.com，核验发布渠道、系统架构、签名和版本。</li>
   <li>在获准使用的导出功能中打开目标会话，选起止日期、消息 JSON 和所需附件。保留附件目录，可一起导出为 ZIP。</li>
   <li>在保存目录核对群标识、第一条和最后一条消息及附件。TXT 请重新选 JSON。</li>
   <li>在接力里预览群和本人账号，确认导入。默认保存在本机，分析需再次选择和确认。</li></ol>${btn('upload','选择本机文件',0,'primary')}`)
 },
 upload(){
  modal('导入群聊',`<div class="localform"><label>微信导出文件<input type="file" id="sourceFile" accept=".json,.zip"></label>
  <label>配套附件（单独选择 JSON 时可选）<input id="assets" type="file" multiple></label></div>
  <p class="sub">本机预览，合计上限 160 MB。ZIP 请保留原始目录。预览 10 分钟后过期。</p>
  <div class="actions">${btn('preview','预览会话',0,'primary')}${btn('guide','查看导出指南')}</div>`)
 },
 async preview(){
  const file=$('#sourceFile').files[0]
  if(!file)throw Error('请先选一个 JSON 或 ZIP')
  const list=[file,...$('#assets').files]
  if(list.reduce((n,f)=>n+f.size,0)>160*1024*1024)throw Error('文件合计超过 160 MB，请按日期分批')
  const header=new TextEncoder().encode(JSON.stringify(list.map(f=>[f.name,f.size])))
  const prefix=new DataView(new ArrayBuffer(4));prefix.setUint32(0,header.length)
  const res=await fetch('./api/preview',{method:'POST',headers:{'X-Memflow':data.token},body:new Blob([prefix,header,...list])})
  const result=await res.json()
  if(!res.ok)throw Error(result.detail||'文件读取失败')
  if(!$('#dialog').open||!$('#sourceFile'))return
  pendingUpload={...result,sourceNames:[file.name]}
  modal('核对群和本人',`<div class="localform"><label>本次只导入一个群<select id="group">${options(result.groups.map(g=>[g.id,g.label+' · '+g.group+(g.account?' · '+g.account:'')]))}</select></label>
  <div id="range"></div></div><div class="actions">${btn('import','确认导入本机',0,'primary')}${btn('close','取消')}</div>`)
  $('#group').onchange=selectedGroup
  selectedGroup()
 },
 async import(){
  const r=await api('import',{code:pendingUpload.code,group:$('#group').value,sourceNames:pendingUpload.sourceNames,me:$('#manualMe')?.value.trim()||$('#me').value,confirmedIdentity:!!$('#manualMe')?.value.trim(),...range()})
  pendingUpload=null
  data.local.key=r.key

  modal(r.stage,`<p>${esc(r.note)}</p><p>正文、原始 JSON 和导入清单已保存在</p><p class="location">${esc(r.folder)}</p>
   <p>缺附件可重新导入带附件的同一份记录。需要模型整理时，请选择分析范围并确认。</p>${btn('enter','查看项目',0,'primary')} ${btn('begin','选择分析范围')}`)
  $('#dialog').addEventListener('close',()=>activate(r.key),{once:true})
 },
 begin(){openAnalysis=true;$('#dialog').close()},
 enter(){ $('#dialog').close() },
 async demo(){const r=await api('demo',{});activate(r.key)},
 async projects(){
  const s=await api('state')
  const requested=new URLSearchParams(location.search).get('project')
  const catalog=s.local.catalog
  modal('项目与设置',`<p>工作台与 DSH 查询使用相同的当前项目。</p>
  ${catalog.length?`<div class="localform"><label>群、群标识和账号<select id="catalog">${options(catalog.map(x=>[x.key,x.label+' · '+x.dates+' · '+x.group+' · '+x.me]),requested||s.local.key)}</select></label></div>${btn('switch','打开所选项目',0,'primary')}`:''}
  ${btn('replay','黑客松演示回放',0,'outline')} ${btn('settings','本机与设置',0,'outline')} ${btn('demo','打开虚构示例')} ${s.local.key==='demo2'?btn('resetDemo','重置虚构示例'):''} ${btn('upload','导入群聊')}`)
 },
 async switch(){const r=await api('switch',{key:$('#catalog').value});activate(r.key)},
 async messages(page){
  const list=await api('messages?page='+page)
  modal('本机原文 · 第 '+(page+1)+' 页',`<div class="actions">${page?btn('messages','上一页',page-1):''}${(page+1)*40<data.status.total?btn('messages','下一页',page+1):''}</div>`+
    list.map(m=>`<article class="sourceRow"><b>${esc(m.name)}</b>　${esc(m.time)}　#${m.id}　${esc(m.state)}<pre>${esc(m.body)}</pre></article>`).join(''))
 },
 async sync(){
  const l=data.local
  modal('选择分析范围','正在检查 DSH 可用模型…')
  const models=await api('models')
  if(!$('#dialog').open)return
  const box=(key,text)=>`<label><input type="checkbox" value="${key}" name="permission"> ${text}</label>`
  modal('选择分析范围',`<h3>${esc(data.status.project)}</h3><div class="localform">${dates(l.pending||l.first,l.last)}
    <label>接收资料的模型<select id="model">${options([['','请选择模型或独立配置'],...models.map(m=>[m.id,m.label])])}</select></label></div>
    ${models.length?'':'<p class="hint">请在 DSH 中配置可用模型并重启。独立命令行配置见《先读我》。本机项目可继续查阅。</p>'}
    <p>默认分析消息文字。选中的材料会先在本机提取，再把提取文字交给模型。原件留在本机。</p>
    <div class="permissions">${box('file','文档')}${box('image','图片文字')}${box('chatHistory','合并转发')}${box('voice','相关短语音（最长 60 秒）')}
    ${btn('media','逐项选择语音或视频')}<div id="individual"></div>
    ${box('history','引用既有项目资料，包括此前最多 14 条文字、近期任务以及全部既有事件、工作线和关系摘要')}
    ${data.status.memory_enabled?box('read','按需检索本项目 MemoraX 记忆')+box('write','向 MemoraX 发送本次新增有效事件，旧队列另选'):''}</div>
    <p>每批最多 95 条、约 2.35 万字。单条过长会节选首尾。确认一次可连续处理全部批次。</p>
    ${btn('scope','预览发送范围',0,'primary')}`)
  for(const el of document.querySelectorAll('.datepair input'))el.onchange=()=>$('#individual').replaceChildren()
 },
 async media(){
  const list=await api('media?'+new URLSearchParams(range()))
  $('#individual').innerHTML=list.map(x=>`<label><input type="checkbox" name="individual" value="${x.id}"> #${x.id}　${esc(x.time)} · ${x.kind==='voice'?'语音':'视频'}，最多前 10 分钟</label>`).join('')||'没有待转写的材料'
 },
 async scope(){
  const chosen=name=>[...document.querySelectorAll('input[name='+name+']:checked')].map(x=>x.value)
  const types=chosen('permission'),model=$('#model').value
  if(!model)throw Error('请先选择接收资料的模型')
  const params={types,model,individual:chosen('individual').map(Number),history:types.includes('history'),read:types.includes('read'),write:types.includes('write')}
  const target=$('#model').selectedOptions[0].text
  const s=analysisScope=await api('scope',{...range(),options:params})
  const project=data.local.catalog.find(x=>x.key===data.local.key)
  modal('确认本次分析',`<h3>${esc(data.status.project)}</h3><p>群 ${esc(project.group)} · 本人 ${esc(project.me)}</p>
   <p>${esc(s.first)} 至 ${esc(s.last)}，待处理 ${s.count} 条，发送 ${s.sent} 条。连续处理约 ${Math.ceil(s.count/95)} 批或更多，另有任务书与全景整理。</p>
   <p>文字与引用编号。附加材料　${s.options.types.map(k=>({file:'文档',image:'图片文字',chatHistory:'转发',voice:'短语音'})[k]).join('、')||'无'}　${s.options.individual.map(i=>'#'+i).join(' ')}</p>
   <p>${params.history?'已选既有文字与项目摘要，共 '+s.prior+' 条历史事件。':s.prior?'本次仅整理新事件。生成完整任务书和全景需选择引用既有项目资料。':'只使用本次资料。'}</p>
   <p>MemoraX　${params.read?'允许查询':'关闭查询'} · ${params.write?'允许写入':'关闭写入'}</p>
   <p>服务　<b>${esc(target)}</b><br>替换成员名后仍可能含个人信息。DSH 和服务方可能保留请求并按用量收费。取消将停止本次提交。</p>
   ${s.count||params.history&&s.prior?btn('analyze','确认并交给 DSH 分析',0,'primary'):'本次没有待分析的资料。'}
   ${btn('sync','调整范围')} ${btn('close','取消')}`)
 },
 async analyze(){await api('analyze',analysisScope);$('#dialog').close();toast('已开始本次分析。可在本机与设置查看进度');await load(true)},
 flush(){modal('同步到 MemoraX','<p>发送本项目排队中的工作事件，每次最多处理 15 项。请先核对记录和项目凭据。</p>'+btn('sendMemory','确认同步',0,'primary'))},
 async sendMemory(){await api('action',{op:'flush'});$('#dialog').close();await load(true)},
 async quit(){await api('stop',{});document.body.innerHTML='<main class="welcome"><h1>工作台已退出</h1><p>本机项目已保留，可以关闭此页。</p></main>'}
}
document.addEventListener('DOMContentLoaded',()=>{
 $('#dialog').addEventListener('close',()=>{
  if(pendingUpload){pendingUpload=null;api('cancel',{}).catch(()=>{})}
 })
})

setInterval(async()=>{
 if(!data?.local||pendingUpload)return
 try{
  const current=await fetch('./api/current').then(r=>r.json())
  if(current.key&&current.key!==data.local.key)activate(current.key)
 }catch{}
},2500)

let lastAlert=''
async function checkWatch(force){
 if(!data?.status?.bound)return
 const w=await api('watch'), info=$('#watchInfo'),folder=$('#watchPath')
 if(info&&folder){
  if(force||!folder.dataset.ready){folder.value=w.path;folder.dataset.ready='1'}
  info.textContent=w.error||(w.path?(w.files.length?'有新记录，去预览 · '+w.files.join('、'):'正在检测指定目录，仅比较文件名、大小与修改时间。'):'已关闭检测。手动选择文件可补充本机记录。')
 }
 const note=w.error||(w.files.length?'有新记录，去预览 · '+w.files[0]:'')
 if(note&&note!==lastAlert)toast(note+'。点项目名进入本机与设置')
 lastAlert=note
}
setInterval(()=>{if(!document.hidden)checkWatch(false).catch(()=>{})},8000)
