"""管理当前用户的稳定安装目录、桌面插件链接和本机工作台。"""
import argparse
import shutil
import tempfile
import uuid
import sqlite3
import re
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import http.client
import webbrowser
from relay import ROOT
from relay.runner import cli,FLAGS,status
from relay.store import URL,BASE,digest,atomic

NAME='memflow-wechat'
PROGRAM=BASE/'program'
VERSION='2.0.0-rc.2'
DSH=Path(os.getenv('DSH_HOME') or Path.home()/'.dsh')
PROFILE=DSH/'profiles'/'desktop'/'package.json'
HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPHandler())


def request(route,token=None):
    req=urllib.request.Request(URL+'/api/'+route,headers={'Origin':URL})
    if token:
        req.add_header('X-Memflow',token)
        req.data=b'{}'
    with HTTP.open(req,timeout=4) as result:
        return json.load(result)


def running():
    try:
        info=request('health')
    except urllib.error.HTTPError as exc:
        raise ValueError('工作台端口已被其他服务使用，请关闭占用端口的程序') from exc
    except urllib.error.URLError:
        return False
    if info.get('app')!=NAME or info.get('instance')!=digest(str(BASE),str(ROOT)):
        raise ValueError('此端口已有另一个服务或另一份接力。请从原目录退出工作台再操作')
    return True


def stop():
    if running():
        try:
            request('stop',request('state')['token'])
        except urllib.error.HTTPError as exc:
            raise ValueError('工作台有任务正在执行，请稍后退出') from exc
        for _ in range(40):
            time.sleep(.15)
            try:
                if not running():
                    return
            except (ConnectionResetError,http.client.RemoteDisconnected):
                # Windows may reset the last health probe while closing its listener.
                continue
        raise ValueError('工作台正在退出，请稍后重试')


def open_app():
    if not running():
        p=subprocess.Popen([sys.executable,'-B','-X','utf8','-m','relay.service'],cwd=ROOT,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           creationflags=FLAGS)
        for _ in range(70):
            time.sleep(.16)
            if running():
                break
            if p.poll() is not None:
                raise ValueError('工作台启动失败。请检查端口、本机项目目录权限和可用空间')
        else:
            raise ValueError('启动较慢，请稍后再打开')
    print('本机工作台',URL)
    webbrowser.open(URL)


def installed():
    if not PROFILE.exists():
        raise ValueError('请先启动一次 DeepSeek Harness 桌面版，完全退出后再安装')
    config=json.loads(PROFILE.read_text(encoding='utf-8-sig'))
    dep=config.get('dependencies',{}).get(NAME)
    if dep:
        path=(PROFILE.parent/dep.removeprefix('link:')).resolve()
        if not dep.startswith('link:') or not known(path):
            raise ValueError('桌面版已有未知同名插件。请在插件管理中核对安装来源')
        return path
    elif NAME in config.get('dsh',{}).get('profile',{}).get('bundles',[]):
        raise ValueError('请先在 DSH 插件管理中核对已有的同名注册')
    return bool(dep)


def preserve_registrations(before):
    # DSH 管理器会重新发现包。即使某个旧包暂时无法发现，保留用户原有的注册顺序。
    after=json.loads(PROFILE.read_text(encoding='utf-8-sig'))
    prior=before.get('dsh',{}).get('profile',{}).get('bundles',[])
    current=after.get('dsh',{}).get('profile',{}).get('bundles',[])
    if not isinstance(prior,list) or not isinstance(current,list):
        raise ValueError('桌面配置结构已变化，请按 DSH 版本核对插件管理')
    keep=[k for k in prior if k!=NAME or k in current]
    merged=keep+[k for k in current if k not in keep]
    if merged!=current:
        after.setdefault('dsh',{}).setdefault('profile',{})['bundles']=merged
        atomic(PROFILE,json.dumps(after,indent=2,ensure_ascii=False)+'\n')
    return NAME in merged


def known(directory):
    try:
        cfg=json.loads((directory/'package.json').read_bytes())
        return (cfg.get('name')==NAME and cfg.get('main')=='./index.mjs'
                and cfg.get('version') in ('1.0.0','2.0.0','2.0.0-rc.1',VERSION) and (directory/'relay/sources/importer.py').is_file()
                and (directory/'skills/wechat-export-guide/SKILL.md').is_file())
    except (ValueError,OSError):
        return False


