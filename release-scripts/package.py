"""Freeze one source identity, assemble an isolated candidate, then make a clean ZIP."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

OUT = Path(__file__).resolve().parent
REPO = OUT.parents[1]
ROOT = REPO.parent
BUILD = OUT/'frozen-build'
DEST = OUT/'candidate-release/MultiChatArchive-Test-1.6.3-20261126'
ZIP = DEST.with_name(DEST.name+'-Win64.zip')
temporary = OUT/'build-temp'
temporary.mkdir(exist_ok=True)
os.environ.update(TEMP=str(temporary),TMP=str(temporary),MCA_CONFIG_HOME=str(OUT/'build-config'),
                  PYINSTALLER_CONFIG_DIR=str(OUT/'pyinstaller-config'))

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def write(path,value):
    with Path(path).open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2)

def sources():
    paths = list((REPO/'v2').glob('*.py'))
    for directory in ('v2/web','v2/vendor'):
        paths += [path for path in (REPO/directory).rglob('*') if path.is_file()]
    paths += [path for path in (REPO/'v2/packaging').iterdir() if path.is_file()
              and (path.suffix in ('.py','.txt','.spec','.md','.ico','.config'))]
    paths += [REPO/name for name in ('LICENSE','THIRD_PARTY_NOTICES.txt')]
    return {path.relative_to(REPO).as_posix():sha(path) for path in sorted(paths)}

stage = sys.argv[1]
if stage == 'snapshot':
    write(OUT/'regression-source.json',sources())
elif stage == 'build':
    snapshot = read(OUT/'regression-source.json')
    assert sources() == snapshot
    BUILD.mkdir(exist_ok=False)
    sys.path.append(str(REPO/'.venv/Lib/site-packages'))
    import PyInstaller.__main__
    write(BUILD/'build-runtime.json',dict(python=sys.version,dependencies={name:importlib.metadata.version(name)
        for name in ('pyinstaller','pywebview','pythonnet','clr_loader','cffi','bottle','proxy_tools','cryptography')}))
    PyInstaller.__main__.run([str(REPO/'v2/packaging/MultiChatArchive-Test.spec'),
        '--distpath',str(BUILD/'dist'),'--workpath',str(BUILD/'work')])
    assert sources() == snapshot
    write(BUILD/'source-at-build.json',snapshot)
elif stage == 'assemble':
    snapshot = read(BUILD/'source-at-build.json')
    assert sources() == snapshot and not DEST.exists()
    DEST.parent.mkdir(exist_ok=True)
    shutil.copytree(BUILD/'dist/MultiChatArchive-Test',DEST)
    for source,name in [('v2/packaging/MultiChatArchive.exe.config','MultiChatArchive-Test.exe.config'),
                        ('v2/packaging/README-Test.txt','使用说明.txt'),('v2/packaging/CHANGELOG-Test.txt','更新记录.txt'),
                        ('v2/packaging/REVIEW-STATUS-Test.txt','评审清单完成情况.txt'),('LICENSE','LICENSE')]:
        shutil.copy2(REPO/source,DEST/name)
    notices = (REPO/'THIRD_PARTY_NOTICES.txt').read_text(encoding='utf-8')
    notices = notices.replace('3.13.12',sys.version.split()[0])
    notices += '\ncryptography '+read(BUILD/'build-runtime.json')['dependencies']['cryptography']+': Apache-2.0 or BSD-3-Clause; bundled dependency licenses are retained.\n'
    (DEST/'THIRD_PARTY_NOTICES.txt').write_text(notices,encoding='utf-8')
    material = DEST/'诊断与维护说明'
    material.mkdir()
    shutil.copy2(REPO/'v2/packaging/诊断报告用户与AI说明-1.6.md',material/'诊断报告用户与AI说明-1.6.md')
    for name in ('规则维护与合成复现操作.md','T11-01基线与协议定稿-20261029.md'):
        content = (ROOT/'工作记录/共享资料/导入规则与兼容报告'/name).read_text(encoding='utf-8')
        (material/name).write_text('维护参考：旧开发阶段与源码链接是历史说明，使用当前1.6.3功能请先读本包使用说明。正式签发未就绪。\n\n'+content,encoding='utf-8')
    shutil.copytree(ROOT/'工作记录/共享资料/导入规则与兼容报告/协议v1',material/'协议v1合成散文件')
    for markdown in material.rglob('*.md'):
        content = markdown.read_text(encoding='utf-8')
        def reference(match):
            label,target = match.groups()
            if re.match(r'\w+://',target) or target.startswith('#') or (markdown.parent/target.split('#')[0]).exists():
                return match.group(0)
            return label+'（源码参考：`'+target+'`）'
        markdown.write_text(re.sub(r'\[([^\]]+)\]\(([^)]+)\)',reference,content),encoding='utf-8')
    (material/'README.txt').write_text('本目录是诊断使用说明与维护参考。协议散文件均为合成样例，不是现场报告、私钥或正式可安装规则包。软件操作以使用说明.txt为准。\n',encoding='utf-8')
    write(DEST/'测试版构建信息.json',dict(agent='Codex',model='具体型号未确认',reasoning='未确认',date='2026-11-26',
        conversation_version='v21',conversation_id='01a21333-acb6-7a21-ad76-374aae72ee85',version='1.6.3测试版',numeric_version='1.6.3-test',
        build_id='20261126-vault-launcher-163',basis_version='1.6.2-test',
        source_baseline_commit='3e23dcad48f6b0246ae172f24981d1d65078b155',working_tree_uncommitted=True,
        edition='1.6.3-test',test_build=True,private_archive_included=False,production_signing_ready=False,
        engine_version='1.0.0',rule_format=1,report_format=2,diagnostic_format=2,structure_scan_format=3,
        diagnostic_storage='vault/diagnostics/YYYY-MM',default_vault=None,shared_config='LOCALAPPDATA/MultiChatArchive',
        source_sha256=snapshot,runtime=read(BUILD/'build-runtime.json')))
    (DEST/'构建来源说明.txt').write_text('原Git引用和索引仍在开发基线，本包使用 1.6.2 归档基线及 T7-47 最终冻结输入。source_sha256逐项绑定本版实际构建输入；交付文件SHA256.json逐项绑定实际文件（不自列）。本包不含私人归档、设置、原件或私钥，正式签发未就绪。\n',encoding='utf-8')
    actual = {path.relative_to(DEST).as_posix():sha(path) for path in DEST.rglob('*') if path.is_file()}
    write(DEST/'交付文件SHA256.json',dict(description='Actual files, excluding this manifest itself',files=actual))
    manifest = {path.relative_to(DEST).as_posix():sha(path) for path in DEST.rglob('*') if path.is_file()}
    write(BUILD/'distribution-manifest.json',manifest)
    print(json.dumps(dict(source_files=len(snapshot),static_files=len(manifest))))
elif stage == 'zip':
    manifest = read(BUILD/'distribution-manifest.json')
    assert not ZIP.exists() and sources()==read(BUILD/'source-at-build.json')
    assert all(sha(DEST/name)==digest for name,digest in manifest.items())
    with zipfile.ZipFile(ZIP,'x',zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(manifest):
            archive.write(DEST/name,DEST.name+'/'+name)
    with zipfile.ZipFile(ZIP) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist())=={DEST.name+'/'+name for name in manifest}
        assert all(hashlib.sha256(archive.read(DEST.name+'/'+name)).hexdigest()==digest for name,digest in manifest.items())
        assert not any(Path(name).name in ('data.json','settings.json','test-config.json','test-settings.json','test-public.bin') for name in archive.namelist())
    write(BUILD/'delivery-report.json',dict(ok=True,zip_sha256=sha(ZIP),static_files=len(manifest),source_files=len(sources())))
    ZIP.with_suffix('.zip.sha256').write_text(sha(ZIP)+'  '+ZIP.name+'\n',encoding='utf-8')
    print(json.dumps(dict(ok=True,zip_sha256=sha(ZIP),static_files=len(manifest))))
else:
    raise ValueError('Unknown package stage')
