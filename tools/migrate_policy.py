"""Resolve the reviewed Android 17/31.0 split-policy conflict set locally.
No new allow grants. Retain Android 17 and vendor assertions in full.
Only superseded 31.0 *platform* assertions get scoped to exclude current
platform grants. Preserve every other source/target/permission combination.
"""
from collections import defaultdict, Counter
from pathlib import Path
import re, json, hashlib
import argparse
if not __debug__:
    raise RuntimeError("Input and output assertions must be enabled")
cli=argparse.ArgumentParser(description=__doc__)
cli.add_argument("policy",type=Path,help="Local, numbered CIL files from the strict compile")
cli.add_argument("log",type=Path,help="Baseline strict secilc failure log")
cli.add_argument("out",type=Path,help="Fresh destination for local output only")
args=cli.parse_args()
out=args.out
if out.exists():
    raise FileExistsError(out)
checked={
    "00-plat_sepolicy.cil": "3dac03eb7fac4be721dae91cd73aa440b053697c47e75519812233c54190dff7",
    "01-31.0.cil": "96964df1ab17c132dc077fe55e936169818f6b36ce0584a4115eaf41a426cab3",
    "02-31.0.compat.cil": "59f29c2cd0e88141dab6f3449357c88dea1c23bb1c7593ef4c1f7482835749d0",
    "03-system_ext_sepolicy.cil": "7537a2763be088dafb163ad88b80327a3dbb0065ba05bcea2430cafd98e13fb4",
    "04-31.0.cil": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "05-31.0.compat.cil": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "06-product_sepolicy.cil": "01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b",
    "07-31.0.cil": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "08-plat_pub_versioned.cil": "7967fff68c7c409c8244fb31e1d0a37d9c1c370eb0913c771b761d51acf30c43",
    "09-vendor_sepolicy.cil": "484218f98ad6c027e68a3aa519d3e9c083fc1c72c9c5a261b6eb551e3391d195"
}
expected={0: '6cfdf3cc30dfa078d79ec230aa13c19199ea879ddddd142430dc480d391db666', 8: '216dd8e826440d9315e05ae436c80e6e9849c8e60841e46fba312730708d0f96', 9: 'f91333f208c1db19de01f2ee70b62e2e110045056d2e17f1056b74b118f98d26'}
for name,digest in checked.items():
    if hashlib.sha256((args.policy/name).read_bytes()).hexdigest()!=digest:
        raise ValueError("Unreviewed policy version: "+name)
base={i:args.policy/name for i,name in enumerate(checked) if i in (0,3,8,9)}
files={k:p.read_text().splitlines(keepends=True) for k,p in base.items()}
def rule(s):
    m=re.fullmatch(r'\((allow|neverallow) (\S+) (\S+) \((\S+) \(([^()]+)\)\)\)',s.strip())
    if not m: raise ValueError(s)
    kind,s,t,c,v=m.groups()
    return (kind,s,t,c,tuple(v.split()))
def original(i,l):
    return rule(files[i][l-1])
conflicts=defaultdict(set)
blocks=args.log.read_text().split('neverallow check failed at /policy/')[1:]
assert len(blocks)==255
counts=Counter()
for b in blocks:
    i,l=map(int,re.match(r'(\d+)-\w+\.cil:(\d+)',b).groups())
    prohib=original(i,l)
    assert prohib==rule(b.splitlines()[1])
    hits=re.findall(r'allow at /policy/(\d+)-\w+\.cil:(\d+)[^\n]*\n\s+(\(allow [^\n]+)',b)
    assert hits
    for a,bline,body in hits:
        a,bline=int(a),int(bline)
        allow=original(a,bline)
        assert allow==rule(body)
        counts[f'{i}:{a}']+=1
        if i==8 and a in (0,3) and l!=7037:
            if l==5376:
                assert allow[1:3]==('network_stack','self')
                allow=(allow[0],allow[1],'network_stack',*allow[3:])
            conflicts[i,l].add(allow)
        else:
            conflicts[a,bline].add(prohib)
assert counts=={'0:8':249,'8:0':103,'8:8':19,'0:0':13,'0:9':5,'9:0':3,'8:3':2}
# Calculate R \ (S x T x P) by partitioning the rectangle. CIL performs
# attribute expansion at link time, including all 31.0 mapping aliases.
memos={}
declarations=[]
from functools import lru_cache
types=set()
terms=defaultdict(list)
for name in checked:
    for line in (args.policy/name).read_text().splitlines():
        if line.startswith('(type '):types.add(line[6:-1])
        elif line.startswith('(typeattributeset ') or line.startswith('(typealiasactual '):
            _,k,expr=line[:-1].split(' ',2)
            terms[k].append(expr)
