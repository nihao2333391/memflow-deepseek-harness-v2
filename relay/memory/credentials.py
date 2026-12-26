"""只管理本组件自己保存的项目令牌。Windows 当前用户的数据保护 API。"""
import ctypes
from ctypes import wintypes as wt
import os
from relay.store import home,atomic

def path(): return home()/'project-key.dpapi'


class Blob(ctypes.Structure):
    _fields_=[('size',wt.DWORD),('ptr',ctypes.c_void_p)]


def protect(data,save):
    if os.name!='nt':
        raise ValueError('请在 Windows 本机设置')
    raw=ctypes.create_string_buffer(data)
    src=Blob(len(data),ctypes.cast(raw,ctypes.c_void_p))
    dest=Blob()
    lib=ctypes.WinDLL('crypt32',use_last_error=True)
    fn=lib.CryptProtectData if save else lib.CryptUnprotectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,
                 ctypes.c_void_p,ctypes.c_void_p,wt.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wt.BOOL
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dest)):
        raise OSError('本机项目凭据不可用')
    try:
        return ctypes.string_at(dest.ptr,dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.ptr))


def save_key(text):
    if not 8<=len(text)<=2048 or not text.isascii() or not text.isprintable() or ' ' in text:
        raise ValueError('请检查项目 API Key 的格式')
    atomic(path(),protect(text.encode(),True))


def local_key():
    try:
        return protect(path().read_bytes(),False).decode() if path().is_file() else ''
    except (OSError,UnicodeError):
        return ''
