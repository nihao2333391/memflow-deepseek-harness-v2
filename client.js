window.__ModuleLoader__.load({
  id: 'memflow-wechat',
  factory(require) {
    const {createElement: h} = require('react')
    const id = 'memflow-wechat'
    const label = () => '接力待办'
    function Icon({size = 18}) {
      return h('img', {width:size, height:size, alt:'', src:'/mfwechat/mark.svg'})
    }
    function frame(surface) {
      return h('iframe', {src:'/mfwechat/?surface='+surface, title:surface==='thread'?label():'接力 MemFlow',
        style:{display:'block', width:'100%', height:'100%', flex:'1 1 auto', minHeight:0, minWidth:0,
          colorScheme:'light', border:0, background:'white'}})
    }
    return {
      inject:['slots','locale'],
      apply(ctx) {
        ctx.slots.inject('main', () => ctx.slots.register({name:'main',key:id}, () => frame('main')))
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name:'sidebar.panellist', id, order:28, label:()=>'接力 MemFlow'
        },Icon))
        ctx.inject(['sidebarRight','sidebarRightTabs'], c => {
          c.effect(() => c.sidebarRightTabs.register({id,kind:id,priority:'builtin',title:label}),id)
          for(const [suffix,render] of [['',()=>frame('thread')],['.title',()=>h('span',null,label())]]){
            const name='sidebar.right.pane.tab'+suffix
            c.slots.inject(name, () => c.slots.register({name,key:id},render))
          }
          const name='conversation.session.header.utilities'
          c.slots.inject(name, () => c.slots.register({name,id,order:-5,
            inject:()=>({open:()=>c.sidebarRight.openTab(id)})},
            ({open})=>h('button',{type:'button',onClick:open,title:label(),'aria-label':label(),
              style:{cursor:'pointer',display:'inline-flex',alignItems:'center',gap:5,whiteSpace:'nowrap',
                padding:'3px 7px',border:0,background:'transparent',color:'inherit',fontSize:13}},h(Icon),label())))
        })
      }
    }
  }
})
