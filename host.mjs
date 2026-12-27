import { spawn } from 'node:child_process'
import { createServer, request } from 'node:http'
import { createHash, randomBytes } from 'node:crypto'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

// Only the local service child can call this bridge. It never receives host credentials.
function bridge(ctx, secret) {
  return createServer(async (req, res) => {
    if (req.method!=='POST' || req.headers.authorization !== secret) return res.writeHead(403).end()
    try {
      let raw=''
      req.setEncoding('utf8')
      for await (const part of req) {
        raw+=part
        if(raw.length>2000000) throw Error()
      }
      const llm=ctx.get('llm')
      const {provider,model,text}=JSON.parse(raw)
      if (req.url==='/models') {
        const choices=[]
        for (const p of llm.listProviders()) {
          try {
            for(const m of await llm.listModels(p.id)) choices.push({provider:p.id,model:m.id})
          } catch { /* unavailable provider */ }
        }
        return res.end(JSON.stringify(choices))
      }
      if(req.url!=='/generate' || !provider || !model || !text) throw Error()
      const guard=new AbortController()
      res.on('close',()=>guard.abort())
      let output='', complete=false
      for await (const chunk of llm.stream({provider,model,tools:[],signal:guard.signal,
          messages:[{role:'user',content:[{type:'text',text}]}]})) {
        if(chunk.type==='text-delta') output+=chunk.text
        if(chunk.type==='finish') complete=chunk.reason.kind==='stop'
        if(output.length>2000000) throw Error()
      }
      if(!complete) throw Error()
      res.end(JSON.stringify({output}))
    } catch { res.writeHead(502).end() }
  })
}

export function attach(ctx,root,python) {
  const origin=new URL(ctx.webServer.getOrigin())
  if(!['127.0.0.1','localhost'].includes(origin.hostname)) return
  const port=Number(process.env.MF_WECHAT_PORT||17869)
  const base=process.env.MF_WECHAT_ROOT || join(process.env.LOCALAPPDATA,'MemFlow-WeChat')
  const instance=createHash('sha256').update(JSON.stringify([base,root])).digest('hex').slice(0,24)
  const secret=randomBytes(32).toString('hex')
  const rpc=bridge(ctx,secret)
  rpc.listen(0,'127.0.0.1')
  let child, starting
  async function live(){
    const r=await fetch('http://127.0.0.1:'+port+'/api/health',{redirect:'error',signal:AbortSignal.timeout(900)}).catch(()=>null)
    if(!r) return false
    const info=await r.json()
    if(info.instance!==instance || info.version!=='2.0.0-rc.2') throw Error('version')
    return true
  }
  async function ensure(){
    if(await live()) return
    child=spawn(python,['-B','-X','utf8','-m','relay.service'],{cwd:root,windowsHide:true,stdio:'ignore',
      env:{...process.env,MF_WECHAT_BRIDGE:String(rpc.address().port),MF_WECHAT_SECRET:secret}})
    child.on('error',()=>{})
    for(let i=0;i<80;i++){
      await delay(160)
      if(await live()) return
      if(child.exitCode!==null) break
    }
    throw Error('startup')
  }
  const dispose=ctx.webServer.register({kind:'prefix',path:'/mfwechat',auth:'required',async handler(req,res,peer){
    try {
      const u=new URL(req.url,origin)
      const h=req.headers
      if(peer?.principal?.kind!=='owner'||u.origin!==origin.origin||!u.pathname.startsWith('/mfwechat/')||
        !['GET','POST'].includes(req.method)||h['sec-fetch-site']==='cross-site'||
        (h.origin&&h.origin!==origin.origin&&h.origin!=='dsh-app://app')||
        (req.method==='POST'&&!h['x-memflow'])) return res.writeHead(403).end()
      if(!starting) starting=ensure().finally(()=>{starting=null})
      await starting
      const headers={origin:'http://127.0.0.1:'+port,'sec-fetch-site':'same-origin'}
      for(const key of ['content-type','content-length','x-project','x-memflow']) if(h[key])headers[key]=h[key]
      let body
      if(req.method==='POST'){
        const chunks=[]
        const max=u.pathname==='/mfwechat/api/preview'?161*1024*1024:65536
        let len=0
        for await(const chunk of req){
          len+=chunk.length
          if(len>max) return res.writeHead(413).end()
          chunks.push(chunk)
        }
        body=Buffer.concat(chunks)
        headers['content-length']=String(body.length)
      }
      const proxy=request({hostname:'127.0.0.1',port,method:req.method,path:u.pathname.slice(9)+u.search,headers}, reply=>{
        const out={...reply.headers}
        out['content-security-policy']=out['content-security-policy']?.replace("frame-ancestors 'none'","frame-ancestors 'self'")||"default-src 'none'"
        res.writeHead(reply.statusCode,out)
        reply.pipe(res)
      })
      proxy.on('error',()=>{if(!res.headersSent)res.writeHead(502);res.end()})
      proxy.end(body)
    } catch {
      res.writeHead(503,{'Content-Type':'text/plain; charset=utf-8'})
      res.end('接力启动失败。请检查安装目录、端口占用和 Python 版本。退出旧版后重新打开。')
    }
  }})
  ctx.effect(()=>()=>{ dispose?.();rpc.close();if(child?.exitCode===null)child.kill() },'memflow-wechat')
}
