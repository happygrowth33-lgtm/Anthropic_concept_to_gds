"""Build proposal register and full disposition ledger. Requires PyMuPDF, pdftotext and the public HBF PDF."""
import re,json,hashlib,subprocess,collections,unicodedata
from pathlib import Path
import fitz
from collections import defaultdict,Counter
from catalog import HBF
HERE=Path(__file__).resolve().parent
URL='https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf'
HASH='307531eb8053f00cbeccbc907ddff0a9c4fe6f9d0066a077ce33b0ac99312da3'
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',s or '')).strip()
def key(s):return re.sub(r'[^a-z0-9가-힣]+',' ',norm(s).lower()).strip()
def split(s):
    s=re.sub(r'(?<=\w)-\n(?=[a-z])','-',s)
    s=re.sub(r'(?m)^[ \t]*(?:[▪●○•◦➢❖–]|[-*] |\(?\w\)|\d+[.)]\s+)\s*','\n∎',s)
    s=re.sub(r'\s*[○●•◦▪]\s*','\n∎',s)
    for z in s.split('∎'):
        z=norm(z)
        z=re.sub(r'^(?:Figure|Table) \d+[.a-z]*\s*:\s*','',z)
        for v in re.split(r'(?<!\be\.g)(?<!\bi\.e)(?<!\bFig)(?<!\bNo)(?<=[.!?])\s+(?=[A-Z\[]|\d+\s+[A-Z])',z):
            if v.strip():yield v.strip()
def classify(s,origin,section):
    # Descriptive material is retained for recall without counting it as an obligation.
    if re.match(r'^(?:3|13)(?:\.|$)',section) and origin=='PDF':return 'reference'
    if len(key(s))<8:return 'fragment'
    if re.search(r'^(?:e\.g\.|for example|as an example|example\b|figure [0-9]+|table [0-9]+|see |refer to |sources? |source:|[>$#]|https?://|updated |working paper)',s,re.I):return 'reference'
    if re.search(r'\b(shall|must|mandatory|is required to|are required to|prohibited)\b',s,re.I):return 'explicit'
    if re.search(r'\b(should|recommended|recommendation|recommended to)\b',s,re.I):return 'recommended'
    if re.search(r'\b(may|optional|optionally|vendor[ -]specific|implementation[ -]specific)\b',s,re.I):return 'conditional'
    if re.search(r'^(?:test |tests |check |verify |measure |proof |show |report |bench |simulate |repeat |compare |make sure |assert )',s,re.I):return 'verification'
    if re.search(r'\b(yesterday|critic|working paper|yesterday.s|first issue|on paper|said|note that|we saw|we tried|was measured|we tested|i checked|found by|we got|i found|we found|see (?:also|section)|in the past|was fixed|is written by|is based on|earlier|$S/|author|commit|reviewer|repository|git|folder|python3?|deadline|script|tmp|verilator|write a report)\b',s,re.I):return 'reference'
    if re.search(r'\b(required|only|always|never|at (?:most|least)|no more than|up to|less than|larger than|greater than|more than|within|cannot|not allowed|reserved|minimum|maximum|support(?:s|ed)?|prohibit(?:s|ed)?|allow(?:s|ed)?|shall|guarantee[sd]?|has to|have to|need(?:s|ed)? to|does not|do not|will not|may not)\b',s,re.I):return 'constraint'
    if re.search(r'\b(if|when|upon|until|before|after|once|while|unless|whenever|in case of|in the event|in response)\b',s,re.I) and re.search(r'\b(is|are|will|can|shall|send\w*|reset\w*|issue\w*|set\w*|clear\w*|go\w*|enter\w*|return\w*|receiv\w*|start\w*|error|high|low|wait\w*|read\w*|write\w*|complete\w*|repeat\w*|hold\w*)\b',s,re.I):return 'behavior'
    if re.search(r'\b(sends?|returns?|receives?|writes?|outputs?|compares?|reads?|waits?|rejects?|ignores?|provides?|holds?|keeps?|ensures?|generates?|indicates?|deassert\w*|assert\w*|reset[st]?|retries|interrupts?|reports?|broadcasts?|calculates?|clears?|transfers?|selects?|transmits?|accepts?|stalls?|responds?|requests?|changes?|issues?|invalidates?|discards?|stores?|prevents?|starts?|stops?|maps?)\b',s,re.I) and len(key(s).split())>=5:return 'behavior'
    if re.search(r'\b0x[0-9a-f]+|\[\d+:\d+\]|\b\d+(?:[,.]\d+)?[- x×]?(bits?|B\b|[KMGTP]i?B|GB/s|GT/s|MHz|GHz|[munpµ]s\b|mm|cycles?|lines?|buffers?|rows?|cycles?|words?|tokens?|tiles?|packets?|entries|channels?|pages?|lanes?|ports?|stacks?|bytes?|beats?|heads?|clocks?|slots?|V\b|%|blocks?|banks?|bits?)\b',s,re.I):return 'parameter'
    return 'reference'
