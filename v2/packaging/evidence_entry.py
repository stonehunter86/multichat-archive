"""Read-only T7-43 candidate. No import, vault, config, network or automatic save."""
import argparse
from collections import Counter
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import sys

import compat_reports
import core
import diagnostic_reports
import import_engine


class EvidenceError(ValueError):
    """Only fixed user-facing messages; never relay private exception values."""


def unlinked(path):
    """Reject actual links in every path component; accept canonical aliases."""
    path = Path(path).absolute()
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise EvidenceError('所选路径或上级目录是符号链接或目录联接，请选择常规目录。')
    return path.resolve()


def generate(source):
    source = unlinked(source)
    if not source.is_dir():
        raise EvidenceError('所选备份目录不存在或不是目录。')
    snapshot = import_engine.builtin_snapshot()
    observer = compat_reports.Collector(snapshot, compat_reports.DIAGNOSTIC_VERSION,
        compat_reports.DIAGNOSTIC_BUILD, diagnostic_only=True)
    observer.bind_inputs([source])
    with compat_reports.bind(observer):
        try:
            core._selected_input_files(source, Counter())
        except Exception as error:
            observer.failed(error)
            bundle = observer.finish(error=error)
        else:
            bundle = observer.finish(result={'cancelled': True})
    doc = diagnostic_reports.build(bundle, snapshot, [source], rejection=observer.rejection)
    return doc, diagnostic_reports.render(doc)


def save(source, target, data):
    source = Path(source).resolve()
    target = Path(target).absolute()
    if target.suffix.lower() != '.md':
        raise EvidenceError('报告扩展名必须是.md。')
    parent = unlinked(target.parent)
    if not parent.is_dir():
        raise EvidenceError('报告保存目录不存在或不是目录。')
    if target.is_symlink() or target.is_junction():
        raise EvidenceError('报告目标是符号链接或目录联接，请选择新文件名。')
    target = parent / target.name
    if target.resolve().is_relative_to(source):
        raise EvidenceError('报告不能保存在备份目录里，请选择备份目录以外的位置。')
    with target.open('xb') as stream:
        stream.write(data)


def error_message(error, step):
    if isinstance(error, EvidenceError):
        return step+'：'+str(error)
    if isinstance(error, FileExistsError):
        return step+'：同名报告已存在，请换个文件名；原文件未覆盖。'
    if isinstance(error, PermissionError):
        return step+'：没有访问或写入权限，请选择可访问的目录。'
    if isinstance(error, FileNotFoundError):
        return step+'：所选文件或目录已不存在。'
    if isinstance(error, OSError):
        return step+'：系统读写失败（OSError），请检查位置是否可访问、磁盘是否可用。'
    if isinstance(error, TypeError):
        return step+'：TypeError: 参数或缓冲区类型不匹配（程序错误）。'
    return step+'：'+type(error).__name__+'（程序错误，未显示原始异常中的本机路径或数据）。'


def message(text, flags=0):
    user = C.WinDLL('user32', use_last_error=True)
    user.MessageBoxW.argtypes = [W.HWND, W.LPCWSTR, W.LPCWSTR, W.UINT]
    return user.MessageBoxW(None, text, 'T7-43只读取证候选02（非最终测试包）', flags)


class Browse(C.Structure):
    _fields_ = [('owner', W.HWND), ('root', C.c_void_p), ('display', W.LPWSTR),
                ('title', W.LPCWSTR), ('flags', W.UINT), ('callback', C.c_void_p),
                ('parameter', W.LPARAM), ('image', C.c_int)]


class OpenFile(C.Structure):
    _fields_ = [('size', W.DWORD), ('owner', W.HWND), ('instance', W.HINSTANCE),
        ('filter', W.LPCWSTR), ('custom', W.LPWSTR), ('max_custom', W.DWORD), ('filter_index', W.DWORD),
        ('file', W.LPWSTR), ('max_file', W.DWORD), ('file_title', W.LPWSTR), ('max_title', W.DWORD),
        ('initial', W.LPCWSTR), ('title', W.LPCWSTR), ('flags', W.DWORD), ('offset', W.WORD), ('extension_offset', W.WORD),
        ('default_extension', W.LPCWSTR), ('data', W.LPARAM), ('hook', C.c_void_p), ('template', W.LPCWSTR),
        ('reserved', C.c_void_p), ('reserved_count', W.DWORD), ('flags_ex', W.DWORD)]


