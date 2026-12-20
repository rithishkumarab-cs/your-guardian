"""Select the NVIDIA adapter by actual DXGI index on Windows.

No external dependency. If enumeration is unavailable, allow the operator
to choose the adapter explicitly. DirectML interprets the index as DXGI.
"""
import os
import ctypes as ct
import uuid

def list_adapters():
    if os.name != "nt":
        return []
    from ctypes import wintypes as wt

    class GUID(ct.Structure):
        _fields_ = [("bytes", ct.c_ubyte * 16)]
    class LUID(ct.Structure):
        _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]
    class DESC(ct.Structure):
        _fields_ = [("Description", wt.WCHAR * 128), ("VendorId", wt.UINT),
                    ("DeviceId", wt.UINT), ("SubSysId", wt.UINT), ("Revision", wt.UINT),
                    ("DedicatedVideoMemory", ct.c_size_t), ("DedicatedSystemMemory", ct.c_size_t),
                    ("SharedSystemMemory", ct.c_size_t), ("AdapterLuid", LUID), ("Flags", wt.UINT)]
    HRESULT=ct.c_long
    factory=ct.c_void_p()
    iid=GUID((ct.c_ubyte*16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le))
    create=ct.WinDLL("dxgi.dll").CreateDXGIFactory1
    create.argtypes=[ct.POINTER(GUID),ct.POINTER(ct.c_void_p)]
    create.restype=HRESULT

    def method(ptr,index,restype,*types):
        table=ct.cast(ptr,ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        return ct.WINFUNCTYPE(restype,ct.c_void_p,*types)(table[index])
    def release(ptr):
        if ptr: method(ptr,2,wt.ULONG)(ptr)
    if create(ct.byref(iid),ct.byref(factory))<0:return []
    adapters=[]
    try:
        enum=method(factory,12,HRESULT,wt.UINT,ct.POINTER(ct.c_void_p))
        for i in range(32):
            adapter=ct.c_void_p()
            if enum(factory,i,ct.byref(adapter))<0:break
            try:
                d=DESC()
                if method(adapter,10,HRESULT,ct.POINTER(DESC))(adapter,ct.byref(d))>=0:
                    adapters.append({"id":i,"name":d.Description.strip(),"vendor":int(d.VendorId),
                                     "vram_mb":int(d.DedicatedVideoMemory//(1024*1024)),
                                     "software":bool(d.Flags&2)})
            finally:release(adapter)
    finally:release(factory)
    return adapters

def choose_device(request="auto"):
    try: adapters=list_adapters()
    except Exception: adapters=[]
    if str(request).lower()=="auto":
        physical=[a for a in adapters if not a["software"]]
        nvidia=[a for a in physical if a["vendor"]==0x10de]
        choices=nvidia or physical
        chosen=max(choices,key=lambda a:a["vram_mb"]) if choices else None
        return (chosen["id"],chosen["name"]) if chosen else (0,"DXGI adapter 0 (name unavailable)")
    index=int(request)
    if index<0:raise ValueError("GPU adapter ID must be non-negative")
    return index,next((a["name"] for a in adapters if a["id"]==index),f"DXGI adapter {index}")