def add(out,domain,src,loc,section,txt,mode=None,parent='',pg=0,ctx='',note=''):
    s=norm(txt)
    if not s:return
    if mode is None:mode=classify(s,'PDF' if pg else 'MD',section)
    out.append(dict(domain=domain,source=src,locator=loc,section=section,text=s,mode=mode,parent=parent,page=pg,context=norm(ctx),note=note))
def pdfdata(pdf,out):
    assert hashlib.sha256(pdf.read_bytes()).hexdigest()==HASH
    doc=fitz.open(pdf)
    assert len(doc)==130
    raw=subprocess.check_output(['pdftotext','-layout',str(pdf),'-']).decode()
    assert raw.count('\n')==5439
    linepg={};pg=1
    for i,l in enumerate(raw.split('\n'),1):
        pg+=l.count('\f');linepg[i]=pg
    toc=[];stats=[]
    for _,n,p,x in doc.get_toc(False):toc.append((p,x['to'].y,n.split(' ')[0].strip('.'),n))
    for p in doc:
        pg=p.number+1
        if pg<13:
            stats.append([pg,'front matter',0,0,0,0]);continue
        rows=[];start=len(out)
        def where(y):
            return next((q[2:]for q in reversed(toc) if q[0]<pg or (q[0]==pg and q[1]<=y+4)),('',''))
        tables=p.find_tables(strategy='lines_strict').tables
        def domain(s,sec):
            return 'UCIe' if sec=='6' or sec.startswith('5.1') and not sec.startswith('5.10') or sec.startswith('5.2.1') or sec.startswith('5.8') or re.search(r'\b(ucie|flits?|FDI|RDI|sideband)\b',s,re.I) else 'HBF'
        for ti,t in enumerate(tables,1):
            tab=t.extract()
            cols=[];continued=''
            for ri,row in enumerate(tab,1):
                pos=t.rows[ri-1].bbox
                s=[norm(re.sub(r'(?:^|\n)[ _]+(?=\n|$)',' ',v or '')) for v in row]
                if not any(s):continue
                sec,heading=where(pos[1])
                v=' | '.join(x or '–' for x in s)
                head=bool(re.match(r'^(?:acronym|function|signal name|density calculation|thermal throttling mode|control signals & clock|host interface calculation|speed grade|axi channel|cmd type|#|error[ -]type|opcode encoding|start|bits|symbol|parameter|bit positions|pin group|mode|group|category|label|life span|[\w -]+supplies|type|supply|name|timing parameter|description|min|address|register|timing|offset|interface|speed|signal|base die features|type of access)$',s[0],re.I) or len(s)>1 and re.match(r'^(?:timing parameter|description|signal name|modeSelector|IEEE 1149.1|type|nominal value|size \(bytes\)|limits|access|end|typ\.?|min\.?)$',s[1],re.I)) and ri<=2
                if head:cols=s
                mode='header' if head else 'reference' if pg<15 or pg>=125 else 'continuation' if (sum(bool(z) for z in s)<=1 or not any(s[:-1])) else 'table'
                if s[0] and not head:continued=s[0]
                loc=f'p{pg:03d}.t{ti:02d}.r{ri:02d}'
                note='열이 병합되거나 페이지가 나뉜 표는 원문 대조 필요'
                ctx=heading+'  '+(' | '.join(cols) if cols else '')+(' · '+continued if continued and not s[0] else '')
                add(out,domain(v,sec),URL,loc,sec,v,mode,pg=pg,ctx=ctx,note=note)
                rows.append(loc)
        lines=[]
        for b in p.get_text('dict',flags=0)['blocks']:
            for l in b['lines']:
                x,y,r,z=l['bbox'];text=''.join(s['text'] for s in l['spans']).strip()
                if not text or y<90 or y>=718:continue
                if any(t.bbox[0]-1<=(x+r)/2<=t.bbox[2]+1 and t.bbox[1]-1<=(z+y)/2<=t.bbox[3]+1 for t in tables):continue
                if all('Bold' in s['font'] for s in l['spans'] if s['text'].strip()) and (max(s['size'] for s in l['spans'])>11.5 or re.match(r'^(Figure|Table) [0-9]',text)):
                    continue
                lines.append((y,x,z,text))
        lines.sort()
        pars=[];buf=[];end=0;sec='';ctx='';top=0
        def emit():
            if not buf:return
            para='\n'.join(buf)
            if re.match(r'^(?:Table|Figure) \d+[a-z]?:',para) and len(para)<260:return
            pars.append((sec,ctx,para))
        for y,x,z,s in lines:
            a,h=where(y)
            if buf and (y>end+6.5 or a!=sec or re.match(r'^(?:[○●•◦▪]|\(?[a-z]\)|\d{1,2}\.\s)',s)):
                emit();buf=[]
            if not buf:sec,ctx,top=a,h,y
            buf.append(s);end=z
        emit()
        for bi,(sec,title,txt) in enumerate(pars,1):
            for si,s in enumerate(split(txt),1):
                mode=None
                if pg==78 and re.match(r'^(Sync message|8b SYNC field|9 USER bits|14 bits ID|Error message|A defined mechanism|Independent flow control|Flexibility to interface|Support for)',s,re.I):mode='explicit'
                if pg==78 and (s.startswith('Provision for multiple') or 'HBF adopts' in s or 'Profile defined in Appendix D' in s or 'flit format is Format 6' in s):mode='constraint'
                if pg==78 and s.startswith('Provision for multiple'):mode='explicit'
                if pg==78 and (s.endswith('following:') or s.endswith('HBF and hosts:')):mode='header'
                add(out,domain(s,sec),URL,f'p{pg:03d}.b{bi:02d}.s{si:02d}',sec,s,mode,pg=pg,ctx=title)
        stats.append([pg,where(719)[0],len(tables),len(rows),len(pars),len(out)-start])
    index=[]
    for line in raw.split('\n')[:305]:
        match=re.match(r'\s*(Figure|Table) (\d+)[.:] (.+?)\s*\.{2,}\s*(\d+)\s*$',line)
        if match:index.append([match[1],int(match[2]),norm(match[3]),int(match[4])])
    assert len(index)==89
    return linepg,stats,index