def dependencies():
    import importlib.util
    for module in ('pypdf','docx','PIL','faster_whisper'):
        print(module,'可用' if importlib.util.find_spec(module) else '可选，详见《先读我》')


def copy_program(target):
    files=json.loads((ROOT/'package.json').read_bytes())['files']
    for pattern in [*files,'package.json']:
        for entry in ROOT.glob(pattern):
            for src in entry.rglob('*') if entry.is_dir() else [entry]:
                if not src.is_file() or '__pycache__' in src.parts or src.suffix.lower() not in {
                        '.py','.ps1','.js','.mjs','.cmd','.yml','.css','.html','.md','.txt','.json','.svg','.zip'}:
                    continue
                if not src.resolve().is_relative_to(ROOT) or src.is_symlink():
                    raise ValueError('请使用完整原始解压包')
                dest=target/src.relative_to(ROOT)
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(src,dest)
    if not known(target) or any(not (target/f).is_file() for f in ('host.mjs','client.js','index.mjs','web/index.html',
            'web/replay.html','web/replay.css','web/replay.js','examples/示例群聊.zip')):
        raise ValueError('程序缺少文件，请重新解压')
    subprocess.run([sys.executable,'-B','-X','utf8','-c',
                    'import relay.service.__main__, relay.materials, relay.sources.watch'],
                   check=True,cwd=target,creationflags=FLAGS,timeout=25)


def install(remove=False):
    exe=cli()
    if not exe or os.name!='nt':
        raise ValueError('请先安装 Windows 版 DeepSeek Harness')
    if any(ch in str(PROGRAM)+exe for ch in '&|<>^%!'):
        raise ValueError('请核对本机用户目录和 DSH 路径中的特殊字符')
    active_apps=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
        "Get-Process -Name 'DeepSeek Harness' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -ExpandProperty Id"],
        capture_output=True,creationflags=FLAGS,timeout=15)
    if active_apps.stdout.strip():
        raise ValueError('请保存工作，完全退出 DeepSeek Harness 和托盘图标，再双击安装或卸载')
    version=subprocess.run([exe,'--version'],capture_output=True,creationflags=FLAGS,timeout=25)
    value=version.stdout.decode('utf8','replace').strip()
    if version.returncode or not value:
        raise ValueError('请检查 DSH 安装和版本')
    print('DSH',value,'。本包验证版本为 0.3.0-rc.5')
    old=installed()
    stub=PROGRAM.is_dir() and all(p.name=='卸载插件.cmd' for p in PROGRAM.iterdir())
    if PROGRAM.exists() and (PROGRAM.resolve()!=PROGRAM or not (stub or known(PROGRAM))):
        raise ValueError('程序目录来自未知安装，请核对后重试')
    if remove and not old and (stub or not PROGRAM.exists()):
        print('已卸载，本机项目保留')
        return
    BASE.mkdir(parents=True,exist_ok=True)
    databases=[p for p in BASE.glob('*/relay.sqlite3') if re.fullmatch(r'start|demo2?|[a-f0-9]{24}',p.parent.name)]
    if shutil.disk_usage(BASE).free<sum(p.stat().st_size for p in databases)+32*1024**2:
        raise ValueError('空间不足，请为程序和原项目备份留出空间')
    if old:
        subprocess.run([sys.executable,'-B','-X','utf8',str(old/'launcher.py'),'stop'],
                       check=True,timeout=35,cwd=old,creationflags=FLAGS)
    before=json.loads(PROFILE.read_text(encoding='utf-8-sig'))
    backup=BASE/'backups'/uuid.uuid4().hex
    backup.mkdir(parents=True)
    config_files=[PROFILE,PROFILE.with_name('cordis.patch.yml'),PROFILE.with_name('cordis.yml'),BASE/'python-path.txt']
    for f in config_files:
        if f.is_file():
            shutil.copy2(f,backup/f.name)
    if old and not remove:
        for p in databases:
            with sqlite3.connect(p) as source,sqlite3.connect(backup/(p.parent.name+'.sqlite3')) as dest:
                source.backup(dest)
            source.close()
            dest.close()
    print('本次备份',backup)
    def register(args):
        command=[exe,'plugin','--profile','desktop',*args]
        result=subprocess.run(command,creationflags=FLAGS,capture_output=True,timeout=120,cwd=BASE)
        if result.returncode:
            raise ValueError('DSH 插件操作失败，请核对桌面版本和网络后重试')
    swapped=False
    try:
        if not remove:
            stage=BASE/('install-'+uuid.uuid4().hex)
            stage.mkdir()
            copy_program(stage)
            if old and old!=PROGRAM:
                register(['remove',NAME])
            if PROGRAM.exists():
                PROGRAM.rename(backup/'program')
            stage.rename(PROGRAM)
            swapped=True
            register(['add','link:'+PROGRAM.as_posix()])
            atomic(BASE/'python-path.txt',sys.executable)
        elif old:
            register(['remove',NAME])
        if preserve_registrations(before)==remove or installed()!=(False if remove else PROGRAM):
            raise ValueError('桌面插件注册校验失败')
        if remove:
            for p in databases:
                with sqlite3.connect(p) as conn:
                    conn.execute("delete from settings where k='watch'")
                conn.close()
            if PROGRAM.exists():
                # Windows holds both the active command file and its current directory open.
                retired=backup/'removed'
                retired.mkdir()
                for entry in list(PROGRAM.iterdir()):
                    if entry.name!='卸载插件.cmd':
                        entry.rename(retired/entry.name)
            (BASE/'python-path.txt').unlink(missing_ok=True)
            print('已卸载。个人项目、归档及恢复副本保留')
        else:
            dependencies()
            print('安装完成。请启动 DSH，点左侧「接力 MemFlow」。解压目录现在可以移走。')
            print('安装与维护目录',PROGRAM)
    except Exception:
        if (backup/'removed').is_dir():
            for saved in (backup/'removed').iterdir():
                saved.rename(PROGRAM/saved.name)
        if swapped and PROGRAM.exists():
            PROGRAM.rename(backup/'failed')
        if (backup/'program').exists():
            (backup/'program').rename(PROGRAM)
        for f in config_files:
            if (backup/f.name).is_file():
                shutil.copy2(backup/f.name,f)
            else:
                f.unlink(missing_ok=True)
        if old:
            try:
                register(['add','link:'+old.as_posix()])
            except Exception:
                print('请使用备份修复注册',backup)
            shutil.copy2(backup/PROFILE.name,PROFILE)
        raise


