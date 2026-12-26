'use strict'
const overviewPane=(()=>{
  const span=()=>document.body.dataset.entrypoint==='thread'?4:7
  let date='',order='business',model=null,selectedLine=null,node='',info=null,book=null
  let showCalendar=false,showReasons=false,top=0,left=0,focus='',request=0
  const control=(op,text,value='',css='',attrs='')=>
    `<button data-act="overview" data-overview="${op}" data-value="${esc(value)}" class="${css}" ${attrs}>${text}</button>`
  const period=day=>day.slice(5).replace('-','/')
  function remember(){
    const grid=$('.ov-grid')
    if(!grid)return
    top=grid.scrollTop; left=grid.scrollLeft
    const el=document.activeElement
    if(el?.dataset.overview)focus=[el.dataset.overview,el.dataset.value].join(':')
  }
  function clearDetail(){
    selectedLine=null;node='';info=null;book=null;request++
  }
  function query(extra={}){
    const params=new URLSearchParams({days:String(span()),...extra})
    if(date)params.set('as_of',date)
    return api('overview?'+params)
  }
  async function reload(seq,force){
    const main=$('#main')
    const changed=!model||model.historical!==Boolean(date)||date&&model.as_of!==date
    if(changed||!$('.ov-grid')){
      sidebar()
      main.innerHTML=empty('正在读取项目全景…')
    }
    try{
      const result=await query(!force&&!changed?{revision:model.revision}:{})
      if(seq!==serial||view!=='overview')return false
      if(result.unchanged)return true
      if(!changed)remember()
      if(model&&model.revision!==result.revision){
        const wasOpen=info||book
        clearDetail()
        if(wasOpen&&!changed)toast('资料已更新，请重新展开核对')
      }
      data.token=result.token||data.token
      model=result
      lastKey='overview:'+result.revision
      sidebar()
      paint()
      return true
    }catch(error){
      if(seq!==serial||view!=='overview')return false
      // Never expose another day's values as an offline fallback.
      const restricted=/权限|绑定|受限|授权/.test(error.message)
      if(restricted||changed||!model){
        clearDetail();model=null
        main.innerHTML=empty(esc(error.message))+btn('refresh','重新连接',0,'outline')+nav('project','查看任务树')
      }else{
        paint()
        $('.ov-banner').textContent='读取失败，保留截至 '+model.as_of+' 的上次结果'
      }
      return false
    }
  }
  function lineDetail(row){
    const links=row.tasks.map(t=>control('task',esc(t.title)+icon('chevron'),t.id,'ov-task')).join('')
    return `<div class="ov-detail"><b>${esc(row.name)} · ${esc(row.status)}</b>${links||empty('关联任务待核对')}</div>`
  }
  function source(e){
    return `<details><summary>${esc(e.text)} <small>${esc(e.decision)}</small></summary>`+
      (e.correction?`<p>原判断（已更正）　${esc(e.correction.previous)}</p><small>更正于 ${esc(e.correction.at)}</small>`:'')+
      e.sources.map(m=>`<blockquote><small>${esc(m.time.replace('T',' '))} · 消息 #${m.id}</small><p>${esc(m.text)}</p>${m.material?`<p>${esc(m.material)}</p>`:''}</blockquote>`).join('')+'</details>'
  }
  function nodeDetail(){
    if(!info)return ''
    return `<div class="ov-detail"><div class="ov-flex"><strong>${esc(info.date)} · 变化依据</strong>${control('close','收起')}</div>`+
      info.changes.map(c=>`<div class="ov-change"><p>${esc(c.text)} ${esc(c.version)}</p>
        <small>${c.happened?'发生于 '+esc(c.happened)+' · ':''}团队得知 ${esc(c.known.slice(0,10))}
        ${c.parsed?' · 接力记录 '+esc(c.parsed.slice(0,10)):''}${c.effective?' · 生效 '+esc(c.effective):''}</small>
        ${c.events.map(source).join('')}
        ${c.condition?`<p class="ov-relation">影响依据 · ${esc(c.condition)}</p>`:''}
        ${c.proof.map(source).join('')}
        ${control('task',esc(c.title)+icon('chevron'),c.task,'ov-task')}</div>`).join('')+
        (info.date!==model.as_of?control('date','回看当天的项目全景',info.date,'link'):'')+'</div>'
  }
  function rowHtml(line){
    const opened=selectedLine===line.id
    const cells=model.dates.map(d=>{
      const nodes=line.nodes.filter(n=>n.date===d)
      return '<div class="ov-cell">'+nodes.map(n=>{
        const text=span()===4?n.short:n.phrase
        return control('node',`<i aria-hidden="true"></i><span>${esc(text)}</span>`,n.id,
          'ov-mark'+(n.risk?' ov-risk':'')+(node===n.id?' ov-current':''),
          `title="${esc(d+' · '+n.phrase)}" aria-label="${esc(line.name+'，'+d+'，'+n.phrase+(n.risk?'，影响交付':''))}" aria-expanded="${node===n.id}"`)
      }).join('')+'</div>'
    }).join('')
    const name=control('line',`<strong>${esc(line.name)}</strong><span>${esc(line.status)}</span>`,line.id,
                      'ov-name',`aria-expanded="${opened}"`)
    return `<div class="ov-row${line.nodes.length?'':' ov-quiet'}">${name}${cells}</div>`+(opened?lineDetail(line):
      (line.nodes.some(n=>n.id===node)?nodeDetail():''))
  }
  function proposal(p){
    const show=o=>Object.entries(o).map(([n,ids])=>`${esc(n)}（${ids.map(i=>'#'+i).join('、')}）`).join('、')
    return `<details class="ov-proposal"><summary>${esc({merge:'合并',split:'拆分',retire:'撤下'}[p.kind])} · ${esc(Object.keys(p.before).join('、'))}</summary>
      <p>原工作线　${show(p.before)}</p><p>调整后　${show(p.after)||'从当前列表撤下，任务和责任保留'}</p>
      <p>${esc(p.reason)}</p>${p.evidence.map(e=>`<p>依据　${esc(e)}</p>`).join('')}
      ${(p.open||[]).map(t=>`<p>未结事项　${esc(t)}</p>`).join('')}
      ${model.can_manage?control('approve','确认调整',p.id,'primary')+control('reject','驳回',p.id,'outline'):'<small>待项目负责人确认</small>'}</details>`
  }
  function paint(){
    const main=$('#main')
    if(book){
      const names={goal:'目标',result:'成果',roles:'分工',progress:'进展',next:'下一步',deadline:'期限',acceptance:'验收',requirements:'要求',priority:'顺序',blocked:'等待',decision:'需决定'}
      main.innerHTML=`<article class="content ov-book">${control('back','‹ 返回项目全景','','link')}<small>截至 ${esc(date)} · 只读</small>
        <h1>${esc(book.title)}</h1><p>${esc(book.gap)}</p>`+
        Object.entries(book.fields).map(([k,v])=>`<p><b>${esc(names[k]||k)}</b>　${esc(v)}</p>`).join('')+
        book.facts.concat(book.relations).map(f=>`<p>${esc(f)}</p>`).join('')+'</article>'
      main.scrollTop=0
      return
    }
    const m=model
    const rows=m.lines.slice()
    if(order==='status')rows.sort((a,b)=>a.status.localeCompare(b.status,'zh'))
    const calendar=showCalendar?`<div class="ov-calendar"><label>回看至 <input type="date" id="ov-date" value="${m.as_of}"></label>${control('pick','查看','','primary')}</div>`:''
    const periodText=date?'截至 '+period(date):span()===4?'最近四天':'最近七天'
    const reasons=showReasons?'<div class="ov-reasons">'+m.summary.reasons.map(r=>
      control('reason',esc(period(r.date)+'　'+r.text)+icon('chevron'),r.node,'ov-task')).join('')+'</div>':''
    const status=order==='status'
    main.innerHTML=`<div class="content ov-view ov-days-${span()}${top>0?' ov-scrolled':''}">
      <div class="ov-top">
        <div class="ov-flex"><h1>项目全景</h1><div class="ov-controls">
        ${date?control('latest','回到最新','','link'):''}
        ${control('calendar',icon('clock')+esc(periodText),'','outline',`aria-expanded="${showCalendar}"`)}
        </div></div>${calendar}
        <div class="ov-summary"><p class="ov-full">${esc(m.summary.full)}</p><p class="ov-brief">${esc(m.summary.brief)}</p></div>
        <div class="ov-flex ov-tools"><div class="ov-switch">
        ${control('order','业务','business','',`aria-pressed="${!status}"`)}
        ${control('order','状态','status','',`aria-pressed="${status}"`)}</div>
        <div class="ov-legend"><i></i>工作变化<i class="ov-diamond"></i>影响交付</div>
        ${m.summary.reasons.length?control('why',showReasons?'收起依据':'判断依据','','link'):''}</div>
        ${reasons}<div class="ov-banner" role="status">${esc(m.gaps.join(' · '))}</div>
      </div>
      <div class="ov-grid" aria-label="工作线列表" tabindex="0">
        ${rows.map(rowHtml).join('')||empty('这段时间暂无可查看的工作变化。')}
        ${m.proposals.map(proposal).join('')}
      </div><div class="ov-bottom"><span>${rows.length} 条工作线${date?' · 历史只读':''}</span>
      ${control('top','回到顶部','','link')}</div>
    </div>`
    const grid=$('.ov-grid')
    const box=$('.ov-view')
    const scrolled=()=>box.classList.toggle('ov-scrolled',grid.scrollTop>0)
    grid.addEventListener('scroll',scrolled,{passive:true})
    grid.scrollTop=top;grid.scrollLeft=left;scrolled()
    if(focus)Array.from(main.querySelectorAll('[data-overview]')).find(
      b=>b.dataset.overview+':'+b.dataset.value===focus)?.focus({preventScroll:true})
  }
  async function show(day){
    clearDetail()
    date=day;showCalendar=false;showReasons=false;top=0;left=0;focus=''
    return load(true)
  }
  async function click(b,retry=true){
    const op=b.dataset.overview,v=b.dataset.value
    remember()
    if($('#dialog').open)$('#dialog').close()
    if(op==='calendar')showCalendar=!showCalendar
    if(op==='why')showReasons=!showReasons
    if(op==='order')order=v
    if(op==='top'){top=0;left=0}
    if(op==='close')clearDetail()
    if(op==='back')book=null
    if(op==='latest')return show('')
    if(op==='date')return show(v)
    if(op==='pick'){
      const day=$('#ov-date').value
      if(!day||day>new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10)){
        toast('请选择有效的回看日期');return
      }
      return show(day)
    }
    if(op==='line'){
      const open=selectedLine===Number(v)
      clearDetail();selectedLine=open?null:Number(v)
    }
    if(op==='approve'||op==='reject'){
      const p=model.proposals.find(x=>x.id===Number(v))
      if(!p||!model.can_manage||date)return
      const action={op:'review_line',proposal_id:p.id,decision:op,base_revision:p.base_revision,
        operation_id:Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')}
      await api('action',action)
      return load(true)
    }
    if(op==='node'||op==='task'||op==='reason'){
      if(op==='task'&&!date){
        rememberList();go('task/'+Number(v));return
      }
      if(op==='node'&&node===v){clearDetail();paint();return}
      const ticket=++request,rev=model.revision
      try{
        const next=await query({revision:rev,...(op==='task'?{task:v}:{node:v})})
        if(ticket!==request||view!=='overview'||model.revision!==rev)return
        if(op==='task')book=next.detail
        else{
          selectedLine=null;info=next.detail;node=v
          showReasons=false
          if(op==='reason'&&!model.lines.some(l=>l.nodes.some(n=>n.id===v))){
            modal('判断依据',nodeDetail());info=null;node='';return
          }
        }
      }catch(e){
        if(ticket!==request||view!=='overview')return
        const previous=date
        clearDetail()
        const next=request
        const ok=await load(true)
        if(ok&&retry&&op!=='task'&&view==='overview'&&date===previous&&request<=next+1&&
           model.revision!==rev&&model.lines.some(l=>l.nodes.some(n=>n.id===v))){
          return click(b,false)
        }
        throw e
      }
    }
    paint()
    if(['node','line','reason'].includes(op)){
      const detail=$('.ov-detail'),grid=$('.ov-grid')
      if(detail&&grid){
        const y=detail.getBoundingClientRect().top-grid.getBoundingClientRect().top
        if(y>grid.clientHeight-95||y<0)grid.scrollTop+=y-66
      }
    }
  }
  return {load:reload,remember,click}
})()