def papers(root,out):
    metadata=[]
    hbf='ecc hbf_channel hbf_die hbf_die_errata hbf_read hbf_join hbf_top hbf_test planes round2'.split()
    npu='soc attn engine hbm vec whole step_model'.split()
    ucie='ucie ucie_adapter link'.split()
    common='common verify layout'.split()
    for do,ls in [('NPU',npu),('UCIe',ucie),('HBF',hbf),('SoC',common)]:
        for name in ls:
            path='docs/design/'+name+'.md'
            f=(root/path).read_text().splitlines()
            sec=name;para='';start=0;code=False;initial=len(out)
            def flush():
                nonlocal para
                for j,s in enumerate(split(para),1):
                    if not key(s):continue
                    mode=classify(s,'MD',sec)
                    if '[mem]' in s:mode='unconfirmed'
                    if name=='soc' and re.match(r'^(?:1\.|1[789]\.|2[01]\.)',sec) and mode not in ('explicit','recommended','verification'):mode='reference'
                    if re.match(r'^(If your task|Working paper|Where to|Make a folder|Tell me|Your task|Speeds of models|Write down|Work in |The owner|Write your|Read this|Keep your|The designer|My part|For the layout|Report to)',s,re.I):mode='reference'
                    if name=='round2':mode='change'
                    if name=='hbf_die_errata' and mode not in ('reference','fragment'):mode='change'
                    add(out,do,path,f'L{start}.{j}',sec,s,mode,ctx=name,note='설계 초안 및 기존 결정 대조 필요')
                para=''
            for ln,s in enumerate(f,1):
                stripped=s.strip()
                if stripped.startswith('```'):flush();code=not code;continue
                if code or s.startswith('>') or not stripped:flush();continue
                if s.startswith('#'):flush();sec=s.lstrip('# ').strip();continue
                if stripped.startswith('|'):
                    flush()
                    if re.match(r'^\|[ |:-]+\|$',stripped):continue
                    if name=='soc' and re.match(r'^\| R\d+',stripped):continue
                    head=ln<len(f) and re.match(r'^\|[| :\-]+\|$',f[ln].strip())
                    mode='header' if head else 'change' if name=='round2' else 'reference' if name=='soc' and re.match(r'^(?:1[789]|20|21)\.',sec) else 'matrix'
                    add(out,do,path,f'L{ln}',sec,stripped.strip('| '),mode,ctx=name,note='내부 설계 표의 의미 확인 필요')
                    continue
                if stripped.startswith(('- ','* ')) or re.match(r'^(?:\d+\.|[A-Z]\d+[.:])\s',stripped) or (para and para.rstrip().endswith(('.',':','?'))):flush()
                if not para:start=ln
                para+=s+'\n'
            flush();metadata.append([do,path,len(f),len(out)-initial])
    for name,do,req in [('notes_attn','NPU','npu/R5'),('notes_ecc','HBF','need/ecc')]:
        path='docs/notes/'+name+'.md'
        f=(root/path).read_text().splitlines();start=len(out)
        for ln,s in enumerate(f,1):
            if re.match(r'^\| R\d+ \|',s):
                r=s.strip('|').split('|');add(out,do,path,f'L{ln}',name+'.'+r[0].strip(),r[1],'block_spec',req,ctx=' | '.join(r[2:]),note='블록 노트의 자체 판정은 승인과 별도')
        metadata.append([do,path,len(f),len(out)-start])
    path='rtl/ucie/ucie_adapter_pkg.sv'
    for ln,s in enumerate((root/path).read_text().splitlines(),1):
        if '[mem]' in s and ln>20:add(out,'UCIe',path,f'L{ln}','[mem]',s.strip(' /'),'unconfirmed','need/ucie',note='기억 기반 구현. 공식 원문 대조 전 적합 판정 불가')
    return metadata
