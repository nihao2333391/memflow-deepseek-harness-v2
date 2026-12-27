'use strict'
// The reviewer's copy is a read-only fixture with a per-frame overlay for personal actions.
// No connection to the current project, no local storage and no network transport.
const localOps = Object.create(null)
window.memflowPanel = (() => {
  const source = $('#replay-data')
  function $(s) { return document.querySelector(s) }
  const sample = JSON.parse(source.textContent)
  source.remove()
  const {state, messages, reviews, materials, boards} = sample
  const guide = state.actions.find(a => a.refs.includes(15))
  const member = messages.find(m => m.id === 19).name
  const standalone = document.body.dataset.replay === 'standalone'
  const initial = new Map(state.actions.map(a => [a.id, a.bucket]))
  const surface = standalone ? (innerWidth < 600 ? 'thread' : 'main') :
    (new URLSearchParams(location.search).get('surface') === 'thread' ? 'thread' : 'main')
  let launch
  const ready = new Promise(resolve => { launch = resolve })
  const targets = [15, 19, 10]
  const reasons = [
    '队友提出了建议。小禾还没答应，需要亲自核对。',
    '小禾明确说「我负责」，还提到了正在推进的事。',
    '小禾已经交付。接下来要等同伴核对使用授权。'
  ]
  function step(n) {
    document.body.dataset.phase = n
    const selected = targets.map(i => messages.find(m => m.id === i))
    const show = m => `<div class="rp-speech">
      <span class="rp-face ${m.name === member ? 'rp-mine' : ''}">${esc(m.name.slice(-1))}</span>
      <div><div class="rp-byline"><b>${esc(m.name)}${m.name === member ? '（我）' : ''}</b><small>${esc(fmt(m.time))} · #${m.id}</small></div>
      <p>${esc(m.body)}</p></div></div>`
    function explain(m, k) {
      const a = state.actions.find(a => a.refs.includes(m.id))
      return `<article class="rp-event"><div>${tag(buckets[a.bucket], ['warn','info','good'][k])}<small>消息 #${m.id}　→　任务 #${a.task}</small></div>
        <h3>${esc(a.task_title)}</h3><p>${reasons[k]}</p>${btn('rpSource','查看依据',m.id)}</article>`
    }
    $('#main').innerHTML = `<div class="rp-entry">
       <div class="rp-stages">${['读群聊','看判断','核对待办'].map((t,i) => `<span class="${i+1===n?'rp-now':''}"><i>${i+1}</i>${t}</span>`).join('')}</div>
       <div class="rp-columns">
         <div class="rp-story">
           <p class="rp-label">AI校园黑客松　/　虚构示例回放</p>
           <h1>${n === 1 ? '群里提到了我，<br>这件事就算我接了？' : '三条消息，<br>三种不同的下一步'}</h1>
           <p class="rp-desc">${n === 1 ? '你是参赛队员小禾。队友刚提了一项分工，你也有工作在推进，还有一项刚交付。看看接力怎样从群聊里分清这三件事。' :
             '提到你时先请你判断，明确承接才进入执行。核对后，只有你自己的待办会变化，团队记录保持原样。'}</p>
           <div class="rp-cta">${btn(n===1?'rpNext':'rpOpen', n===1?'第一批 · 查看事件判断':'第二批 · 打开任务书和待办',0,'primary')}${n===2 ? btn('rpBack','回看群聊') : ''}</div>
           <p class="rp-note">本次使用预置示例，无需登录。模型与 MemoraX 均停用。操作只保留在当前页面。</p>
         </div>
         <div class="rp-evidence">
          <div class="rp-heading"><b>${n===1?'群聊节选':'事件与任务书'}</b><span>${n===1?'共 32 条 · 选看 3 条':'14 项任务 · 7 项个人行动'}</span></div>
          ${n===1 ? selected.map(show).join('') + btn('rpAll', '查看全部虚构消息', 0, 'rp-bottom') : selected.map(explain).join('')}
         </div>
       </div>
     </div>`
    $('#main').scrollTop = 0
  }
  function start() {
    document.body.dataset.entrypoint = surface
    $('.project').textContent = 'AI校园黑客松 · 虚构示例'
    $('.project').title = '查看演示说明'
    const end = document.createElement('button')
    end.className = 'rp-end outline'
    end.dataset.act = 'rpRestart'
    end.textContent = '重新演示'
    $('header').append(end)
    if (standalone) {
      const download = document.createElement('a')
      download.className = 'rp-download'
      download.href = 'https://github.com/nihao2333391/memflow-deepseek-harness-v2/releases/tag/v2.0.0-rc.2'
      download.target = '_blank'
      download.rel = 'noopener noreferrer'
      download.innerHTML = '<span>下载</span><span> DSH </span><span>插件</span> ↗'
      download.title = '下载 DeepSeek Harness Windows 插件 v2.0.0-rc.2'
      $('header').append(download)
    } else {
      const exit = end.cloneNode()
      exit.dataset.act = 'rpExit'
      exit.textContent = '退出回放'
      $('header').append(exit)
    }
    step(1)
  }
  function intro() {
    const reviewed = guide.bucket !== 'decide'
    return `<div class="rp-tip">
     <div><b>${reviewed ? (guide.bucket==='do' ? '已由你跟进' : guide.bucket==='removed' ? '已移出个人清单' : '个人状态已更新') : '第 3 步 · 这项分工由你跟进吗？'}</b>
     <p>${reviewed ? '团队分工保持原样。打开项目全景，可以按工作线追溯变化。' : '先看「细化产品服务与工作流程」的任务书，再根据消息 #15 核对归属。'}</p></div>
     <div>${btn('inspect','查看任务书',guide.task,'outline')}${reviewed ? btn('detail','项目全景',0,'primary') : btn('personal','核对归属',guide.id,'primary')}</div>
    </div>`
  }
  function apply(p) {
    const a = state.actions.find(x => x.id === p.action_id)
    if (!a || a.task !== p.task || a.task_ver !== p.ver || a.ver !== p.action_ver) throw Error('该项已更新，请重新打开')
    if (p.op === 'review_personal' && a.bucket === 'decide' && ['follow','unrelated'].includes(p.decision)) {
      a.bucket = p.decision === 'follow' ? 'do' : 'removed'
    } else if (p.op === 'edit_personal' && ['do','wait','later'].includes(p.status) && p.text.trim()) {
      a.title = p.text.trim().slice(0,200)
      a.bucket = p.status
      a.due = p.due.trim().slice(0,80)
    } else if (p.op === 'restore_personal') {
      a.bucket = initial.get(a.id)
    } else if (p.op === 'finish_personal' || p.op === 'remove_personal') {
      a.bucket = p.op === 'finish_personal' ? 'done' : 'removed'
    } else {
      throw Error('请核对待办内容。本次演示只修改个人清单。')
    }
    a.ver++
    state.status.personal_revision++
    return {ok:true}
  }
  function api(path, payload) {
    const [name, fields] = path.split('?')
    const q = new URLSearchParams(fields)
    if (name === 'state') return structuredClone(state)
    if (name === 'materials') return materials
    if (name === 'evidence') {
      const ids = q.get('ids').split(',').map(Number)
      return messages.filter(m => ids.includes(m.id))
    }
    if (name === 'review') {
      const a = state.actions.find(x => x.id === Number(q.get('ids')) && x.bucket === 'decide')
      if (a && reviews[a.id]) return {...reviews[a.id],action_ver:a.ver}
    }
    if (name === 'action') return apply(payload)
    if (name === 'overview') {
      const b = boards[surface === 'thread' ? 4 : 7]
      const id = q.get('node')
      if (id && Object.hasOwn(b.nodes, id)) return {detail:b.nodes[id]}
      if (!id && !q.has('as_of')) return q.get('revision') === b.revision ? {unchanged:true} : b
    }
    throw Error('回放仅提供当前示例的本地记录')
  }
  Object.assign(localOps, {
    projects() {
      modal('AI校园黑客松 · 虚构示例回放', `<p>这是接力在 DeepSeek Harness 中的工作台界面。32 条模拟消息对应 14 项任务、7 项个人行动和 8 条工作线。两批判断来自预置示例。</p>
      <p>所有操作仅保留在当前页面。不会连接个人项目、模型或 MemoraX。</p>
      <div class="actions">${btn('rpRestart','重新演示',0,'primary')}${btn('rpAll','查看群聊')}${standalone?'':btn('rpExit','退出回放')}</div>`)
    },
    rpNext() { step(2) },
    rpBack() { step(1) },
    rpOpen() {
      document.body.dataset.phase = '3'
      delete document.body.dataset.intro
      launch('')
    },
    rpRestart() { location.reload() },
    rpExit() { if (!standalone) location.replace('./?surface='+surface) },
    rpSource(id) {
      const m = messages.find(x => x.id === id)
      modal('消息依据 · #'+id, `<small>${esc(m.name)} · ${esc(m.time)}</small><p>${esc(m.body)}</p>`)
    },
    rpAll() {
      modal('AI校园黑客松 · 32 条虚构消息', messages.map(m =>
        `<article class="item"><small>#${m.id}　${esc(m.name)} · ${esc(fmt(m.time))}</small><p>${esc(m.body)}</p></article>`).join(''))
    }
  })
  document.body.dataset.intro = 'true'
  document.addEventListener('DOMContentLoaded',start,{once:true})
  return {ready,api,intro}
})()
