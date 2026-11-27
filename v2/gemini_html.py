"""Restricted HTML -> Markdown/plain text. Raw HTML is evidence, never executable DOM."""
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit, quote

import gemini_import as gi

VERSION=1
MAX_CHARS=4*1024*1024
MAX_NODES=100000
TAGS=set('p br section strong em h1 h2 h3 h4 hr blockquote ul ol li pre code table thead tbody tr th td a sup'.split())
VOID=set('br hr img input meta link source area base embed param track wbr'.split())
UNSAFE=set('script style iframe object embed svg'.split())
BLOCK=set('p section h1 h2 h3 h4 hr blockquote ul ol li pre table thead tbody tr'.split())

class Node:
    def __init__(self,tag='',attrs=()):self.tag=tag;self.attrs=dict(attrs);self.children=[]

class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.root=Node();self.stack=[self.root];self.issues=set();self.nodes=0
    def tick(self):
        self.nodes+=1
        if self.nodes>MAX_NODES or len(self.stack)>48:gi.fail('HTML structure limit','RESOURCE_LIMIT')
    def handle_starttag(self,tag,attrs):
        self.tick();node=Node(tag,attrs);self.stack[-1].children.append(node)
        if tag not in TAGS:self.issues.add('unsupported_element')
        if tag in UNSAFE or tag in ('img','video','audio'):self.issues.add('inactive_resource')
        allowed={'a':{'href'},'td':{'align'},'th':{'align'}}.get(tag,set())
        if any(key not in allowed for key,_ in attrs):self.issues.add('unsupported_attribute')
        if len(node.attrs)!=len(attrs):self.issues.add('duplicate_attribute')
        if tag not in VOID:self.stack.append(node)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if tag in VOID:return
        found=next((n for n in range(len(self.stack)-1,0,-1) if self.stack[n].tag==tag),None)
        if found is None:self.issues.add('malformed_structure');return
        if found!=len(self.stack)-1:self.issues.add('malformed_structure')
        del self.stack[found:]
    def handle_data(self,value):self.tick();self.stack[-1].children.append(value)
    def handle_comment(self,value):self.issues.add('comment_preserved')
    def handle_decl(self,value):self.issues.add('declaration_preserved')
    def handle_pi(self,value):self.issues.add('declaration_preserved')

def raw_text(node):
    return node if isinstance(node,str) else ''.join(raw_text(c) for c in node.children)

