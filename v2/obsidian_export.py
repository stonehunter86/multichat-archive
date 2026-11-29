"""Portable, independent Markdown snapshots. Standard library only; no archive mutations."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import core


def component(value, limit=45):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f#^\[\]%]', '', str(value or ''))
    text = re.sub(r'\s+', ' ', text).strip(' .')[:limit].rstrip(' .') or 'untitled'
    if re.fullmatch(r'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?', text):
        text = '_' + text
    return text


def link(label, path):
    label = str(label).replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]').replace('\n', ' ')
    return '[' + label + '](' + quote(str(path).replace('\\', '/'), safe='/') + ')'


def _outside_code(text, transform):
    """Protect fenced and inline code (including multiline spans) before display cleanup."""
    text = str(text or '')
    prefix = '\x00mca-code-'
    while prefix in text:
        prefix += '_'
    tokens, chunks, prose, block = {}, [], [], []
    fence = None

    def hide(value):
        key = prefix + str(len(tokens)) + '\x00'
        tokens[key] = value
        return key

    def flush():
        if prose:
            chunks.append(re.sub(r'(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)',
                                 lambda m: hide(m.group(0)), ''.join(prose)))
            prose.clear()

    for line in text.splitlines(keepends=True):
        opening = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            block.append(line)
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                value = ''.join(block)
                suffix = '\n' if value.endswith('\n') else ''
                chunks.append(hide(value[:-1] if suffix else value) + suffix)
                block.clear()
                fence = None
        elif opening:
            flush()
            fence = opening.group(1)
            block.append(line)
        else:
            prose.append(line)
    flush()
    if block:
        chunks.append(hide(''.join(block)))
    cleaned = transform(''.join(chunks))
    for key, value in tokens.items():
        cleaned = cleaned.replace(key, value)
    return cleaned


def readable(text):
    return _outside_code(text, _readable_prose)


def _local_image_links(text, images):
    """Rewrite exact Markdown destinations, retaining titles and code examples."""
    def prose(value):
        refs = {}
        for match in re.finditer(r'^ {0,3}\[([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|([^\s]+))', value, re.M):
            url = match.group(2) or match.group(3)
            if url in images:
                refs[' '.join(match.group(1).split()).casefold()] = images[url]
        # Inline local references before joining messages: Markdown reference labels
        # otherwise share a document-wide scope and could select another image.
        def reference(match):
            key = ' '.join((match.group(3) or match.group(2)).split()).casefold()
            return match.group(1) + '(' + refs[key] + ')' if key in refs else match.group(0)
        value = re.sub(r'(!?\[([^\]\n]+)\])\[([^\]\n]*)\]', reference, value)
        for url, target in images.items():
            # Markdown destinations may wrap an URL in <> or escape parentheses.
            variants = {url, url.replace('(', r'\(').replace(')', r'\)')}
            for original in sorted(variants, key=len, reverse=True):
                dest = re.escape(original)
                value = re.sub(r'(\]\(\s*<?)' + dest + r'(?=>?(?:\s+[\'\"]|\s*\)))',
                               lambda m: m.group(1) + target, value)
                value = re.sub(r'(^ {0,3}\[[^\]\n]+\]:[ \t]*<?)' + dest + r'(?=>?(?:[ \t]|$))',
                               lambda m: m.group(1) + target, value, flags=re.M)
        return value
    return _outside_code(text, prose) if images else text


def _readable_prose(text):
    """Clean only reviewed GPT wrappers outside code; retain unknown structures literally."""
    def mark(match):
        parts = match.group(1).split('\ue202')
        kind = parts[0]
        if kind in ('url', 'link', 'link_title'):
            url = next((p for p in parts[1:] if re.match(r'https?://', p)), '')
            label = ' '.join(p for p in parts[1:] if p != url) or url
            return ('[' + label.replace(']', '\\]') + '](' + quote(url, safe=':/?&=%#@+,;~').replace('(', '%28').replace(')', '%29') + ')' if url else label)
        if kind == 'entity':
            try:
                entity = json.loads(parts[1])
            except (IndexError, ValueError):
                return match.group(0)
            if isinstance(entity, list) and len(entity) >= 2 and isinstance(entity[1], str):
                return entity[1]
            return match.group(0)
        if kind in ('cite', 'citation', 'filecite'):
            return ''
        return match.group(0)

    out, fence, directive = [], None, None
    lines = str(text or '').splitlines(keepends=True)
    protected, active_fence = [], None
    for line in lines:
        match = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        protected.append(bool(active_fence or match))
        if active_fence:
            if re.fullmatch(r' {0,3}' + re.escape(active_fence[0]) + '{' + str(len(active_fence)) + r',}\s*', line):
                active_fence = None
        elif match:
            active_fence = match.group(1)
    for position, line in enumerate(lines):
        f = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            out.append(line)
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        if f:
            fence = f.group(1)
            out.append(line)
            continue
        opening = re.fullmatch(r'\s*:::(writing|contextList)\s*(\{[^\n]*\})?\s*', line)
        if opening and not directive:
            # Convert only a matched known directive; unknown/nested/unclosed syntax stays literal.
            closing = None
            for later in range(position + 1, len(lines)):
                if protected[later]:
                    continue
                if re.fullmatch(r'\s*:::\s*', lines[later]):
                    closing = later
                    break
                if re.match(r'\s*:::', lines[later]):
                    break
            if closing is None:
                out.append(line)
                continue
            directive = opening.group(1)
            subject = re.search(r'subject="([^"]*)"', opening.group(2) or '')
            out.append(('**主题：' + subject.group(1) + '**\n') if subject else '\n')
            continue
        if directive and re.fullmatch(r'\s*:::\s*', line):
            directive = None
            out.append('\n')
            continue
        if directive == 'contextList':
            metadata = re.fullmatch(r'\s*【(\{[^\n]*\})】\s*', line)
            if metadata:
                try:
                    payload = json.loads(metadata.group(1))
                except ValueError:
                    payload = None
                if isinstance(payload, dict) and set(payload) == {'image_fetch'}:
                    continue
        # Inline code spans also remain literal.
        spans = re.split(r'(`+[^`]*`+)', line)
        for i in range(0, len(spans), 2):
            spans[i] = re.sub('\ue200([^\ue200\ue201]*)\ue201', mark, spans[i])
            spans[i] = spans[i].replace('\ue203', '').replace('\ue204', '')
        out.append(''.join(spans))
    return ''.join(out)


def codeblock(text):
    fence = '`' * max(3, max((len(x) + 1 for x in re.findall(r'`+', text)), default=3))
    return fence + '\n' + text + '\n' + fence


def _names(rows, limit=24):
    """Deterministic readable allocation, including natural numbered-name collisions."""
    bases = {key: component(label, limit) for key, label in rows}
    reserved = {v.casefold() for v in bases.values()}
    groups = {}
    for key, base in bases.items():
        groups.setdefault(base.casefold(), []).append(key)
    for keys in groups.values():
        if len(keys) < 2:
            continue
        for number, key in enumerate(sorted(keys), 1):
            base = bases[key]
            while True:
                value = base + '-重名' + str(number).zfill(2)
                if value.casefold() not in reserved:
                    break
                number += 1
            reserved.add(value.casefold())
            bases[key] = value
    return bases


def _account_folders(library):
    import catalog
    if not catalog.registry(library):
        return {}
    rows = [(a['source'], a['id'], a['label']) for a in library.catalog['accounts']]
    rows += [(r.get('source') or 'claude', '', '未标记账号') for r in
             list(library) + library.catalog['projects'] + library.catalog['memories'] if not r.get('account_id')]
    result = {}
    for source in sorted({r[0] for r in rows}):
        names = _names({aid: label for src, aid, label in rows if src == source}.items())
        platform = core.SOURCE_LABEL_MD.get(source, component(source))
        for aid, name in names.items():
            result[(source, aid)] = Path(platform) / name
    return result


def _prefixes(library, flat=False):
    """Readable names; allocate short suffixes only to colliding platform/month names."""
    rows, groups, reserved = {}, {}, set()
    accounts = _account_folders(library)
    for conv in library:
        ident = core.conversation_id(conv)
        if ident in rows:
            raise core.BackupValidationError('Duplicate conversation identity in export')
        source = conv.get('source') or 'claude'
        platform = core.SOURCE_LABEL_MD.get(source, component(source) + '-' + hashlib.sha256(source.encode()).hexdigest()[:8])
        date = core.calendar_date(conv) or 'unknown-date'
        folder = Path(platform) / (date[:7] if date != 'unknown-date' else 'unknown')
        if accounts:
            folder = accounts[(source, conv.get('account_id') or '')] / '对话' / (date[:7] if date != 'unknown-date' else 'unknown')
        if flat:
            folder = Path('.')
        base = date + '-' + component(conv.get('name'))
        key = (str(folder).casefold(), base.casefold())
        rows[ident] = (folder, base)
        groups.setdefault(key, []).append(ident)
        reserved.add(key)
    for key, identities in sorted(groups.items()):
        if len(identities) < 2:
            continue
        number = 1
        for ident in sorted(identities):
            folder, base = rows[ident]
            while True:
                prefix = base + '-重名' + str(number).zfill(2)
                number += 1
                candidate = (str(folder).casefold(), prefix.casefold())
                if candidate not in reserved:
                    reserved.add(candidate)
                    rows[ident] = (folder, prefix)
                    break
    return rows


def _attachment_layout(prefix, attachments):
    width = max(2, len(str(len(attachments))))
    convname = prefix + '-' + '0' * width + '-对话.md'
    att_prefix = prefix if len(prefix) <= 30 else (prefix[:20].rstrip(' .-') + '-' + hashlib.sha256(prefix.encode('utf-8')).hexdigest()[:8])
    notes, originals = [], []
    for num, (name, content) in enumerate(attachments, 1):
        seq = str(num).zfill(width)
        notes.append(prefix + '-' + seq + '-附件-' + component(name, 30) + '.md')
        originals.append(Path('_files') / ('附件-' + att_prefix + '-' + seq + '-' + component(name, 40))
                         if content is not None else None)
    return convname, notes, originals


def plan(library, keep_thinking=True, flat=False, locations=None):
    """Build all paths and text before any write; filename-only references are explicit notes."""
    files, index, conversation_paths = {}, [], {}
    counts = {'conversations': 0, 'attachment_notes': 0, 'attachments': 0}
    prefixes = _prefixes(library, flat=flat)
    account_dirs = _account_folders(library) if locations is not None and not flat else {}
    account_labels = {(a['source'], a['id']): a['label']
                      for a in getattr(library, 'catalog', {}).get('accounts', [])}
    occupied = set()
    ordered = sorted(library, key=lambda c: (core.creation_time(c), core.conversation_id(c)), reverse=True)
    for conv in ordered:
        ident = core.conversation_id(conv)
        source = conv.get('source') or 'claude'
        platform = core.SOURCE_LABEL_MD.get(source, component(source) + '-' + hashlib.sha256(source.encode()).hexdigest()[:8])
        folder, base = prefixes[ident]
        if locations is not None:
            key = (source, conv.get('account_id') or '')
            locations[key] = Path('.') if flat else account_dirs.get(key, Path(platform))
        attachments, bodies, reference_notes, attachment_states = [], [], {}, {}
        messages=list(conv.get('messages') or [])
        if source=='gemini' and conv.get('gemini',{}).get('unassigned_files'):
            messages.append(dict(sender='unassigned',blocks=conv['gemini']['unassigned_files']))
        for msg in messages:
            parts, image_links, ambiguous = [], {}, set()
            for block in msg.get('blocks') or []:
                kind = block.get('t')
                text = str(block.get('text') or '')
                if source == 'gpt':
                    text = readable(text)
                if kind == 'text':
                    if source=='gemini':
                        import gemini_html
                        text=block['gemini_html']['markdown'] if block.get('gemini_html') else gemini_html.escape(text)
                    parts.append(text)
                elif kind == 'thinking' and keep_thinking:
                    parts.append('<details><summary>Thinking</summary>\n\n' + text + '\n\n</details>')
                elif kind == 'tool':
                    parts.append('> 🔧 ' + str(block.get('name') or ''))
                elif kind in ('created_file', 'artifact'):
                    name = str(block.get('path') or 'artifact.txt').replace('\\', '/').split('/')[-1]
                    content = (str(block.get('file_text') or '') if kind == 'created_file'
                               else json.dumps(block.get('input'), ensure_ascii=False, indent=2))
                    attachments.append((name, content))
                    parts.append(('attachment', len(attachments)))
                elif kind == 'file':
                    import grok_import
                    name = str(block.get('name') or 'file.bin')
                    had_saved = bool(block.get('saved') and block.get('sha256'))
                    try:
                        content = grok_import.file_bytes(block, getattr(library, 'attachments_dir', None))
                        if content is None and had_saved:
                            attachment_states[len(attachments) + 1] = 'missing_external'
                    except core.BackupValidationError:
                        content = None
                        attachment_states[len(attachments) + 1] = 'corrupted'
                        counts['corrupted_attachments'] = counts.get('corrupted_attachments', 0) + 1
                    attachments.append((name, content))
                    if isinstance(block.get('claude_reference'),dict):
                        reference_notes[len(attachments)]={k:block['claude_reference'][k] for k in ('type','file_uuid','title') if k in block['claude_reference']}
                    parts.append(('attachment', len(attachments)))
                    url = block.get('source_url')
                    if content is not None and Path(name).suffix.lower() in {'.png','.jpg','.jpeg','.gif','.bmp','.svg','.webp'} and isinstance(url,str) and url:
                        if url in image_links and attachments[image_links[url]-1][1] != content:
                            ambiguous.add(url)
                        image_links[url] = len(attachments)
            for name in msg.get('atts') or []:
                attachments.append((str(name), None))
                parts.append(('attachment', len(attachments)))
            if source == 'grok':
                import grok_import
                refs = grok_import.reference_lines(msg)
                if refs:
                    parts.append('### 搜索引用\n\n' + '\n'.join(refs))
            if source=='gemini':
                state=msg.get('gemini',{}).get('reply_state')
                note={'not_exported':'回复未包含在导出数据中。','no_visible_content':'回复内容块没有可见正文。','media_only':'回复仅含媒体或媒体引用，原件状态见附件。'}.get(state)
                if note:parts.append('> '+note)
            bodies.append((msg.get('sender'), parts, {u:n for u,n in image_links.items() if u not in ambiguous}))
        prefix, attempt = base, 0
        while True:
            convname, notes, originals = _attachment_layout(prefix, attachments)
            paths = [folder / convname] + [folder / n for n in notes] + [folder / n for n in originals if n is not None]
            keys = {str(p).casefold() for p in paths}
            if len(keys) == len(paths) and not keys.intersection(occupied):
                occupied.update(keys)
                break
            attempt += 1
            prefix = base + '-重名' + str(attempt).zfill(2)
        for num, (name, content) in enumerate(attachments, 1):
            note = notes[num - 1]
            safe_name=__import__('gemini_html').escape(name.replace('\n',' ')) if source=='gemini' else name.replace('\n',' ')
            body = '# 附件：' + safe_name + '\n\n' + link('返回对话', convname) + '\n\n'
            if content is None:
                att_state = attachment_states.get(num)
                if att_state == 'corrupted':
                    body += '本地附件原件校验失败（文件已损坏），未写入本次导出。可重新导入原备份以尝试修复。\n'
                elif att_state == 'missing_external':
                    body += '本地外置附件原件已缺失（库内曾有记录），未写入本次导出。可重新导入原备份以补全。\n'
                else:
                    body += ('未找到与此引用对应的本地原件；引用信息已保留。\n' if num in reference_notes else '原件未包含在此对话备份中，仅保留文件名引用。\n')
            else:
                raw = originals[num - 1]
                files[folder / raw] = content
                counts['attachments'] += 1
                body += link('打开附件原件', raw) + '\n\n'
                if not isinstance(content, bytes):
                    body += codeblock(content) + '\n'
            if num in reference_notes:
                body += '\n## 原始引用\n\n'+codeblock(json.dumps(reference_notes[num],ensure_ascii=False,indent=2))+'\n'
            files[folder / note] = body
        metadata = {k: conv.get(k) or '' for k in ('name', 'uuid', 'created_at', 'updated_at')}
        metadata['source'] = source
        metadata['title'] = conv.get('name') or ''
        metadata['id'] = ident
        if getattr(library, 'catalog', {}) or flat:
            metadata['account_id'] = conv.get('account_id') or ''
        if flat:
            metadata['account_label'] = account_labels.get((source, conv.get('account_id') or ''),
                                                          conv.get('account_id') or '未标记账号')
        heading=str(conv.get('name') or 'Untitled').replace('\n',' ')
        if source=='gemini':heading=__import__('gemini_html').escape(heading)
        def metadata_value(value):
            encoded=json.dumps(value,ensure_ascii=False)
            return encoded.replace('<',chr(92)+'u003c').replace('>',chr(92)+'u003e').replace('&',chr(92)+'u0026') if source=='gemini' else encoded
        lines = ['---'] + [k + ': ' + metadata_value(v) for k, v in metadata.items()] + ['---', '', '# ' + heading, '']
        for sender, parts, image_links in bodies:
            lines.extend(['## 发送者未确定的附件' if sender=='unassigned' else '## Me' if sender == 'human' else '## ' + platform, ''])
            for part in parts:
                if isinstance(part, str):
                    part = _local_image_links(part, {url:quote(str(originals[num-1]).replace('\\','/'),safe='/')
                                                     for url,num in image_links.items() if originals[num-1] is not None})
                lines.extend([link('附件 ' + str(part[1]), notes[part[1] - 1]) if isinstance(part, tuple) else part, ''])
        if notes:
            lines.extend(['## 附件目录', ''] + ['- ' + link(str(i + 1) + ' · ' + (__import__('gemini_html').escape(attachments[i][0]) if source=='gemini' else attachments[i][0]), n) for i, n in enumerate(notes)] + [''])
        files[folder / convname] = '\n'.join(lines)
        conversation_paths[ident] = folder / convname
        index.append('- ' + link(heading if source=='gemini' else str(conv.get('name') or 'Untitled'), folder / convname))
        counts['conversations'] += 1
        counts['attachment_notes'] += len(notes)
    files[Path('README.md')] = '# 对话归档\n\n可将此目录作为 Obsidian 仓库打开，或复制到已有仓库。文件列表选择按名称升序。\n\n平台/月份目录中，对话和附件说明页使用共同前缀；_files 保存备份中实际包含的附件。仅文件名引用会明确标记原件缺失。\n\n' + f"对话：{counts['conversations']}；附件说明页：{counts['attachment_notes']}；可还原附件：{counts['attachments']}。\n\n" + '\n'.join(index) + '\n'
    if flat:
        files[Path('README.md')] = '# 跨库筛选对话导出\n\n本批次仅包含勾选对话；各篇对话MD集中在此文件夹，来源平台与账号保留在文件头部。附件说明页与对话相邻，原件在_files中，缺失或损坏原件如实标记。\n\n' + '\n'.join(index) + '\n'
    counts['md'] = counts['conversations'] + counts['attachment_notes']
    if getattr(library, 'catalog', {}) and not flat:
        extra_counts = _catalog_plan(library, files, conversation_paths, locations=locations)
        counts.update(extra_counts)
        counts['md'] += sum(extra_counts.values())
        files[Path('README.md')] += '\n## 项目与记忆\n\n' + '\n'.join('- ' + link(str(p), p)
            for p in sorted(files, key=str) if p not in conversation_paths.values() and p.name in ('项目说明.md', '记忆索引.md')) + '\n'
    return files, counts


def _catalog_plan(library, files, conversation_paths, locations=None):
    import catalog
    info = catalog.overview(library)
    accounts = _account_folders(library)
    counts = dict(projects=0, documents=0, memories=0, indexes=0)
    project_paths = {}
    for source, aid in accounts:
        ps = [p for p in info['projects'] if (p['source'], p['account_id']) == (source, aid)]
        if ps and locations is not None:
            locations[(source, aid)] = accounts[(source, aid)]
        names = _names([(p['id'], p['name']) for p in ps])
        for p in ps:
            folder = accounts[(source, aid)] / '项目' / names[p['id']]
            project_paths[p['id']] = folder
            body = '# ' + p['name'].replace('\n', ' ') + '\n\n'
            body += '账号：' + (catalog.account(library, aid)['label'] if aid else '未标记账号') + '\n\n'
            body += '创建：' + p['created_at'] + '\n\n更新：' + p['updated_at'] + '\n\n'
            body += '## 说明\n\n' + (p['description'] or '（空）') + '\n\n## 项目指令\n\n' + (p['prompt_template'] or '（空）') + '\n\n'
            dn = _names([(d['uuid'], d['filename']) for d in p['docs']], 32)
            for d in p['docs']:
                path = folder / '知识库' / (dn[d['uuid']] + '.md')
                files[path] = '# ' + d['filename'].replace('\n', ' ') + '\n\n备份中的文档文字。\n\n' + d['content'] + '\n'
                body += '- ' + link(d['filename'], Path('知识库') / path.name) + '\n'
                counts['documents'] += 1
            body += '\n' + link('项目对话', '对话索引.md') + '\n\n' + link('项目记忆', '记忆索引.md') + '\n'
            files[folder / '项目说明.md'] = body
            selected = [c for c in library if catalog.project_for(library, c) == p['id']]
            files[folder / '对话索引.md'] = '# 项目对话\n\n' + '\n'.join('- ' + link(c.get('name') or 'Untitled',
                Path(os.path.relpath(conversation_paths[core.conversation_id(c)], folder))) for c in selected) + '\n'
            counts['projects'] += 1
            counts['indexes'] += 1
    memory_paths = {}
    groups = {}
    for m in info['memories']:
        root = accounts[(m['source'], m['account_id'])] / '记忆'
        if m['scope'] == 'global':
            folder = root / '全局记忆'
        else:
            matching = project_paths.get(m['project_id'])
            if matching:
                folder = root / '项目记忆' / matching.name
            else:
                # Explicitly isolated unmatched records, without inventing a project.
                folder = root / '未匹配项目' / component(m['project_uuid'], 24)
        groups.setdefault(folder, []).append(m)
    for folder, rows in groups.items():
        names = _names([(m['id'], m['path'].replace('/', ' - ').strip(' -')) for m in rows], 36)
        for m in rows:
            path = folder / (names[m['id']] + '.md')
            files[path] = '# ' + m['path'].replace('\n', ' ') + '\n\n更新时间：' + m['updated_at'] + '\n\n' + m['content'] + '\n'
            memory_paths[m['id']] = path
            counts['memories'] += 1
    for pid, folder in project_paths.items():
        rows = [m for m in info['memories'] if m['project_id'] == pid]
        files[folder / '记忆索引.md'] = '# 项目记忆\n\n' + ('\n'.join('- ' + link(m['path'],
            Path(os.path.relpath(memory_paths[m['id']], folder))) for m in rows) if rows else '本批备份未提供。') + '\n'
        counts['indexes'] += 1
    for source, aid in accounts:
        rows = [m for m in info['memories'] if (m['source'], m['account_id']) == (source, aid)]
        if rows:
            if locations is not None:
                locations[(source, aid)] = accounts[(source, aid)]
            folder = accounts[(source, aid)] / '记忆'
            files[folder / '记忆索引.md'] = '# 记忆\n\n' + '\n'.join('- ' + link(m['path'],
                Path(os.path.relpath(memory_paths[m['id']], folder))) for m in rows) + '\n'
            counts['indexes'] += 1
    return counts


def _windows_volume_fs(path):
    """Return uppercase filesystem name (e.g. 'NTFS', 'EXFAT', 'FAT32') or ''."""
    try:
        import ctypes
        drive = Path(path).resolve().drive
        if not drive:
            return ''
        root = drive + '\\'
        buf = ctypes.create_unicode_buffer(64)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            root, None, 0, None, None, None, buf, len(buf))
        return buf.value.upper() if ok else ''
    except Exception:
        return ''


def export_library(library, destination, keep_thinking=True, flat=False, locations=None):
    files, counts = plan(library, keep_thinking, flat=flat, locations=locations)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError('Export destination already exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete directory; failures leave only the old snapshots intact.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix='.mca-export-') as temp:
        if os.name == 'nt':
            # Python's private temp-directory ACL survives rename on NTFS. Restore inheritance
            # from the user's selected export parent before creating any output files; non-NTFS
            # volumes (FAT32/exFAT) have no Windows ACLs and may ignore icacls failure.
            icacls = Path(os.environ['SystemRoot']) / 'System32' / 'icacls.exe'
            result = subprocess.run([str(icacls), str(temp), '/reset', '/Q'],
                                    capture_output=True, timeout=30,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                fs = _windows_volume_fs(temp)
                if not fs or fs == 'NTFS':
                    raise OSError('Cannot inherit export-folder permissions')
        stage = Path(temp) / 'snapshot'
        stage.mkdir()
        for relative, text in files.items():
            path = stage / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                path.write_bytes(text)
            else:
                path.write_text(text, encoding='utf-8')
        if destination.exists():
            raise FileExistsError('Export destination already exists')
        os.rename(stage, destination)
    return counts


def export_snapshot(library, parent, keep_thinking=True, flat=False, with_locations=False):
    parent = Path(parent)
    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    for number in range(1, 10000):
        destination = parent / (stamp + '-' + str(number).zfill(3))
        if destination.exists():
            continue
        # Lock allocation independently of the destination so incomplete exports are never published.
        parent.mkdir(parents=True, exist_ok=True)
        lock = parent / ('.' + destination.name + '.lock')
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        try:
            os.close(fd)
            locations = {} if with_locations else None
            result = export_library(library, destination, keep_thinking, flat=flat, locations=locations)
            if locations is not None:
                result = dict(result, locations=[dict(source=src, account_id=aid, relative=str(folder))
                                                for (src, aid), folder in sorted(locations.items())])
            return dict(result, path=str(destination))
        finally:
            lock.unlink()
    raise FileExistsError('Export sequence exhausted')
