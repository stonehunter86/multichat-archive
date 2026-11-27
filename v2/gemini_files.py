"""Offline Gemini file matching. Original bytes remain unchanged; ambiguous matches stay unresolved."""
import base64
import hashlib
import io
import re
import stat
import zipfile
import xml.etree.ElementTree as ET

import gemini_import as gi

EXT={'.png':'png','.jpg':'jpeg','.jpeg':'jpeg','.gif':'gif','.webp':'webp','.mp4':'mp4','.3gp':'mp4',
     '.kml':'kml','.kmz':'kmz','.xlsx':'xlsx','.docx':'docx','.pdf':'pdf'}
MIME={'png':'image/png','jpeg':'image/jpeg','gif':'image/gif','webp':'image/webp','mp4':'video/mp4',
      'kml':'application/vnd.google-earth.kml+xml','kmz':'application/vnd.google-earth.kmz',
      'xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','pdf':'application/pdf','unknown':'application/octet-stream'}
SUFFIX={'jpeg':'.jpg',**{v:'.'+v for v in MIME if v not in ('jpeg','unknown')},'unknown':'.bin'}

def identify(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):return 'png'
    if data.startswith(b'\xff\xd8\xff'):return 'jpeg'
    if data.startswith((b'GIF87a',b'GIF89a')):return 'gif'
    if data.startswith(b'RIFF') and data[8:12]==b'WEBP':return 'webp'
    if data.startswith(b'%PDF-'):return 'pdf'
    if len(data)>=16 and data[4:8]==b'ftyp':return 'mp4'
    if data.startswith(b'PK'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                infos=archive.infolist();gi.check(len(infos)<=256,'archive member limit')
                names=set();total=0
                for info in infos:
                    gi.check(all(p for p in info.filename.rstrip('/').split('/')),'empty archive path component')
                    parts=info.filename.replace('\\','/').split('/')
                    gi.check(not info.filename.startswith(('/', '\\')) and all(p not in ('.','..') and ':' not in p for p in parts),'unsafe archive member')
                    gi.check(not info.flag_bits&1 and not stat.S_ISLNK(info.external_attr>>16),'linked or encrypted archive member')
                    gi.check(info.filename.casefold() not in names,'duplicate archive member');names.add(info.filename.casefold())
                    total+=info.file_size
                    gi.check(total<=gi.MAX_FILE and info.file_size<=gi.MAX_FILE and info.file_size<=max(1,info.compress_size)*200,'archive resource limit')
                    if not info.is_dir():
                        size=0
                        with archive.open(info) as stream:
                            while block:=stream.read(65536):
                                size+=len(block);gi.check(size<=info.file_size and size<=gi.MAX_FILE,'archive resource limit')
                        gi.check(size==info.file_size,'archive size mismatch')
                if '[content_types].xml' in names and 'word/document.xml' in names:return 'docx'
                if '[content_types].xml' in names and 'xl/workbook.xml' in names:return 'xlsx'
                if any(n.endswith('.kml') for n in names):return 'kmz'
        except (zipfile.BadZipFile,RuntimeError,NotImplementedError):gi.fail('invalid attachment archive','ZIP_INVALID')
    if data.lstrip().startswith(b'<'):
        if len(data)>1024*1024:return 'unknown'
        if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():return 'unknown'
        try:
            root=ET.fromstring(data)
            if root.tag in ('kml','{http://www.opengis.net/kml/2.2}kml'):return 'kml'
        except ET.ParseError:pass
    return 'unknown'

def body(name):
    for extension in sorted(EXT,key=len,reverse=True):
        if name.lower().endswith(extension):return name[:-len(extension)],EXT[extension]
    return name,None

def compatible(wanted,actual):
    images={'png','jpeg','gif','webp'}
    return wanted==actual or wanted in images and actual in images

def capture(path,fingerprint):
    files={}
    for name,(_,digest) in fingerprint.items():
        if name==path.name or digest is None or name.endswith('/'):continue
        data=gi.read(path.parent/name,gi.MAX_FILE)
        if hashlib.sha256(data).hexdigest()!=digest:gi.fail('source changed','SOURCE_CHANGED')
        files[name]=dict(data=data,format=identify(data))
    return files

def match(rows,files):
    references=sorted({ref for row in rows for ref in gi.refs(row)})
    result={};reserved={};domains={}
    for ref in references:
        if ref in files:
            result[ref]=dict(status='resolved',entity=ref,method='exact');reserved[ref]=ref
    for ref in references:
        if ref in result:continue
        subject,wanted=body(ref)
        similar=[name for name in files if body(name)[0]==subject or re.fullmatch(re.escape(subject)+r'\([1-9]\d{0,3}\)',body(name)[0])]
        domain=[name for name in similar if wanted and compatible(wanted,files[name]['format']) and name not in reserved]
        if not domain:result[ref]=dict(status='ambiguous' if any(wanted and compatible(wanted,files[n]['format']) for n in similar) else 'unsupported' if similar else 'missing',candidates=sorted(similar))
        else:domains[ref]=set(domain)
    while domains:
        singles={ref:next(iter(names)) for ref,names in domains.items() if len(names)==1}
        forced={ref:name for ref,name in singles.items() if list(singles.values()).count(name)==1}
        if not forced:break
        for ref,name in forced.items():
            result[ref]=dict(status='resolved',entity=name,method='subject_format');reserved[name]=ref;domains.pop(ref)
        for ref in list(domains):
            domains[ref]-=set(forced.values())
            if not domains[ref]:result[ref]=dict(status='ambiguous',candidates=[]);domains.pop(ref)
    result.update({ref:dict(status='ambiguous',candidates=sorted(names)) for ref,names in domains.items()})
    orphans=sorted(set(files)-{r['entity'] for r in result.values() if r['status']=='resolved'})
    return result,orphans

def saved_name(account_id,activity_id,ref,digest,kind):
    return 'gemini-'+gi.digest([account_id,activity_id,ref])[:24]+'-'+digest[:24]+SUFFIX[kind]

def saved_name_from_digest(digest,kind):
    return 'gemini-'+digest[:24]+SUFFIX[kind]

def apply(account,account_id,batch):
    mapping=batch.file_matches
    account['sources'][batch.source_hash]['orphan_files']=batch.orphan_files
    newly_encoded=0
    for rid,relation in account['attachments'].items():
        match=mapping.get(relation['reference'])
        if match is None:continue # Old references absent in this input retain their original resolution.
        if match['status']!='resolved':
            if relation['status']!='resolved':relation.update(status=match['status'],candidates=match.get('candidates',[]))
            continue
        entity=match['entity'];file=batch.files[entity];data=file['data'];digest=hashlib.sha256(data).hexdigest()
        previous=relation.get('resolution')
        if previous is not None and previous['sha256']!=digest:gi.fail('conflicting bytes for attachment reference','AMBIGUOUS_FORMAT')
        labels=[]
        for version in account['activities'][relation['activity_id']]['versions']:
            labels.extend(item['name'] for item in version['raw_record'].get('subtitles',[]) if item.get('url')==relation['reference'])
        relation.pop('candidates',None)
        if previous is None:
            newly_encoded+=len(data)
            if newly_encoded>gi.MAX_ASSETS:gi.fail('attachment relationship byte limit','RESOURCE_LIMIT')
            relation.update(status='resolved',resolution=dict(entity=entity,display_name=labels[0] if labels else relation['reference'],
                format=file['format'],mime=MIME[file['format']],sha256=digest,bytes=len(data),data_b64=base64.b64encode(data).decode('ascii'),
                method=match['method'],source_sha256=batch.source_hash,
                saved=saved_name(account_id,relation['activity_id'],relation['reference'],digest,file['format'])))
    batch.asset_writes={r['resolution']['saved']:decode(r['resolution']) for r in account['attachments'].values() if r['status']=='resolved'}

def decode(resolution):
    gi.check(type(resolution) is dict and set(resolution)=={'entity','display_name','format','mime','sha256','bytes','data_b64','method','source_sha256','saved'},'invalid file resolution')
    gi.reference(resolution['entity']);gi.reference(resolution['saved'])
    gi.check(type(resolution['display_name']) is str and resolution['format'] in MIME and resolution['mime']==MIME[resolution['format']])
    gi.check(resolution['method'] in ('exact','subject_format') and type(resolution['data_b64']) is str and len(resolution['data_b64'])<=((gi.MAX_FILE+2)//3)*4)
    try:data=base64.b64decode(resolution['data_b64'],validate=True)
    except ValueError:gi.fail('invalid encoded attachment')
    gi.check(type(resolution['bytes']) is int and len(data)==resolution['bytes'] and len(data)<=gi.MAX_FILE)
    gi.check(hashlib.sha256(data).hexdigest()==resolution['sha256'],'attachment digest mismatch')
    return data

def validate(relation,account_id,sources):
    base={'activity_id','reference','role','status'}
    gi.check(type(relation) is dict and base<=set(relation)<=base|{'resolution','candidates'})
    gi.check(relation['status'] in ('unresolved','resolved','missing','ambiguous','unsupported'))
    if relation['status']=='resolved':
        res=relation.get('resolution');decode(res)
        gi.check(res['source_sha256'] in sources)
        gi.check(res['saved']==saved_name(account_id,relation['activity_id'],relation['reference'],res['sha256'],res['format']))
        gi.check('candidates' not in relation)
    else:
        gi.check('resolution' not in relation)
        if 'candidates' in relation:
            gi.check(type(relation['candidates']) is list and len(relation['candidates'])<=gi.MAX_ENTRIES)
            for name in relation['candidates']:gi.reference(name)

def block(relation_id,relation):
    res=relation.get('resolution')
    name=(body(res['display_name'])[0] if body(res['display_name'])[1] else res['display_name'])+SUFFIX[res['format']] if res else relation['reference']
    value=dict(t='file',asset_id=relation_id,name=name,
               gemini_reference=dict(relation_id=relation_id,status=relation['status']))
    if res:value.update(data_b64=res['data_b64'],saved=res['saved'])
    return value