def escape(value):
    # Escape source Markdown as text, including image/link syntax and raw HTML.
    return re.sub(r'([\\`*_{}\[\]()#+.!|>~\-])',r'\\\1',value.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;'))

def fence(value,language=''):
    delimiter='`'*max(3,1+max((len(m) for m in re.findall(r'`+',value)),default=0))
    return delimiter+language+'\n'+value+('' if value.endswith('\n') else '\n')+delimiter

def plain(node,in_pre=False):
    if isinstance(node,str):return node if in_pre else re.sub(r'[ \t\r\n\f]+',' ',node)
    if node.tag in UNSAFE:return ''
    if node.tag=='pre':return '\n'+raw_text(node)+'\n'
    if node.tag=='br':return '\n'
    result=''.join(plain(c,in_pre or node.tag=='code') for c in node.children)
    if node.tag in ('td','th'):return result+'\t'
    return ('\n'+result+'\n') if node.tag in BLOCK else result

class Renderer:
    def __init__(self,issues):self.issues=issues
    def children(self,node):return ''.join(self.render(c) for c in node.children)
    def render(self,node):
        if isinstance(node,str):return escape(re.sub(r'[ \t\r\n\f]+',' ',node))
        tag=node.tag
        if tag in UNSAFE:return ''
        if tag=='pre':return '\n\n'+fence(raw_text(node))+'\n\n'
        if tag=='code':
            text=raw_text(node)
            if '\n' in text:self.issues.add('multiline_inline_code');return '\n\n'+fence(text)+'\n\n'
            ticks='`'*(1+max((len(m) for m in re.findall(r'`+',text)),default=0))
            pad=' ' if text.startswith(('`',' ')) or text.endswith(('`',' ')) else ''
            return ticks+pad+text+pad+ticks
        if tag in ('ul','ol'):return self.list(node)
        if tag=='table':return self.table(node)
        content=self.children(node)
        if tag=='br':return '  \n'
        if tag=='hr':return '\n\n---\n\n'
        if tag in ('p','section'):return '\n\n'+content.strip()+'\n\n'
        if tag in ('h1','h2','h3','h4'):return '\n\n'+'#'*int(tag[1])+' '+content.strip()+'\n\n'
        if tag=='strong':return '**'+content+'**'
        if tag=='em':return '*'+content+'*'
        if tag=='sup':return '^('+content+')'
        if tag=='blockquote':return '\n\n'+'\n'.join('> '+line for line in content.strip().splitlines())+'\n\n'
        if tag=='a':
            href=node.attrs.get('href') or ''
            if href.startswith('#'):
                self.issues.add('missing_anchor');return content+' ('+escape(href)+'; target unavailable)'
            try:url=urlsplit(href)
            except ValueError:url=None
            if url is None or url.scheme not in ('http','https') or not url.hostname or url.username or url.password or any(ord(c)<33 for c in href):
                self.issues.add('blocked_link');return content
            return '['+content+']('+quote(href,safe=':/?#[]@!$&\'*,;=%+-._~')+')'
        return content
    def list(self,node):
        rows=[];number=0
        for child in node.children:
            if isinstance(child,str):
                if child.strip():self.issues.add('malformed_list');rows.append(escape(child))
                continue
            if child.tag!='li':self.issues.add('malformed_list');rows.append(self.render(child));continue
            number+=1;marker=str(number)+'. ' if node.tag=='ol' else '- '
            body=self.children(child).strip('\n ')
            lines=body.splitlines() or ['']
            rows.append(marker+lines[0]+'\n'+ '\n'.join(' '*len(marker)+line if line else '' for line in lines[1:]))
        return '\n\n'+'\n'.join(rows).rstrip()+'\n\n'
    def table(self,node):
        rows=[]
        def collect(parent):
            for child in parent.children:
                if isinstance(child,str):continue
                if child.tag=='tr':rows.append([c for c in child.children if not isinstance(c,str) and c.tag in ('th','td')])
                elif child.tag in ('thead','tbody'):collect(child)
                else:self.issues.add('complex_table')
        collect(node)
        simple=bool(rows) and bool(rows[0]) and all(len(row)==len(rows[0]) for row in rows)
        for row in rows:
            for cell in row:
                if any(not isinstance(c,str) and c.tag in BLOCK|{'br','table'} for c in cell.children):simple=False
                if any(not isinstance(c,str) and c.tag=='code' and '|' in raw_text(c) for c in cell.children):simple=False
        if not simple:
            self.issues.add('complex_table')
            return '\n\n'+fence('\n'.join('\t'.join(plain(c).strip('\t\n') for c in row) for row in rows),'text')+'\n\n'
        values=[[self.children(cell).strip() for cell in row] for row in rows]
        if not all(cell.tag=='th' for cell in rows[0]):
            values.insert(0,['']*len(rows[0]));self.issues.add('table_without_header')
        alignment=[]
        for cell in rows[0]:
            align=cell.attrs.get('align')
            if align not in (None,'left','right','center'):self.issues.add('unsupported_alignment')
            alignment.append({'left':':---','right':'---:','center':':---:'}.get(align,'---'))
        values.insert(1,alignment)
        return '\n\n'+'\n'.join('| '+' | '.join(row)+' |' for row in values)+'\n\n'

def convert(source):
    gi.check(type(source) is str,'invalid HTML block')
    if len(source)>MAX_CHARS:gi.fail('HTML byte limit','RESOURCE_LIMIT')
    parser=Parser()
    try:parser.feed(source);parser.close()
    except (RecursionError,ValueError):gi.fail('HTML parse limit','RESOURCE_LIMIT')
    if len(parser.stack)>1:parser.issues.add('malformed_structure')
    visible=plain(parser.root).strip('\n')
    markdown=Renderer(parser.issues).children(parser.root).strip('\n')
    if parser.issues:
        markdown+='\n\n> 原始 HTML 证据（仅文本，不执行）\n\n'+fence(source,'html')
        text=visible+'\n\n原始 HTML 证据（仅文本）\n'+source
    else:text=visible
    return dict(markdown=markdown,text=text,visible=bool(visible.strip()),issues=sorted(parser.issues),conversion_version=VERSION)

def blocks(raw):
    result=[];visible=False
    for index,item in enumerate(raw.get('safeHtmlItem',[])):
        converted=convert(item['html']);visible=visible or converted['visible']
        result.append(dict(t='text',text=converted['text'],gemini_html=dict(index=index,**{k:v for k,v in converted.items() if k not in ('text','visible')})))
    return result,visible
