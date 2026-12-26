import { attach } from './host.mjs'
import { readFileSync, existsSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'memflow-wechat'
export const inject = ['skills', 'mcpManager']
const root = dirname(fileURLToPath(import.meta.url))

export function apply(ctx) {
  for (const skill of ['memflow-wechat', 'wechat-export-guide']) {
    const dir = join(root, 'skills', skill)
    const body = readFileSync(join(dir, 'SKILL.md'), 'utf8').replace(/\r\n/g, '\n')
    const [, header, content] = body.split(/^---\s*$/m)
    const description = /^description: (.+)$/m.exec(header)[1]
    ctx.skills.register({ name: skill, source:'runtime', description, content: content.trim(),
      resourceBase: { kind: 'directory', path: dir } })
  }
  const saved = join(process.env.MF_WECHAT_ROOT || join(process.env.LOCALAPPDATA || '', 'MemFlow-WeChat'), 'python-path.txt')
  const python = [
    process.env.MF_WECHAT_PYTHON,
    existsSync(saved) ? readFileSync(saved,'utf8').trim() : '',
    join(dirname(process.execPath), 'resources/runtime/primary-runtime/dependencies/python/python.exe'),
    join(process.env.LOCALAPPDATA || '', 'Programs/DeepSeek Harness/resources/runtime/primary-runtime/dependencies/python/python.exe')
  ].find(p => p && existsSync(p)) || 'python.exe'
  ctx.inject(['webServer'], web => attach(web, root, python))
  ctx.mcpManager.register('mfwechat', {
    transport: 'stdio', toolLoading:'eager', command: python,
    args: ['-B','-X','utf8',join(root,'plugin','server.py')], cwd: root,
    env: process.env.MF_WECHAT_ROOT ? { MF_WECHAT_ROOT: process.env.MF_WECHAT_ROOT } : {}
  })
}