def make_browse():
    display = C.create_unicode_buffer(32768)
    info = Browse(None, None, C.cast(display, W.LPWSTR),
                  '选择GPT备份目录；只读分析，不导入，不修改备份', 0x51, None, 0, 0)
    return info, display


def make_output():
    name = C.create_unicode_buffer('GPT-结构取证-T7-43.md', 32768)
    info = OpenFile()
    info.size = C.sizeof(info)
    info.filter = 'Markdown报告 (*.md)\0*.md\0\0'
    info.file = C.cast(name, W.LPWSTR)
    info.max_file = len(name)
    info.title = '另存到备份目录以外的新MD文件'
    info.flags = 0x80000 | 0x800 | 0x8
    info.default_extension = 'md'
    return info, name


def dialog_selfcheck():
    browse, display = make_browse()
    output, name = make_output()
    assert browse.display == display.value
    assert output.file == name.value
    assert output.size == C.sizeof(OpenFile)
    return dict(browse_constructed=True, save_dialog_constructed=True)


def choose_source():
    shell = C.WinDLL('shell32')
    ole = C.WinDLL('ole32')
    shell.SHBrowseForFolderW.argtypes = [C.POINTER(Browse)]
    shell.SHBrowseForFolderW.restype = C.c_void_p
    shell.SHGetPathFromIDListW.argtypes = [C.c_void_p, W.LPWSTR]
    shell.SHGetPathFromIDListW.restype = W.BOOL
    ole.CoTaskMemFree.argtypes = [C.c_void_p]
    info, display = make_browse()  # Own the buffer until the native call returns.
    selected = shell.SHBrowseForFolderW(C.byref(info))
    if not selected:
        return None
    try:
        value = C.create_unicode_buffer(32768)
        if not shell.SHGetPathFromIDListW(selected, value):
            raise EvidenceError('无法读取文件夹选择结果（Windows路径转换失败）。')
        return Path(value.value)
    finally:
        ole.CoTaskMemFree(selected)


def choose_output():
    dialog = C.WinDLL('comdlg32')
    dialog.GetSaveFileNameW.argtypes = [C.POINTER(OpenFile)]
    dialog.GetSaveFileNameW.restype = W.BOOL
    dialog.CommDlgExtendedError.restype = W.DWORD
    info, name = make_output()
    if dialog.GetSaveFileNameW(C.byref(info)):
        return Path(name.value)
    code = dialog.CommDlgExtendedError()
    if code:
        raise EvidenceError('无法打开报告保存框（Windows对话框错误 '+str(code)+'）。')
    return None


def run(console=False):
    parser = argparse.ArgumentParser(description='Read-only structure evidence; not an import tool.')
    parser.add_argument('--source')
    parser.add_argument('--output')
    parser.add_argument('--selfcheck', action='store_true')
    args = parser.parse_args()
    step = '参数检查'
    try:
        if args.selfcheck:
            result = json.dumps(dialog_selfcheck())
            print(result) if console else message('对话框结构自检通过，无需弹出选择框。')
            return 0
        if args.source:
            if not args.output:
                raise EvidenceError('使用--source时必须同时指定--output。')
            step = '只读结构分析'
            doc, data = generate(args.source)
            step = '保存报告'
            save(args.source, args.output, data)
            text = '报告保存成功：'+str(Path(args.output).absolute())
            print(text, flush=True) if console else message(text)
            return 0
        if console:
            raise EvidenceError('控制台模式需要--source和--output；图形操作请运行不带-cli的EXE。')
        C.WinDLL('ole32').CoInitialize(None)
        if message('仅用于T7-43结构取证，不是最终软件。\n\n选择GPT备份目录后进行有界只读分析，不修改备份、不导入仓库、不读取用户设置、不联网。\n\n是否开始选择目录？', 0x24) != 6:
            return 0
        step = '打开文件夹选择框'
        source = choose_source()
        if source is None:
            return 0
        step = '只读结构分析'
        doc, data = generate(source)
        if message('脱敏结构报告已生成。\n\n摘要的“取消”表示未执行正式导入。\n是否另存MD报告？保存后可自行审阅再决定是否提供给Codex。', 0x24) != 6:
            return 0
        step = '打开报告保存框'
        target = choose_output()
        if target is None:
            return 0
        step = '保存报告'
        save(source, target, data)
        message('报告保存成功：\n'+str(target)+'\n\n未自动上传或复制到剪贴板。')
        return 0
    except Exception as error:
        text = error_message(error, step)
        if console:
            print(text, file=sys.stderr, flush=True)
        else:
            message(text, 0x10)
        return 1


if __name__ == '__main__':
    raise SystemExit(run())