def components():
    print('可选下载来自 PyPI 与 Hugging Face。文档约 30 MB，语音组件和 medium 模型约 2 GB。仅在本机处理。')
    choice=input('输入 1 安装文档组件，输入 2 安装文档和语音，直接回车退出  ').strip()
    if choice not in ('1','2'):
        return
    args=['pypdf>=5','python-docx>=1.1','pillow>=11']
    if choice=='2':
        args+=['imageio-ffmpeg','faster-whisper>=1.1']
    subprocess.run([sys.executable,'-m','pip','install','--upgrade','--target',str(BASE/'components'),*args],check=True)
    if choice=='2':
        sys.path.insert(0,str(BASE/'components'))
        from faster_whisper.utils import download_model
        download_model('medium')
    print('组件就绪，请完全退出并重启 DSH。')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['install','open','stop','uninstall','check','components'])
    action=parser.parse_args().action
    if sys.version_info<(3,11):
        raise ValueError('请安装 Python 3.11 或更高版本，或使用 DSH 内置 Python')
    print('接力 · 微信项目',VERSION,'  |   Python',sys.version.split()[0])
    print('本机数据目录',BASE)
    print('模型分析', '已检测到配置' if status()['ready'] else '可稍后按《先读我》配置。当前可离线导入和查看示例')
    if action=='install':
        install()
    if action=='uninstall':
        install(True)
    if action=='components':
        components()
    if action=='open':
        if ROOT!=PROGRAM and known(PROGRAM):
            subprocess.run([sys.executable,'-B','-X','utf8',str(PROGRAM/'launcher.py'),'open'],check=True)
        else:
            open_app()
    if action=='stop':
        stop()
        print('工作台已退出，本机项目保留。')
    if action=='check':
        print('桌面版注册',bool(installed()))
        print('工作台运行',running())


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        print('操作未完成。',exc)
        print('安装来源 https://github.com/deepseek-ai/deepseek-harness')
        print('请参阅解压目录下的《先读我》和 docs 下的《常见问题》。')
        sys.exit(1)
