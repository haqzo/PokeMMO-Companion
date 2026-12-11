"""Request a larger supported desktop mode on an isolated Windows CI runner."""
import ctypes as C
from ctypes import wintypes as W
import json,sys
if sys.platform!="win32":raise SystemExit("Windows only")
class DEVMODEW(C.Structure):
    _fields_=[("dmDeviceName",W.WCHAR*32),("dmSpecVersion",W.WORD),("dmDriverVersion",W.WORD),("dmSize",W.WORD),("dmDriverExtra",W.WORD),("dmFields",W.DWORD),("union1",C.c_byte*16),("dmColor",W.SHORT),("dmDuplex",W.SHORT),("dmYResolution",W.SHORT),("dmTTOption",W.SHORT),("dmCollate",W.SHORT),("dmFormName",W.WCHAR*32),("dmLogPixels",W.WORD),("dmBitsPerPel",W.DWORD),("dmPelsWidth",W.DWORD),("dmPelsHeight",W.DWORD),("dmDisplayFlags",W.DWORD),("dmDisplayFrequency",W.DWORD),("dmICMMethod",W.DWORD),("dmICMIntent",W.DWORD),("dmMediaType",W.DWORD),("dmDitherType",W.DWORD),("dmReserved1",W.DWORD),("dmReserved2",W.DWORD),("dmPanningWidth",W.DWORD),("dmPanningHeight",W.DWORD)]
u=C.windll.user32
u.EnumDisplaySettingsW.argtypes=[W.LPCWSTR,W.DWORD,C.POINTER(DEVMODEW)]
u.ChangeDisplaySettingsW.argtypes=[C.POINTER(DEVMODEW),W.DWORD]
u.ChangeDisplaySettingsW.restype=W.LONG
def mode(i):
    d=DEVMODEW();d.dmSize=C.sizeof(d)
    return d if u.EnumDisplaySettingsW(None,i,C.byref(d)) else None
def dims(d):return [d.dmPelsWidth,d.dmPelsHeight] if d else None
old=mode(0xffffffff);modes=[];i=0
while True:
    d=mode(i)
    if d is None:break
    if d.dmPelsWidth>=1600 and d.dmPelsHeight>=1000 and d.dmBitsPerPel>=24:modes.append(d)
    i+=1
attempts=[]
if old and (old.dmPelsWidth<1600 or old.dmPelsHeight<1000):
    for d in sorted(modes,key=lambda v:(abs(v.dmPelsWidth-1920)+abs(v.dmPelsHeight-1080),-v.dmDisplayFrequency)):
        d.dmFields=0x80000|0x100000
        result=u.ChangeDisplaySettingsW(C.byref(d),2) # CDS_TEST
        attempts.append({"mode":dims(d),"test":result})
        if result==0:
            result=u.ChangeDisplaySettingsW(C.byref(d),0)
            attempts[-1]["apply"]=result
            if result==0:break
new=mode(0xffffffff)
print(json.dumps({"original":dims(old),"actual":dims(new),"attempts":attempts,"larger_mode_available":bool(new and new.dmPelsWidth>=1600 and new.dmPelsHeight>=1000)}))
