#!/usr/bin/env python3
"""Build a read-only view of a *trusted* checkout. No changes in the source repository."""
from pathlib import Path
from collections import defaultdict, Counter
import argparse, csv, hashlib, json, os, re, sqlite3, subprocess, sys, tomllib
from catalog import NPU, HBF, HOW
HERE=Path(__file__).resolve().parent
BASE='c7a349799b765724603b5a0f43693a98dc12babf'
REMOTE='https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds'
def dump(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def state(x):return x.get('status',x.get('state'))
def recompute(root):
    # Same functions as ontology/build.py, without rewriting any source material.
    code="""import sys,os,json
sys.path.insert(0,os.path.abspath('ontology'))
from build import Ontology
from chain import Chain
a=Ontology()
c=Chain(a)
a.texts()
if a.errors or c.ev.trouble:raise RuntimeError(a.errors+c.ev.trouble)
print(json.dumps(a.graph(),ensure_ascii=False))"""
    return json.loads(subprocess.check_output([sys.executable,'-B','-c',code],cwd=root,text=True))
def unique(items):
    return list(dict.fromkeys(x for x in items if x))
def npu_source(root):
    rows={}
    for ln,line in enumerate((root/'docs/design/soc.md').read_text().splitlines(),1):
        if re.match(r'^\| R\d+',line):
            ids,name,criteria,basis=map(str.strip,line.strip('|').split('|'))
            for n in re.findall(r'R(\d+)',ids):
                assert n not in rows
                rows[n]=dict(line=ln,group=ids,subject=name,text=criteria,basis=basis)
    assert len(rows)==23
    return rows
def locations(root,file):
    f=(root/file).read_text().splitlines()
    return {m[1]:f'{file}:{ln}' for ln,line in enumerate(f,1) if (m:=re.match(r'^id\s*=\s*"([^"]+)"',line))}
def build(root,sha,folder):
    rd=lambda p:json.loads((root/p).read_text())
    old=rd('ontology/graph.json')
    graph=recompute(root)
    O={n['id']:n for n in old['objects']}; G={n['id']:n for n in graph['objects']}
    edges=graph['links']; A=defaultdict(list);B=defaultdict(list)
    for e in edges:
        a,b,k=e['from'],e['to'],e['link']
        assert a in G and b in G
        A[a,k].append(b);B[b,k].append(a)
    oldstate={k:state(n) for k,n in O.items()}
    part={x['id']:x['part'] for x in rd('rules/matrix.json')['rules']}
    needloc=locations(root,'ontology/hbf_requirements.toml')
    ruleloc={p:locations(root,'rules/'+p+'.toml') for p in set(part.values())}
    for pt in ruleloc:
        for ln,line in enumerate((root/f'rules/{pt}.toml').read_text().splitlines(),1):
            if (m:=re.match(r'^name\s*=\s*"([^"]+)"',line)):
                ruleloc[pt].setdefault('reg_'+m[1].lower(),f'rules/{pt}.toml:{ln}')
    goalloc=locations(root,'ontology/objects.toml')
    cloc={m[1]:'rules/clauses.json:'+str(ln) for ln,line in enumerate((root/'rules/clauses.json').read_text().splitlines(),1) if (m:=re.match(r'\s*"id": "([^"]+)"',line))}
    cards={}; paths={}; cross=[]; local={}; checks={}
    def addpath(p):
        if not p or p in paths:return
        f=re.split(r':\d+|::|#',p)[0]
        if f in paths:return
        file=root/f
        if not file.is_file():
            paths[f]={'exists':False}
            return
        x=paths[f]={'exists':True}
        if file.suffix in ('.sv','.py','.svh','.c','.h','.toml','.sh'):
            lines=file.read_text(errors='replace').splitlines()
            ix=next((i for i,s in enumerate(lines) if re.match(r'\s*(?:module|package)\s+\w+',s)),0)
            if file.suffix=='.sv':
                x['line']=ix+1
                x['excerpt']='\n'.join(s[:230] for s in lines[max(0,ix-7):ix+6])[:1300]
            if file.suffix in ('.c','.sv','.h','.py'):x['hash']=digest(file)[:12]
    def card(id,kind,name,ref,src,txt,st,how='',impl=(),test=(),results=(),gap='',links=(),doc=(),**kw):
        c=cards[id]=dict(id=id,kind=kind,name=name,ref=ref,src=src,text=txt,state=st,
            previous=oldstate.get(id),how=how,impl=unique(impl),test=unique(test),results=unique(results),
            gap=gap,links=unique(x for x in links if x!=id),doc=unique(doc),**kw)
        for p in [src,*c['impl'],*c['doc'],*c['test'],*c['results']]:addpath(p)
        return c
    def files(m):return [G[f]['file'] for f in m]
    def tests(t):return [G[n]['name'] for n in t]
    def tfiles(t):return unique(r['file'] for n in t for r in G[n]['rows'])
    def paths_for(moduleList):
        return unique([G[i]['name'] for m in moduleList for i in A[m,'part_of']])
    faults=tomllib.loads((root/'rules/findings.toml').read_text())['finding']
    floc=locations(root,'rules/findings.toml')
    for f in faults:
        key='finding/'+f['id']
        G[key]['until']=f.get('until',[]);G[key]['loc']=floc[f['id']]
        G[key]['where']=unique(G[key].get('where',[])+f.get('at',[]))
        for x in G[key]['until']+G[key]['where']:addpath(x.split(' in run.py')[0])
    for i,n in G.items():
        if n['type']=='clause':
            n['loc']=cloc[n['name']]
            for p in n['checks']:addpath(p)
        if n['type']=='test':addpath(n['name'])
        if n['type']=='rule':
            for r in n['places']:addpath(r['place'])
    for i,n in G.items():
        if n['type']!='need':continue
        key=n['name']; cs=['clause/'+x for x in n['statements']]
        assert set(cs)==set(v for v in B[i,'belongs_to'] if v.startswith('clause/'))
        mods=A[i,'built_in']; ts=unique(t for c in cs for t in A[c,'tested_by'])
        rs=[x for x in B[i,'belongs_to'] if x.startswith('rule/')]
        docs=['docs/hbf_spec_coverage.md','docs/hbf_base_die.md']
        if key in ['ucie','admin_ucie','phy','grades','sideband']:docs+=['docs/design/ucie_adapter.md','docs/design/link.md']
        if key=='ecc':docs+=['docs/notes/notes_ecc.md']
        results=tfiles(ts)+['results/'+s.partition('#')[0] for c in cs for s in G[c]['rows']]
        faults=unique(f for c in cs for f in B[c,'breaks'] if G[f]['state']=='open')
        card(i,'HBF',HBF[key],n['at'],needloc[key],n['text'],n['state'],n.get('why',''),files(mods),tests(ts),results,
             links=rs,doc=docs,clauses=cs,groups=paths_for(mods),faults=faults,modules=mods)
    rows=npu_source(root)
    for line in NPU.splitlines():
        num,title,how,impl,tb,res,kind,gap,x=line.split('|')
        s=rows[num];k='npu/R'+num
        for f in (impl+' '+tb+' '+res).split():
            if not (root/f.split(':')[0]).is_file():raise FileNotFoundError(f)
        doc=['docs/design/soc.md:346','tb/soc/distributed/README.md:37'] if kind=='mini' else ['docs/npu_hbf_design.md']
        if num in ('16','19','21','22'):doc+=['docs/notes/notes_soc_cpu.md']
        if num in ('5','6'):doc+=['docs/notes/notes_attn.md']
        if num in ('9','10','11','12','13','17'):doc+=['docs/notes/notes_soc_noc.md']
        card(k,'NPU',title,'§2 · '+s['group'],'docs/design/soc.md:'+str(s['line']),s['text'],kind,how,impl.split(),tb.split(),res.split(),gap,x.split(),doc,
             subject=s['subject'],basis=s['basis'],group=s['group'],checks={'3':['ref'],'23':['order','ref','io']}.get(num,[]))
    for i,n in G.items():
        if n['type']=='requirement':
            mm=B[i,'measures'];cc=B[i,'compares']
            mods=unique(m for comp in A[i,'satisfied_by'] for m in B[comp,'part_of'])
            rr=B[i,'serves']
            card(i,'GOAL',n.get('short',n['name']),i,goalloc[i],n['name'],n['status'],n.get('why',''),files(mods),
                results=[G[m].get('file') for m in mm+cc],links=rr,doc=['docs/npu_hbf_design.md:43'],groups=A[i,'satisfied_by'],metrics=mm,compare=cc,modules=mods)
        elif n['type']=='rule':
            name=n['name'];pt=part[name];tt=A[i,'tested_by'];mods=A[i,'governs']
            hp=unique(A[i,'belongs_to']+[need for c in A[i,'states'] for need in A[c,'belongs_to']])
            card(i,'RULE',name,pt.upper()+' · '+n['kind'],ruleloc[pt][name],n['text'],n['state'],n['source'],files(mods),
                 tests(tt),tfiles(tt)+[p['place'].split('#')[0] for p in n['places'] if p['column']=='test result' and p['place'].startswith('results/')],
                 links=hp+A[i,'serves'],part=pt,modules=mods,tests=tt,faults=[f for f in B[i,'breaks'] if G[f]['state']=='open'])
    pkg=rd('results/soc_integrated.json')
    # Raw grouped results, no promotion of the package to an R3/23 or HBF pass.
    pk={'runs':'두 CPU와 64채널 통합 실행','mesh_startup':'CPU와 메시 기동','bridge_tests':'계산 다이 브리지','fault_injection':'FP8 부호 비트 오류 주입','compute_only':'연산부 단독 실행'}
    area={
        'runs':'두 계산 다이와 4개 HBF 스택에 하나의 모델을 나눠 세 레이어와 두 스텝을 실행합니다.',
        'mesh_startup':'두 컨트롤러의 메시 리셋 뒤 HBM 응답 경로를 확인합니다.',
        'bridge_tests':'두 전송 평면의 양방향 워드, 패킷, 쓰기 응답과 손상된 트래픽의 재전송을 확인합니다.',
        'compute_only':'CPU·전문가 엔진·DMA·플래시가 빠진 구성입니다. 전문가 출력은 소프트웨어가 제공합니다.',
        'fault_injection':'계산 다이 1에서 돌아오는 부호 비트의 고의 오류를 비교기가 찾아야 통과입니다.'}
    sources={'runs':('rtl/soc/ctl_tile.sv rtl/soc/bridge.sv rtl/soc/chan_dma.sv rtl/hbf/hbf_base_die.sv rtl/engine/expert_engine.sv rtl/attn/attn_tile.sv rtl/vec/norm_rope_unit.sv rtl/hbm/hbm_ctrl.sv tb/soc/distributed/tb_distributed.sv tb/soc/distributed/compute_slice.sv tb/soc/package.patch','test_distributed.py'),
        'mesh_startup':('rtl/soc/ctl_tile.sv rtl/soc/mesh_router.sv','test_mesh_startup.py'),
        'bridge_tests':('rtl/soc/bridge.sv rtl/soc/bridge_memory.sv rtl/soc/bridge_small.sv','test_peer.sh'),
        'fault_injection':('tb/soc/distributed/compute_slice.sv','test_compute.py'),
        'compute_only':('tb/soc/distributed/compute_slice.sv rtl/attn/attn_tile.sv rtl/vec/norm_rope_unit.sv','test_compute.py')}
    for k,title in pk.items():
        p='pkg/'+('integrated' if k=='runs' else k);data=pkg[k];cnt=sum(r['passed'] is True for r in data)
        imp,test=sources[k]
        card(p,'PKG',title,str(cnt)+' / '+str(len(data))+' PASS','results/soc_integrated.json',area[k],
             'pass' if cnt==len(data) and cnt else 'failed','',imp.split(),['tb/soc/distributed/'+test,'tb/soc/distributed/run.py'],['results/soc_integrated.json'],
             '축소 구성에 한정된 기능 시험입니다. 전면적 사양 충족·물리 PHY·성능·열·양산 승인은 별도입니다.',
             ['npu/R3','need/channels','npu/R16','npu/R23'] if k=='runs' else ['pkg/integrated'],['tb/soc/distributed/README.md:22','tb/soc/README.md'],batch=k)
    for a,b in [('need/channels','pkg/integrated'),('need/ucie','ucie_modules'),('need/rate','stack_bw'),('need/ecc','raw_errors'),('need/heat','cool'),('need/refresh','wear'),('need/outline','fits')]:
        cards[a]['links']=unique(cards[a]['links']+[b])
    for k,c in cards.items():
        for x in c['links']:
            assert x in cards,(k,x)
            if x not in A[k,'belongs_to']+A[k,'serves']+B[k,'belongs_to']+B[k,'serves']:cross.append((k,x))
    for k,x in cross:
        if k not in cards[x]['links']:cards[x]['links'].append(k)
    if sha==BASE:
        for k in ['ref','order','io']:
            p=HERE/'checks'/(k+'.log')
            if p.is_file():checks[k]=p.read_text().strip()
        fp=HERE/'checks'/'control.json'
        if fp.is_file(): local=json.loads(fp.read_text())
    change=[i for i,n in G.items() if i in O and state(n)!=state(O[i])]
    return dict(sha=sha,repo=REMOTE,objects=G,edges=edges,prior=oldstate,cards=cards,files=paths,how=HOW,
        changes=change,pkg=pkg,checks=checks,control=local),old

def output(p,folder,inv):
    folder.mkdir(exist_ok=True,parents=True)
    dbfile=folder/'trace.sqlite'
    if dbfile.exists():dbfile.unlink()
    db=sqlite3.connect(dbfile)
    db.executescript((HERE/'schema.sql').read_text())
    def put(table,*args):
        db.execute(f"INSERT INTO {table} VALUES("+','.join(['?']*len(args))+")",args)
    for k,v in [('repo',p['repo']),('sha',p['sha']),('prior','ontology/graph.json'),('current','ontology.build.Ontology + ontology.chain.Chain'),('approval','unlinked'),('hbf','OCP HBF v0.7.0'),('npu','docs/design/soc.md §2'),('control',dump(p['control'])),('package_metadata',dump({k:v for k,v in p['pkg'].items() if k not in ('runs','mesh_startup','fault_injection','bridge_tests','compute_only')}))]: put('metadata',k,v)
    for k,v in p['objects'].items():
        put('object',k,v['type'],v.get('name'),p['prior'].get(k),state(v),dump(v))
        if v['type']=='test':
            for r in v['rows']:put('evidence',k,r['file'],r['command'],r['digest'],r.get('date'),r['verdict'],int(r['today']))
    for k,v in p['checks'].items():put('local_check',k,'Python only',v)
    xyz=set()
    for e in p['edges']:
        put('edge',e['from'],e['link'],e['to'])
        if e['link'] in ('belongs_to','serves'):xyz.add(frozenset([e['from'],e['to']]))
    for k,c in p['cards'].items():
        src={'HBF':'repository mapping','NPU':'spec + proposed links','RULE':'repository rules','GOAL':'repository goals','PKG':'recorded run group'}[c['kind']]
        put('trace',k,c['kind'],c['name'],c['ref'],c['src'],c['text'],c['state'],c['previous'],c['how'],c['gap'],src,None)
        for role in ['impl','test','results','doc','src']:
            for raw in ([c['src']] if role=='src' else c[role]):
                path=re.split(r':\d+|::|#',raw)[0]
                put('artifact',k,role,path,raw,p['files'].get(path,{}).get('exists'))
        for r in c.get('checks',[]):
            if r in p['checks']:put('check_link',k,r)
        if c['kind']=='PKG':
            for ix,row in enumerate(p['pkg'][c['batch']]):put('scenario',k,ix,'results/soc_integrated.json#'+c['batch'],dump(row),row['passed'])
    for k,c in p['cards'].items():
        for x in c['links']:put('related',k,x,'ontology' if frozenset([k,x]) in xyz else 'context only')
    db.commit()
    assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchall()
    db.close()
    with (folder/'requirements.csv').open('w', encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow('ID 영역 제목 원문위치 요구사항원문 근거분류 저장상태 현재근거상태 구현방식 구현파일 시험경로 결과자료 확인과제 승인 기록링크'.split())
        for k,c in p['cards'].items():
            if c['kind'] not in ('HBF','NPU'): continue
            dst=c['src'].replace(':','#L')
            writer.writerow([k,c['kind'],c['name'],c['ref'],c['text'],'설계서 기준 · 연결 후보' if c['kind']=='NPU' else '저장소 연결',c['previous'],c['state'],
                  c['how'] or ' '.join(p['how'].get(Path(x).stem,'') for x in c['impl']),*['\n'.join(c[t]) for t in ('impl','test','results')],c['gap'] or ', '.join(c.get('faults',[])),'승인 미연동',p['repo']+'/blob/'+p['sha']+'/'+dst])
    from ledger import finish
    finish(p,inv,folder)
    html=(HERE/'view.html').read_text()
    assert html.count('___DATA___')==1
    (folder/'index.html').write_text(html.replace('___DATA___',dump(p).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')))
    print('Trace records:',Counter(c['kind'] for c in p['cards'].values()))
    print('Changed:',Counter(p['objects'][k]['type'] for k in p['changes']))
if __name__=='__main__':
    pa=argparse.ArgumentParser()
    pa.add_argument('root',type=Path,help='Trusted repository checkout')
    pa.add_argument('--out',type=Path,default=HERE/'generated')
    pa.add_argument('--pdf',type=Path,required=True)
    pa.add_argument('--archive-commit',help='For a clean archive without .git only')
    args=pa.parse_args()
    root=args.root.resolve()
    if args.archive_commit:
        assert not (root/'.git').exists() and re.fullmatch('[0-9a-f]{40}',args.archive_commit)
        sha=args.archive_commit
    else:
        def git(*a):return subprocess.check_output(['git','-C',str(root),*a],text=True).strip()
        if git('status','--porcelain','--untracked-files=no'):raise SystemExit('Tracked changes in checkout. Use a clean revision for a reproducible view.')
        sha=git('rev-parse','HEAD')
    if sha!=BASE:raise SystemExit('Candidate links and reference logs cover '+BASE+' only. Revalidate catalog.py before moving the baseline.')
    if args.out.resolve().is_relative_to(root):raise SystemExit('Choose an output directory outside the source checkout.')
    p,old=build(root,sha,args.out)
    from extract import inventory
    output(p,args.out,inventory(root,args.pdf,p['cards'],p['objects']))
