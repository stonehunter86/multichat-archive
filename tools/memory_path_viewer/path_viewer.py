"""Standalone Windows local viewer. Raw paths stay in the user's own window."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import sys

if not getattr(sys,'frozen',False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backup_diagnostics'))
import desktop as UI
import path_reader as R
U,K,G=UI.U,UI.K,UI.G
VERSION='0.1.0'
SELECT,FILL,COPY,EXIT=201,202,203,204
UI.prototype(U,'OpenClipboard',W.BOOL,[W.HWND]);UI.prototype(U,'CloseClipboard',W.BOOL,[])
UI.prototype(U,'EmptyClipboard',W.BOOL,[]);UI.prototype(U,'SetClipboardData',W.HANDLE,[W.UINT,W.HANDLE])
UI.prototype(K,'GlobalAlloc',W.HANDLE,[W.UINT,C.c_size_t]);UI.prototype(K,'GlobalLock',C.c_void_p,[W.HANDLE])
UI.prototype(K,'GlobalUnlock',W.BOOL,[W.HANDLE]);UI.prototype(K,'GlobalFree',W.HANDLE,[W.HANDLE])

def clipboard(hwnd,value):
    raw=(value+'\0').encode('utf-16-le')
    handle=K.GlobalAlloc(0x2,len(raw))
    if not handle:raise RuntimeError('Clipboard unavailable')
    transferred=False
    try:
        pointer=K.GlobalLock(handle)
        if not pointer:raise RuntimeError('Clipboard unavailable')
        try:C.memmove(pointer,raw,len(raw))
        finally:K.GlobalUnlock(handle)
        if not U.OpenClipboard(hwnd):raise RuntimeError('Clipboard unavailable')
        try:
            if not U.EmptyClipboard() or not U.SetClipboardData(13,handle):raise RuntimeError('Clipboard unavailable')
            transferred=True
        finally:U.CloseClipboard()
    finally:
        if not transferred:K.GlobalFree(handle)

class App:
    def __init__(self,test=None):
        self.test=test;self.paths=[];self.controls={};self.result=None;self.copied=[]
        self.callback=UI.WNDPROC(self.handle);instance=K.GetModuleHandleW(None)
        self.class_name='MCA_Local_Memory_Path_Viewer_010'
        wc=UI.WindowClass(cbSize=C.sizeof(UI.WindowClass),lpfnWndProc=self.callback,hInstance=instance,
            hbrBackground=C.c_void_p(6),lpszClassName=self.class_name)
        U.RegisterClassExW(C.byref(wc))
        self.hwnd=U.CreateWindowExW(0,self.class_name,'Claude 记忆路径查看器 · 0.1.0',0x02CF0000,
            40,30,min(900,U.GetSystemMetrics(0)-30),min(700,U.GetSystemMetrics(1)-60),None,None,instance,None)
        if not self.hwnd:raise RuntimeError('Window unavailable')
        self.font=G.CreateFontW(-16,0,0,0,400,0,0,0,1,0,0,5,0,'Segoe UI')
        def control(key,cls,label,style=0):
            child=U.CreateWindowExW(0,cls,label,0x50000000|style,0,0,10,10,self.hwnd,
                key if isinstance(key,int) else 0,instance,None)
            self.controls[key]=child;U.SendMessageW(child,0x30,self.font or G.GetStockObject(17),1);return child
        control('header','STATIC','只显示记忆列表中的路径，不显示正文。原始路径可能含私人名称，请留在本机查看。')
        control(SELECT,'BUTTON','选择记忆 JSON 文件…',0x10000)
        control('status','STATIC','请选择 8月19—9月3 备份中刚解压的记忆 JSON。')
        control('raw_label','STATIC','本机原始路径（只读）：')
        control('raw','EDIT','',0x00B108C4)
        control(FILL,'BUTTON','填入两条路径示例',0x10000);U.EnableWindow(self.controls[FILL],False)
        control('edit_label','STATIC','下方可编辑：把私人名称、标题和 ID 替换为 <已脱敏>。')
        control('edited','EDIT','',0x00B100C4)
        U.SendMessageW(self.controls['raw'],0xC5,16*1024*1024,0)
        U.SendMessageW(self.controls['edited'],0xC5,32768,0)
        control(COPY,'BUTTON','复制编辑框中的内容',0x10000)
        control('footer','STATIC','只在点击此按钮时复制编辑框内容；不写报告文件、不自动上传。')
        control(EXIT,'BUTTON','退出',0x10000)
        self.layout();U.ShowWindow(self.hwnd,0 if test else 5)
        if test:U.SetTimer(self.hwnd,1,100,None)

    def layout(self):
        if 'footer' not in self.controls:return
        r=W.RECT();U.GetClientRect(self.hwnd,C.byref(r));w,h=r.right,r.bottom
        raw_height=max(90,(h-285)//2);middle=138+raw_height+12
        positions={'header':(16,14,w-32,42),SELECT:(16,62,210,32),'status':(244,66,w-260,40),
            'raw_label':(16,110,w-32,24),'raw':(16,138,w-32,raw_height),
            FILL:(16,middle,190,30),'edit_label':(222,middle+3,w-238,42),
            'edited':(16,middle+46,w-32,max(70,h-middle-106)),
            COPY:(16,h-46,190,30),'footer':(222,h-44,max(100,w-346),40),EXIT:(w-108,h-46,92,30)}
        for key,pos in positions.items():U.MoveWindow(self.controls[key],*pos,True)

    def notify(self,message):
        if not self.test:U.MessageBoxW(self.hwnd,message,'记忆路径查看器',0x40)

    def select(self):
        buffer=C.create_unicode_buffer(32768)
        dialog=UI.OpenFile(lStructSize=C.sizeof(UI.OpenFile),hwndOwner=self.hwnd,
            lpstrFilter='记忆 JSON 文件\0*.json\0\0',lpstrFile=C.cast(buffer,W.LPWSTR),nMaxFile=len(buffer),
            lpstrTitle='选择已解压记忆JSON（只读，不选择对话JSON）',Flags=0x02081808)
        if UI.CD.GetOpenFileNameW(C.byref(dialog)):self.load(Path(buffer.value))

    def load(self,source):
        self.paths=[]
        U.SetWindowTextW(self.controls['raw'],'');U.SetWindowTextW(self.controls['edited'],'')
        U.EnableWindow(self.controls[FILL],False)
        try:self.paths=R.read_memory_paths(source)
        except R.PathReadError:
            U.SetWindowTextW(self.controls['status'],'未读取到有效记忆列表；请选 memories 中的 JSON。原文件未改。')
            return
        U.SetWindowTextW(self.controls['raw'],'\r\n'.join(str(i)+'. '+json.dumps(p,ensure_ascii=False) for i,p in enumerate(self.paths,1)))
        U.SetWindowTextW(self.controls['status'],f'只提取 memory_files 中的 {len(self.paths)} 条路径，其他 path 已排除。')
        U.EnableWindow(self.controls[FILL],True)

    def fill(self):
        if self.paths:U.SetWindowTextW(self.controls['edited'],'\r\n'.join(json.dumps(p,ensure_ascii=False) for p in R.representative_paths(self.paths)))

    def copy(self):
        value=UI.text(self.controls['edited'])
        if not value.strip():self.notify('请先填入路径示例，在下方编辑后再复制。');return
        try:
            if self.test:self.copied.append(value)
            else:clipboard(self.hwnd,value)
            U.SetWindowTextW(self.controls['status'],'已复制编辑框内容。发送前可再查看一次；原备份未改。')
        except Exception:self.notify('剪贴板暂时不可用，可以在编辑框中选中文字后按 Ctrl+C。')

    def timer(self):
        try:
            assert not self.paths and not self.copied
            self.load(self.test/'memory.json')
            assert len(self.paths)==3 and 'PRIVATE_BODY' not in UI.text(self.controls['raw'])
            assert 'PRIVATE_DIRECTORY' in UI.text(self.controls['raw'])
            assert UI.text(self.controls['edited'])=='' and not self.copied
            self.fill();assert len(UI.text(self.controls['edited']).splitlines())==2
            assert 'PRIVATE_BODY' not in UI.text(self.controls['edited'])
            edited='"/<已脱敏>.md"\r\n"/<已脱敏>/<已脱敏>.md"'
            U.SetWindowTextW(self.controls['edited'],edited);self.copy();assert self.copied==[edited]
            for width,height in ((900,700),(760,560)):
                U.MoveWindow(self.hwnd,-3000,-3000,width,height,True)
                r=W.RECT();U.GetWindowRect(self.hwnd,C.byref(r))
                for child in self.controls.values():
                    b=W.RECT();U.GetWindowRect(child,C.byref(b))
                    assert b.left>=r.left and b.right<=r.right and b.top>=r.top and b.bottom<=r.bottom
            self.result=dict(ok=True,only_memory_paths=True,no_body_in_ui=True,initial_editor_empty=True,
                copy_only_edited_text=True,real_clipboard_untouched_in_selftest=True,minimum_bounds=True)
        except Exception:self.result=dict(ok=False,error='PATH_VIEWER_SELFTEST_FAILED')
        U.DestroyWindow(self.hwnd)

    def handle(self,hwnd,msg,wparam,lparam):
        try:
            if msg==0x24:
                sizes=C.cast(lparam,C.POINTER(UI.MinMax)).contents;sizes.minimum_track.x=760;sizes.minimum_track.y=560;return 0
            if msg==0x5:self.layout();return 0
            if msg==0x111:
                command=wparam&0xFFFF
                if command==SELECT:self.select()
                elif command==FILL:self.fill()
                elif command==COPY:self.copy()
                elif command==EXIT:U.DestroyWindow(hwnd)
                return 0
            if msg==0x113 and self.test:self.timer();return 0
            if msg==0x2:
                if getattr(self,'font',None):G.DeleteObject(self.font)
                U.PostQuitMessage(0);return 0
        except Exception:
            if self.test:self.result=dict(ok=False,error='PATH_VIEWER_EVENT_FAILED');U.DestroyWindow(hwnd)
            else:self.notify('本次操作未完成，原始文件未修改。')
            return 0
        return U.DefWindowProcW(hwnd,msg,wparam,lparam)

    def run(self):
        message=W.MSG()
        while U.GetMessageW(C.byref(message),None,0,0)>0:U.TranslateMessage(C.byref(message));U.DispatchMessageW(C.byref(message))
        return self.result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--self-test');args=parser.parse_args()
    if not args.self_test:App().run();return 0
    folder=Path(args.self_test).resolve(strict=True)
    if (folder/'synthetic-only.txt').read_text(encoding='utf-8')!='MCA path viewer checks':return 2
    source=folder/'memory.json'
    if source.exists():return 2
    source.write_text(json.dumps(dict(path='PRIVATE_OTHER',memory_files=[
        dict(path='/PRIVATE_DIRECTORY/PRIVATE_FILE.md',content='PRIVATE_BODY'),
        dict(path='/PRIVATE_ROOT.md',content='PRIVATE_BODY'),dict(path='/PRIVATE_THIRD.md',content='PRIVATE_BODY')],
        conversations=[dict(path='PRIVATE_DISTRACTOR')])) ,encoding='utf-8')
    before=source.read_bytes();result=App(folder).run() or dict(ok=False)
    result['input_unchanged']=source.read_bytes()==before
    result['ok']=bool(result['ok'] and result['input_unchanged'])
    (folder/'native-result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return 0 if result['ok'] else 1

if __name__=='__main__':
    try:code=main()
    except Exception:code=1
    sys.exit(code)
