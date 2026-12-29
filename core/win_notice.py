"""Optional transient Windows notification. No registration, shortcut or global policy changes."""
import os
import time


def notify(title, body, shutdown):
    if os.name!="nt" or os.environ.get("CDA_OFFLINE")=="1" or shutdown.is_set():
        return False
    import ctypes as c
    from ctypes import wintypes as w
    shell,user=c.windll.shell32,c.windll.user32
    state=w.DWORD()
    # QUNS_ACCEPTS_NOTIFICATIONS only. The shell can still suppress or dismiss a banner.
    if shell.SHQueryUserNotificationState(c.byref(state))!=0 or state.value!=5:
        return False
    class Data(c.Structure):
        _fields_=[("cbSize",w.DWORD),("hWnd",w.HWND),("uID",w.UINT),("flags",w.UINT),
                  ("message",w.UINT),("icon",w.HICON),("tip",w.WCHAR*128),("state",w.DWORD),
                  ("mask",w.DWORD),("info",w.WCHAR*256),("timeout",w.UINT),("title",w.WCHAR*64),
                  ("infoFlags",w.DWORD),("guid",c.c_byte*16),("balloonIcon",w.HICON)]
    user.CreateWindowExW.restype=w.HWND
    user.CreateWindowExW.argtypes=[w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,
                                   w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p]
    user.LoadIconW.restype=w.HICON
    user.LoadIconW.argtypes=[w.HINSTANCE,c.c_void_p]
    user.DestroyWindow.argtypes=[w.HWND]
    user.PeekMessageW.argtypes=[c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT,w.UINT]
    shell.Shell_NotifyIconW.argtypes=[w.DWORD,c.POINTER(Data)]
    # A message-only window receives the click. Only the plugin's own ephemeral icon is removed.
    handle=user.CreateWindowExW(0,"STATIC","Dual Agent",0,0,0,0,0,w.HWND(-3),None,None,None)
    if not handle:
        return False
    data=Data(cbSize=c.sizeof(Data),hWnd=handle,uID=1,flags=0x7,message=0x8051,
              icon=user.LoadIconW(None,32516),tip="Dual Agent")
    try:
        if not shell.Shell_NotifyIconW(0,c.byref(data)):
            return False
        data.info=body[:240]
        data.title=title[:60]
        data.flags=0x10|0x40  # NIF_INFO | NIF_REALTIME
        data.infoFlags=0x01|0x10|0x80  # INFO, NOSOUND, RESPECT_QUIET_TIME
        if not shell.Shell_NotifyIconW(1,c.byref(data)):
            return False
        msg=w.MSG()
        deadline=time.monotonic()+35
        while time.monotonic()<deadline and not shutdown.wait(.08):
            while user.PeekMessageW(c.byref(msg),handle,0,0,1):
                if msg.message==data.message:
                    if msg.lParam==0x405:  # NIN_BALLOONUSERCLICK
                        return True
                    if msg.lParam in (0x403,0x404):
                        return False
                user.DispatchMessageW(c.byref(msg))
        return False
    finally:
        shell.Shell_NotifyIconW(2,c.byref(data))
        user.DestroyWindow(handle)