EXCLUDED={'fragment','reference','continuation','header'}
def inventory(root,pdf,cards,G):
    out=[];linepg,stats,index=pdfdata(pdf,out)
    metadata=papers(root,out)
    checklist=[]
    for serial,x in enumerate((HERE/'atoms.tsv').read_text().splitlines(),1):
        req,body=x.split('\t')
        cid='npu/'+req;src=cards[cid]['src'];file,_,line=src.partition(':')
        add(out,'NPU',file,'L'+line,req,body,'decomposed',cid,ctx=cards[cid]['name'],note='R1~R23 원문의 분해 제안. 합격 기준 승인 필요')
    ids={};count=Counter()
    for item in out:
        src,loc,sec,s,m=item['source'],item['locator'],item['section'],item['text'],item['mode']
        sig=key(s)
        base='HBF07' if item['page'] else Path(src).stem.upper()
        k=base+'.'+loc
        count[k]+=1
        item['id']=k+('~'+str(count[k]) if count[k]>1 else '')
        item['duplicate_of']=''
        if m not in EXCLUDED and m not in ('verification','change'):
            sig=(item['domain'],sig if m not in ('table','matrix') else sec+' '+sig)
            if sig in ids:item['duplicate_of']=ids[sig]
            else:ids[sig]=item['id']
        item['flag']= m if m in ('verification','change') else 'exclude' if m in EXCLUDED else 'duplicate' if item['duplicate_of'] else 'candidate'
    return dict(rows=out,pages=stats,index=index,papers=metadata,linepg={n['id']:linepg[n['line']]for n in G.values() if n['type']=='clause'},hbf=URL,hash=HASH)
