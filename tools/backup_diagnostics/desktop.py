"""Windows native, standalone report preview. All dialogs require a user choice."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import sys
import threading

import diagnostics as D

LRESULT=C.c_ssize_t
WNDPROC=C.WINFUNCTYPE(LRESULT,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
U=C.WinDLL('user32',use_last_error=True);K=C.WinDLL('kernel32',use_last_error=True)
G=C.WinDLL('gdi32',use_last_error=True);CD=C.WinDLL('comdlg32',use_last_error=True)
S=C.WinDLL('shell32',use_last_error=True);O=C.WinDLL('ole32',use_last_error=True)


class WindowClass(C.Structure):
    _fields_=[('cbSize',W.UINT),('style',W.UINT),('lpfnWndProc',WNDPROC),('cbClsExtra',C.c_int),('cbWndExtra',C.c_int),
        ('hInstance',W.HINSTANCE),('hIcon',W.HICON),('hCursor',W.HANDLE),('hbrBackground',W.HBRUSH),
        ('lpszMenuName',W.LPCWSTR),('lpszClassName',W.LPCWSTR),('hIconSm',W.HICON)]


class OpenFile(C.Structure):
    _fields_=[('lStructSize',W.DWORD),('hwndOwner',W.HWND),('hInstance',W.HINSTANCE),('lpstrFilter',W.LPCWSTR),
        ('lpstrCustomFilter',W.LPWSTR),('nMaxCustFilter',W.DWORD),('nFilterIndex',W.DWORD),('lpstrFile',W.LPWSTR),
        ('nMaxFile',W.DWORD),('lpstrFileTitle',W.LPWSTR),('nMaxFileTitle',W.DWORD),('lpstrInitialDir',W.LPCWSTR),
        ('lpstrTitle',W.LPCWSTR),('Flags',W.DWORD),('nFileOffset',W.WORD),('nFileExtension',W.WORD),
        ('lpstrDefExt',W.LPCWSTR),('lCustData',W.LPARAM),('lpfnHook',C.c_void_p),('lpTemplateName',W.LPCWSTR),
        ('pvReserved',C.c_void_p),('dwReserved',W.DWORD),('FlagsEx',W.DWORD)]


class Browse(C.Structure):
    _fields_=[('hwndOwner',W.HWND),('pidlRoot',C.c_void_p),('pszDisplayName',W.LPWSTR),('lpszTitle',W.LPCWSTR),
        ('ulFlags',W.UINT),('lpfn',C.c_void_p),('lParam',W.LPARAM),('iImage',C.c_int)]


class MinMax(C.Structure):
    _fields_=[('reserved',W.POINT),('maximum',W.POINT),('position',W.POINT),('minimum_track',W.POINT),('maximum_track',W.POINT)]


def prototype(dll,name,result,args):
    fn=getattr(dll,name);fn.restype=result;fn.argtypes=args;return fn


prototype(K,'GetModuleHandleW',W.HMODULE,[W.LPCWSTR])
prototype(U,'RegisterClassExW',W.ATOM,[C.POINTER(WindowClass)])
prototype(U,'CreateWindowExW',W.HWND,[W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,C.c_void_p])
prototype(U,'DefWindowProcW',LRESULT,[W.HWND,W.UINT,W.WPARAM,W.LPARAM])
prototype(U,'SendMessageW',LRESULT,[W.HWND,W.UINT,W.WPARAM,W.LPARAM])
prototype(U,'PostMessageW',W.BOOL,[W.HWND,W.UINT,W.WPARAM,W.LPARAM])
prototype(U,'GetMessageW',W.BOOL,[C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT])
prototype(U,'DispatchMessageW',LRESULT,[C.POINTER(W.MSG)])
prototype(U,'TranslateMessage',W.BOOL,[C.POINTER(W.MSG)])
prototype(U,'SetWindowTextW',W.BOOL,[W.HWND,W.LPCWSTR])
prototype(U,'GetWindowTextLengthW',C.c_int,[W.HWND])
prototype(U,'GetWindowTextW',C.c_int,[W.HWND,W.LPWSTR,C.c_int])
prototype(U,'GetClientRect',W.BOOL,[W.HWND,C.POINTER(W.RECT)])
prototype(U,'GetWindowRect',W.BOOL,[W.HWND,C.POINTER(W.RECT)])
prototype(U,'MoveWindow',W.BOOL,[W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.BOOL])
prototype(U,'EnableWindow',W.BOOL,[W.HWND,W.BOOL])
prototype(U,'IsWindowEnabled',W.BOOL,[W.HWND])
prototype(U,'ShowWindow',W.BOOL,[W.HWND,C.c_int])
prototype(U,'DestroyWindow',W.BOOL,[W.HWND])
prototype(U,'SetTimer',C.c_size_t,[W.HWND,C.c_size_t,W.UINT,C.c_void_p])
prototype(U,'MessageBoxW',C.c_int,[W.HWND,W.LPCWSTR,W.LPCWSTR,W.UINT])
prototype(G,'GetStockObject',W.HANDLE,[C.c_int])
prototype(G,'CreateFontW',W.HANDLE,[C.c_int]*5+[W.DWORD]*8+[W.LPCWSTR])
prototype(G,'DeleteObject',W.BOOL,[W.HANDLE])
prototype(CD,'GetOpenFileNameW',W.BOOL,[C.POINTER(OpenFile)])
prototype(CD,'GetSaveFileNameW',W.BOOL,[C.POINTER(OpenFile)])
prototype(S,'SHBrowseForFolderW',C.c_void_p,[C.POINTER(Browse)])
prototype(S,'SHGetPathFromIDListEx',W.BOOL,[C.c_void_p,W.LPWSTR,W.DWORD,W.DWORD])
prototype(O,'CoTaskMemFree',None,[C.c_void_p])
prototype(O,'CoInitializeEx',C.c_long,[C.c_void_p,W.DWORD])
prototype(O,'CoUninitialize',None,[])

FILE,FOLDER,PROVIDER,SAVE,EXIT,LOCAL=101,102,103,104,105,106
RESULT=0x8001


def text(hwnd):
    buffer=C.create_unicode_buffer(U.GetWindowTextLengthW(hwnd)+1)
    U.GetWindowTextW(hwnd,buffer,len(buffer));return buffer.value


class App:
    def __init__(self,test=None):
        self.test=test;self.closed=False;self.working=False;self.report=None;self.source=None;self.local_details=[];self.local_mode=False
        self.phase=0;self.errors=[];self.controls={};self.result=None
        self.callback=WNDPROC(self.handle)
        instance=K.GetModuleHandleW(None)
        self.class_name='MCA_Offline_Diagnostics_'+D.VERSION.replace('.','')
        wc=WindowClass(cbSize=C.sizeof(WindowClass),lpfnWndProc=self.callback,hInstance=instance,
            hbrBackground=C.c_void_p(6),lpszClassName=self.class_name)
        U.RegisterClassExW(C.byref(wc))
        width=min(900,U.GetSystemMetrics(0)-30);height=min(650,U.GetSystemMetrics(1)-60)
        self.hwnd=U.CreateWindowExW(0,self.class_name,'MultiChat 本地备份诊断 · '+D.VERSION+'测试版',0x02CF0000,
            40,30,width,height,None,None,instance,None)
        if not self.hwnd:raise RuntimeError('Window unavailable')
        self.font=G.CreateFontW(-16,0,0,0,400,0,0,0,1,0,0,5,0,'Segoe UI')
        def control(key,cls,label,style=0):
            handle=U.CreateWindowExW(0,cls,label,0x50000000|style,0,0,10,10,self.hwnd,key if isinstance(key,int) else 0,instance,None)
            self.controls[key]=handle;U.SendMessageW(handle,0x30,self.font or G.GetStockObject(17),1);return handle
        control('header','STATIC','按1.4.1规则只读检查。报告脱敏；具体未知类型/字段名仅本机查看，不显示正文，不自动上传或复制。')
        control('label','STATIC','平台：')
        provider=control(PROVIDER,'COMBOBOX','',0x00210003)
        for label in ('Claude','Grok'):
            buffer=C.create_unicode_buffer(label)
            U.SendMessageW(provider,0x143,0,C.cast(buffer,C.c_void_p).value)
        self.combo_labels=[]
        for index in range(2):
            buffer=C.create_unicode_buffer(64);U.SendMessageW(provider,0x148,index,C.cast(buffer,C.c_void_p).value)
            self.combo_labels.append(buffer.value)
        U.SendMessageW(provider,0x14E,0,0)
        control(FILE,'BUTTON','选择备份文件…',0x00010000)
        control(FOLDER,'BUTTON','选择备份文件夹…',0x00010000)
        control('status','STATIC','请选择失败的备份文件或专用备份文件夹。支持ZIP，无需先解压。')
        preview=control('preview','EDIT','',0x00B108C4)
        U.SendMessageW(preview,0xC5,16*1024*1024,0)
        control(SAVE,'BUTTON','保存报告…',0x00010000);U.EnableWindow(self.controls[SAVE],False)
        control(LOCAL,'BUTTON','类型详情（仅本机）',0x00010000);U.EnableWindow(self.controls[LOCAL],False)
        control('footer','STATIC','原件只读；无自动上传。')
        control(EXIT,'BUTTON','退出',0x00010000)
        self.layout();U.ShowWindow(self.hwnd,0 if test else 5)
        if test:U.SetTimer(self.hwnd,1,100,None)

    def layout(self):
        if not self.controls or 'footer' not in self.controls:return
        r=W.RECT();U.GetClientRect(self.hwnd,C.byref(r));w=r.right;h=r.bottom
        positions={'header':(16,16,w-32,38),'label':(16,65,82,24),PROVIDER:(98,61,150,220),
            FILE:(264,60,150,30),FOLDER:(430,60,166,30),'status':(16,102,w-32,40),
            'preview':(16,148,w-32,max(80,h-212)),SAVE:(16,h-46,142,30),
            LOCAL:(174,h-46,168,30),'footer':(356,h-42,max(100,w-482),36),EXIT:(w-110,h-46,94,30)}
        for key,pos in positions.items():U.MoveWindow(self.controls[key],*pos,True)

    def notify(self,message):
        if self.test:self.errors.append(message)
        else:U.MessageBoxW(self.hwnd,message,'本地备份诊断',0x40)

    def file_dialog(self,save=False):
        if self.test:return self.test/('claude-report.json' if self.phase==0 else 'grok-report.json') if save else self.test/'claude-backup'
        buffer=C.create_unicode_buffer(32768)
        if save:buffer.value=('Claude' if self.provider()=='claude' else 'Grok')+'-结构诊断报告.json'
        dialog=OpenFile(lStructSize=C.sizeof(OpenFile),hwndOwner=self.hwnd,
            lpstrFilter='JSON报告\0*.json\0\0' if save else '备份文件（ZIP或JSON）\0*.zip;*.json\0所有文件\0*.*\0\0',
            lpstrFile=C.cast(buffer,W.LPWSTR),nMaxFile=len(buffer),
            lpstrTitle='报告另存到备份文件夹之外（使用新文件名）' if save else '选择失败的备份文件（只读）',
            Flags=0x02080808|(0 if save else 0x1000),lpstrDefExt='json' if save else None)
        okay=(CD.GetSaveFileNameW if save else CD.GetOpenFileNameW)(C.byref(dialog))
        return Path(buffer.value) if okay else None

    def folder_dialog(self):
        if self.test:return self.test/'grok-backup'
        display=C.create_unicode_buffer(32768)
        initialized=O.CoInitializeEx(None,2)
        try:
            options=Browse(hwndOwner=self.hwnd,pszDisplayName=C.cast(display,W.LPWSTR),
                lpszTitle='选择专用备份文件夹；只检查所选目录，不扫描其他位置。',ulFlags=0x241)
            item=S.SHBrowseForFolderW(C.byref(options))
            if not item:return None
            try:
                buffer=C.create_unicode_buffer(32768)
                return Path(buffer.value) if S.SHGetPathFromIDListEx(item,buffer,len(buffer),0) else None
            finally:O.CoTaskMemFree(item)
        finally:
            if initialized>=0:O.CoUninitialize()

    def provider(self):return 'grok' if U.SendMessageW(self.controls[PROVIDER],0x147,0,0)==1 else 'claude'

    def scan(self,source):
        if not source or self.working:return
        self.source=source;self.report=None;self.working=True;self.local_details=[];self.local_mode=False
        U.SetWindowTextW(self.controls[LOCAL],'类型详情（仅本机）')
        for key in (FILE,FOLDER,PROVIDER,SAVE,LOCAL):U.EnableWindow(self.controls[key],False)
        U.SetWindowTextW(self.controls['preview'],'');U.SetWindowTextW(self.controls['status'],'正在只读检查；未写入归档，也未生成报告文件…')
        provider=self.provider()
        def work():
            self.report=D.diagnose(source,provider,self.local_details)
            if not self.closed:U.PostMessageW(self.hwnd,RESULT,0,0)
        threading.Thread(target=work,daemon=True).start()

    def finished(self):
        self.working=False
        for key in (FILE,FOLDER,PROVIDER,SAVE,LOCAL):U.EnableWindow(self.controls[key],True)
        U.SetWindowTextW(self.controls['preview'],D.report_text(self.report).replace('\n','\r\n'))
        code=self.report['issue_counts']
        message='结构检查结束；未发现本工具可识别的结构问题。仍需在主程序实际导入验证。'
        if code:
            message='发现需核对的结构或文件问题，请保存报告。编号从1开始；不包含未知值原文。'
            if self.report.get('claude_checks',{}).get('read_status')=='incomplete':message='读取检查未完成；请先查看脱敏报告中的读取/限额问题，不能按部分内容判定整个备份。'
            elif 'INVALID_CLAUDE_CONTENT' in code or 'CLAUDE_CHAIN_UNAVAILABLE' in code:message='对话结构或主链未能完成解析；请查看脱敏报告和仅本机类型详情。'
            elif 'INVALID_CLAUDE_PROJECTS' in code:message='已定位：项目结构不符合1.4.1规则；报告含字段/文档类型统计。'
            elif 'UNKNOWN_CLAUDE_MEMORY_SCOPE' in code:message='部分Claude记忆归属尚未识别；报告含脱敏结构分类，请保存供核对。'
            elif 'UNSUPPORTED_CLAUDE_MEMORY' in code:message='识别到现有导入器不接受的Claude记忆封装。请保存报告。'
            elif 'UNKNOWN_CLAUDE_MAIN_BLOCK' in code:message='已定位主链未知内容块。点“类型详情（仅本机）”查看类型和结构；各阶段检查结论在脱敏报告。'
            elif 'UNKNOWN_CLAUDE_BRANCH_BLOCK' in code:message='未知内容块仅在未选分支；当前主链没有未知块阻断，其他结构问题仍需查看报告。'
            elif 'CLAUDE_LEGACY_MEMORY' in code:message='含Claude旧记忆字段；请结合结构分类核对，不代表整份备份均不支持。'
            elif 'UNKNOWN_GROK_SENDER' in code:message='识别到现有导入器不接受的Grok角色。请保存报告。'
        U.SetWindowTextW(self.controls['status'],message)

    def toggle_local(self):
        if not self.report or self.working:return
        self.local_mode=not self.local_mode
        preview=D.C.local_text(self.report,self.local_details) if self.local_mode else D.report_text(self.report)
        U.SetWindowTextW(self.controls['preview'],preview.replace('\n','\r\n'))
        U.SetWindowTextW(self.controls[LOCAL],'返回脱敏报告' if self.local_mode else '类型详情（仅本机）')
        U.EnableWindow(self.controls[SAVE],not self.local_mode)
        if self.local_mode:U.SetWindowTextW(self.controls['status'],'当前为仅本机详情，可能含私人类型/字段名。不含正文；不会保存、上传或自动复制。返回脱敏报告后才能另存报告。')
        else:self.finished()

    def save(self):
        if not self.report or self.working or self.local_mode:return
        target=self.file_dialog(True)
        if target:
            try:D.save_report(self.report,target,self.source)
            except Exception:self.notify('无法保存：请使用新的JSON文件名，并放在所选备份文件夹之外。原始资料未更改。');return
            U.SetWindowTextW(self.controls['status'],'报告已保存。请先检查内容，再自行决定是否分享这份JSON报告。')

    def timer(self):
        if self.working:return
        try:
            if self.phase==0 and self.report is None:self.scan(self.file_dialog());return
            if self.phase==0:
                assert self.combo_labels==['Claude','Grok']
                memory=next(s for s in self.report['sections'] if s.get('kind')=='claude_memories')
                assert memory['legacy']['project_values']==1
                assert self.report['tool_version']==D.VERSION and self.report['report_format']==D.REPORT_FORMAT
                assert memory['compatibility']=='supported_structure'
                assert memory['memory_structure']['project_key_relation_counts']=={'path_stem_match':1}
                assert '主链未知内容块' in text(self.controls['status'])
                assert 'PRIVATE' not in text(self.controls['preview'])
                assert 'UNKNOWN_CLAUDE_MAIN_BLOCK' in self.report['issue_counts']
                self.toggle_local();assert 'synthetic_unreviewed' in text(self.controls['preview'])
                assert 'PRIVATE_BODY_SENTINEL' not in text(self.controls['preview'])
                assert not U.IsWindowEnabled(self.controls[SAVE])
                self.save();assert not (self.test/'claude-report.json').exists()
                self.toggle_local();assert U.IsWindowEnabled(self.controls[SAVE])
                assert U.IsWindowEnabled(self.controls[SAVE])
                self.save();assert json.loads((self.test/'claude-report.json').read_text(encoding='utf-8'))==self.report
                self.phase=1;U.SendMessageW(self.controls[PROVIDER],0x14E,1,0)
                self.handle(self.hwnd,0x111,PROVIDER|(1<<16),0)
                assert self.report is None and not U.IsWindowEnabled(self.controls[SAVE])
                self.scan(self.folder_dialog());return
            assert 'UNKNOWN_GROK_SENDER' in self.report['issue_counts']
            assert 'PRIVATE' not in text(self.controls['preview'])
            self.save();expected=(self.test/'grok-report.json').read_bytes();self.save()
            assert len(self.errors)==1 and (self.test/'grok-report.json').read_bytes()==expected
            assert json.loads(expected)==self.report
            assert all(U.IsWindowEnabled(self.controls[k]) for k in (FILE,FOLDER,PROVIDER,SAVE,LOCAL))
            self.result=dict(ok=True,claude_preview=True,grok_preview=True,privacy_filtered=True,save_matches_preview=True,
                overwrite_refused=True,controls_restored=True,platform_labels_correct=True,platform_change_clears_report=True,
                memory_shape_preview=True,local_types_separated=True,raw_details_not_saved=True,reviewed_legacy_memory_supported=True,tool_version=D.VERSION,report_format=D.REPORT_FORMAT,platform='win32')
        except Exception:self.result=dict(ok=False,error='GUI_SELF_CHECK_FAILED')
        U.DestroyWindow(self.hwnd)

    def handle(self,hwnd,msg,wparam,lparam):
        try:
            if msg==0x24:
                sizes=C.cast(lparam,C.POINTER(MinMax)).contents;sizes.minimum_track.x=660;sizes.minimum_track.y=400
                return 0
            if msg==0x5:self.layout();return 0
            if msg==0x111:
                command=wparam & 0xFFFF
                if command==FILE:self.scan(self.file_dialog())
                elif command==FOLDER:self.scan(self.folder_dialog())
                elif command==SAVE:self.save()
                elif command==LOCAL:self.toggle_local()
                elif command==EXIT:U.DestroyWindow(hwnd)
                elif command==PROVIDER and (wparam>>16)==1 and not self.working:
                    self.report=None;self.source=None;self.local_details=[];self.local_mode=False
                    U.EnableWindow(self.controls[SAVE],False);U.EnableWindow(self.controls[LOCAL],False)
                    U.SetWindowTextW(self.controls[LOCAL],'类型详情（仅本机）')
                    U.SetWindowTextW(self.controls['preview'],'');U.SetWindowTextW(self.controls['status'],'平台已切换，请重新选择备份。')
                return 0
            if msg==RESULT:self.finished();return 0
            if msg==0x113 and self.test:self.timer();return 0
            if msg==0x2:
                self.closed=True
                if getattr(self,'font',None):G.DeleteObject(self.font)
                U.PostQuitMessage(0);return 0
        except Exception:
            if self.test:self.result=dict(ok=False,error='GUI_EVENT_FAILED');U.DestroyWindow(hwnd)
            else:self.notify('本次操作无法完成。未修改原始备份；请重新选择文件。')
            return 0
        return U.DefWindowProcW(hwnd,msg,wparam,lparam)

    def run(self):
        message=W.MSG()
        while U.GetMessageW(C.byref(message),None,0,0)>0:
            U.TranslateMessage(C.byref(message));U.DispatchMessageW(C.byref(message))
        return self.result


def self_test(root):
    root=Path(root).resolve(strict=True)
    if (root/'synthetic-only.txt').read_text(encoding='utf-8')!='MCA diagnostic checks':raise ValueError('Isolated marker required')
    if (root/'claude-backup').exists():raise ValueError('Existing test retained')
    claude=root/'claude-backup';claude.mkdir()
    memory=dict(account_uuid='PRIVATE_ID',conversations_memory='PRIVATE_TEXT',project_memories={'PRIVATE_PROJECT':'PRIVATE_CONTENT'},
                memory_files=[dict(path='/areas/PRIVATE_PROJECT.md',content='PRIVATE_TEXT')])
    (claude/'memories.json').write_text(json.dumps(memory),encoding='utf-8')
    # One explicitly selected directory contains memories and unknown conversation content.
    (claude/'conversations.json').write_text(json.dumps([dict(uuid='synthetic',chat_messages=[dict(uuid='m',sender='human',content=[dict(type='synthetic_unreviewed',text='PRIVATE_BODY_SENTINEL')])])]),encoding='utf-8')
    folder=root/'grok-backup';folder.mkdir()
    grok=dict(conversations=[dict(conversation={'id':'PRIVATE_ID'},responses=[dict(response=dict(sender='PRIVATE_ROLE',message='PRIVATE_TEXT'))])])
    (folder/'prod-grok-backend.json').write_text(json.dumps(grok),encoding='utf-8')
    before={p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}
    result=App(root).run() or dict(ok=False,error='GUI_NO_RESULT')
    result['inputs_unchanged']=all((root/n).read_bytes()==v for n,v in before.items())
    result['ok']=bool(result['ok'] and result['inputs_unchanged'])
    (root/'native-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if result['ok'] else 1


def main():
    parser=argparse.ArgumentParser(description='Offline backup structure diagnosis')
    parser.add_argument('--provider',choices=['claude','grok']);parser.add_argument('--input');parser.add_argument('--output');parser.add_argument('--self-test')
    args=parser.parse_args()
    if args.self_test:return self_test(args.self_test)
    if args.provider or args.input or args.output:
        if not all((args.provider,args.input,args.output)):return 2
        try:D.save_report(D.diagnose(args.input,args.provider),args.output,args.input);return 0
        except Exception:return 2
    App().run();return 0


if __name__=='__main__':
    try:code=main()
    except Exception:
        if len(sys.argv)==1:U.MessageBoxW(None,'工具无法启动。未修改备份；请保留本程序并反馈启动失败。','本地备份诊断',0x10)
        code=1
    sys.exit(code)