@lru_cache(None)
def members(name):
    if name in types:return frozenset([name])
    if name[0]!='(':return frozenset().union(*(members(x) for x in terms[name]))
    tokens=[];depth=0;at=1
    for j,v in enumerate(name[1:],1):
        if depth==0 and v in ' )':
            if j>at:tokens.append(name[at:j])
            at=j+1
        depth+=(v=='(')-(v==')')
    if tokens[0]=='not':return frozenset(types)-members(tokens[1])
    if tokens[0]=='and':return members(tokens[1]) & members(tokens[2])
    if tokens[0]=='or':return members(tokens[1]) | members(tokens[2])
    if tokens[0]=='all':return frozenset(types)
    return frozenset().union(*(members(x) for x in tokens))
def complete():
    allrules=defaultdict(list)
    for i,lines in files.items():
        for n,line in enumerate(lines,1):
            if line.startswith('(allow '):
                q=rule(line)
                allrules[q[3]].append((i,n,q))
    for b in blocks:
        if 'Only first' not in b:continue
        i,l=map(int,re.match(r'(\d+)-\w+\.cil:(\d+)',b).groups())
        prohib=original(i,l)
        _,s,t,c,v=prohib
        real=0
        expected=int(re.search(r'Only first 4 of (\d+)',b)[1])
        for a,line,allow in allrules[c]:
            _,x,y,_,z=allow
            if not set(v).intersection(z):continue
            if members(x).isdisjoint(members(s)):continue
            if y=='self':
                if (members(x)&members(s)).isdisjoint(members(t)):continue
            elif members(y).isdisjoint(members(t)):continue
            real+=1
            if i==8 and a in (0,3):
                assert y!='self'
                conflicts[i,l].add(allow)
            else:
                conflicts[a,line].add(prohib)
        print(i,l,real,expected)
        if expected!=real:raise ValueError('attribute mapping mismatch')
complete()
def attr(expr):
    if not expr.startswith('('):return expr
    if expr not in memos:
        name='rmx2121_split_'+str(len(memos))
        memos[expr]=name
        terms[name].append(expr)
        declarations.extend([f'(typeattribute {name})\n',f'(typeattributeset {name} {expr})\n',
                             f'(expandtypeattribute ({name}) true)\n'])
    return memos[expr]
def both(a,b):
    if a==b:return a
    return attr(f'(and {a} {b})')
def minus(a,b):
    if a==b or members(a)<=members(b):return None
    return attr(f'(and {a} (not {b}))')
def cut(rect,other):
    k,s,t,c,v=rect
    _,x,y,d,z=other
    assert c==d
    kept=tuple(p for p in v if p not in z)
    overlap=tuple(p for p in v if p in z)
    if kept:yield k,s,t,c,kept
    if not overlap:return
    if t=='self' and y!='self':x=both(x,y)
    if members(s).isdisjoint(members(x)) or (t!='self' and members(t).isdisjoint(members(y))):
        yield k,s,t,c,overlap
        return
    rest=minus(s,x)
    if rest:yield k,rest,t,c,overlap
    if t!='self':
        assert y!='self'
        rem=minus(t,y)
        if rem:yield k,both(s,x),rem,c,overlap
def emit(q):
    k,s,t,c,v=q
    return f"({k} {s} {t} ({c} ({' '.join(v)})))\n"
evidence=[]
for (i,l),denied in sorted(conflicts.items()):
    q=original(i,l)
    assert q[0]=='allow' or i==8
    rect=[q]
    for item in sorted(denied):
        rect=list(dict.fromkeys(x for v in rect for x in cut(v,item)))
        if len(rect)>10000:raise ValueError((i,l))
    files[i][l-1]=''.join(emit(u) for u in rect)
    evidence.append(dict(input=i,line=l,kind=q[0],original=emit(q).strip(),subtract=[emit(z).strip() for z in sorted(denied)],pieces=len(rect)))
files[8].extend(declarations)
for i,p in base.items():
    if i==3:continue
    path=out/('vendor/etc/selinux' if i>3 else 'system/system/etc/selinux')/p.name[3:]
    path.parent.mkdir(exist_ok=True,parents=True)
    data=''.join(files[i]).encode()
    if hashlib.sha256(data).hexdigest()!=expected[i]:
        raise ValueError('Unexpected migrated CIL. Discard output.')
    path.write_bytes(data)
    if i==0:
        h=hashlib.sha256(path.read_bytes())
        for m in ('31.0.cil','31.0.compat.cil'):
            f=args.policy/('01-31.0.cil' if m=='31.0.cil' else '02-31.0.compat.cil')
            if f.exists():h.update(f.read_bytes())
        (path.parent/'plat_sepolicy_and_mapping.sha256').write_bytes((h.hexdigest()+'\n').encode())
    print(i,path.stat().st_size)
report={'failure_count':len(blocks),'intersections':counts,'scoped_31_platform_assertions':sum(t['kind']=='neverallow' for t in evidence),
        'narrowed_allows':sum(t['kind']=='allow' for t in evidence),'attributes':len(memos),'details':evidence}
(out/'policy-migration.json').write_text(json.dumps(report,indent=2))
print({k:v for k,v in report.items() if k!='details'})
