# -*- coding: utf-8 -*-
"""
重新生成 road_graph.js（矢量道路中心线导航图）。

流程：
  1. 下载游民星空 GTA6 矢量底图（LMV1 格式）最高精度层的全部三角网格分块（约 33 MB，缓存到系统临时目录 gta6_lmv_cache）。
  2. 取出道路类三角面（主干道/支路/高速/停车场与服务道路），按 1 世界单位/像素分块栅格化，
     同时记录每个像素最上层和最下层道路的高度（用来识别立交、高架桥）。
  3. 形态学清理后骨架化成道路中心线，追踪成拓扑图；剪掉毛刺，合并度为 2 的节点，
     在高差很大的交叉点拆开节点（桥上/桥下不互通），并补上高度一致的小断口。
  4. 简化折线，写成 RG01 二进制，再以 base64 写进 ../road_graph.js。

用法（需要 Python 3 + numpy + pillow + scikit-image）：
  pip install numpy pillow scikit-image
  python tools/build_road_graph.py
"""
import os,sys,tempfile,json,gzip,struct,math,time,base64,urllib.request,concurrent.futures as cf
from collections import defaultdict,Counter
import numpy as np
from PIL import Image,ImageDraw
from skimage.morphology import skeletonize,closing,remove_small_objects,remove_small_holes,disk

HERE=os.path.dirname(os.path.abspath(__file__))
CACHE=os.environ.get('LMV_CACHE') or os.path.join(tempfile.gettempdir(),'gta6_lmv_cache')
OUT_JS=os.environ.get('ROAD_GRAPH_OUT') or os.path.join(HERE,'..','road_graph.js')
BASE='https://image.gamersky.com/webimg13/db/game_map/gta6_shiliang/gta6_vector/v1/'
HDRS={'Referer':'https://www.gamersky.com/','User-Agent':'Mozilla/5.0'}

# ---------------- 1. download + parse LMV1 base-level blocks ----------------
def fetch(url,fn):
    if os.path.exists(fn) and os.path.getsize(fn)>0: return fn
    data=urllib.request.urlopen(urllib.request.Request(url,headers=HDRS),timeout=120).read()
    open(fn,'wb').write(data); return fn
os.makedirs(os.path.join(CACHE,'blocks'),exist_ok=True)
lod=json.load(open(fetch(BASE+'lod.json',os.path.join(CACHE,'lod.json')),encoding='utf-8'))
base_level=max(lod['levels'],key=lambda l:l['z'])
keys=[g['key'] for g in base_level['groups']]
with cf.ThreadPoolExecutor(8) as ex:
    files=list(ex.map(lambda k: fetch(BASE+'blocks/%s/%s.bin.gz'%tuple(k.split('/')),os.path.join(CACHE,'blocks','%s_%s.bin.gz'%tuple(k.split('/')))),keys))
cells=[]
for fn in files:
    b=gzip.decompress(open(fn,'rb').read()); o=0
    while o<len(b):
        assert b[o:o+4]==b'LMV1','bad LMV1 block'
        x,y,n=struct.unpack_from('<III',b,o+4)
        # each triangle = 3 vertices x (x, y, height, RGBA); alpha byte = surface class
        cells.append((x,y,np.frombuffer(b,dtype='<i4',count=n*12,offset=o+124).reshape(n,3,4)))
        o+=124+48*n
print('LMV1 cells',len(cells))
t0=time.time()

# ---------------- 2. rasterize + skeletonize ----------------
X0,Y0,GW,GH=5120,5120,16384,20480
CLS={113:1,161:1,129:1,97:2,180:3,128:3,184:3,98:4,82:4,130:4}   # 1 main,2 side,3 highway,4 parking/service
tx,ty,th,tc=[],[],[],[]
for cx,cy,v in cells:
    A=(v[:,0,3].astype(np.uint32)>>24)
    m=np.isin(A,list(CLS))
    if not m.any(): continue
    vv=v[m]
    tx.append(cx*512+vv[...,0]/1024.0-X0); ty.append(cy*512+vv[...,1]/1024.0-Y0)
    th.append(vv[...,2].mean(1)); tc.append(np.vectorize(CLS.get)(A[m]))
tx=np.concatenate(tx);ty=np.concatenate(ty);th=np.concatenate(th).astype(np.int32);tc=np.concatenate(tc).astype(np.uint8)
print('drivable tris',len(tx))
bx0,bx1=tx.min(1),tx.max(1);by0,by1=ty.min(1),ty.max(1)
asc=np.argsort(th,kind='stable')
T,M=2048,160
attr_idx=[];attr_c=[];attr_hx=[];attr_hn=[]
t0=time.time()
for oy in range(0,GH,T):
    for ox in range(0,GW,T):
        x0,y0=ox-M,oy-M; W=T+2*M
        sel=asc[(bx1[asc]>=x0)&(bx0[asc]<=x0+W)&(by1[asc]>=y0)&(by0[asc]<=y0+W)]
        if len(sel)==0: continue
        ci=Image.new('L',(W,W),0);hx=Image.new('I',(W,W),-10**9);hn=Image.new('I',(W,W),10**9)
        dc,dx,dn=ImageDraw.Draw(ci),ImageDraw.Draw(hx),ImageDraw.Draw(hn)
        px=tx[sel]-x0;py=ty[sel]-y0
        for k,i in enumerate(sel):
            poly=[(px[k,0],py[k,0]),(px[k,1],py[k,1]),(px[k,2],py[k,2])]
            dc.polygon(poly,fill=int(tc[i]));dx.polygon(poly,fill=int(th[i]))
        for k in range(len(sel)-1,-1,-1):
            dn.polygon([(px[k,0],py[k,0]),(px[k,1],py[k,1]),(px[k,2],py[k,2])],fill=int(th[sel[k]]))
        c=np.asarray(ci);mask=c>0
        hw=closing(c==3,disk(5))
        mask=closing(mask,disk(2))|hw
        mask=remove_small_holes(mask,max_size=260)
        mask=remove_small_objects(mask,max_size=40)
        sk=skeletonize(mask)
        core=sk[M:M+T,M:M+T]
        h_=min(T,GH-oy);w_=min(T,GW-ox)
        core=core[:h_,:w_]
        yy,xx=np.nonzero(core)
        cc=c[yy+M,xx+M].copy()
        if (cc==0).any():  # skeleton pixel filled by closing: take nearest class from 3x3
            for j in np.nonzero(cc==0)[0]:
                win=c[yy[j]+M-2:yy[j]+M+3,xx[j]+M-2:xx[j]+M+3]; nz=win[win>0]; cc[j]=nz.max() if len(nz) else 2
        HX=np.asarray(hx)[yy+M,xx+M];HN=np.asarray(hn)[yy+M,xx+M]
        attr_idx.append((yy+oy).astype(np.int64)*GW+(xx+ox));attr_c.append(cc);attr_hx.append(HX);attr_hn.append(HN)
idx=np.concatenate(attr_idx);o=np.argsort(idx)
S1=dict(idx=idx[o],c=np.concatenate(attr_c)[o],hx=np.concatenate(attr_hx)[o],hn=np.concatenate(attr_hn)[o])
print('skeleton px',len(idx),f'{time.time()-t0:.0f}s')

# ---------------- 3. graph ----------------
# Stage 2: trace skeleton -> graph, prune, grade-separate, simplify, export binary.
GW,GH=16384,20480
THR=2500; OVL=1500
d=S1; idx=d['idx']; C=d['c']; HX=d['hx'].astype(np.int64); HN=d['hn'].astype(np.int64)
N=len(idx); px=(idx%GW).astype(np.int64); py=(idx//GW).astype(np.int64)
offs=[(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
nb=np.full((N,8),-1,np.int64)
for k,(dx,dy) in enumerate(offs):
    qx,qy=px+dx,py+dy; ok=(qx>=0)&(qx<GW)&(qy>=0)&(qy<GH)
    q=qy*GW+qx; j=np.searchsorted(idx,q); j=np.clip(j,0,N-1); hit=ok&(idx[j]==q)
    nb[hit,k]=j[hit]
deg=(nb>=0).sum(1)
isnode=deg!=2
print('pixels',N,'node px',isnode.sum(),f'{time.time()-t0:.0f}s')
# cluster adjacent node pixels (union-find)
par=np.arange(N)
def find(a):
    while par[a]!=a:
        par[a]=par[par[a]]; a=par[a]
    return a
nodepx=np.nonzero(isnode)[0]
for p in nodepx:
    for q in nb[p]:
        if q>=0 and isnode[q]:
            ra,rb=find(p),find(q)
            if ra!=rb: par[ra]=rb
node_of=np.full(N,-1,np.int64); roots={}
for p in nodepx:
    r=find(p); node_of[p]=roots.setdefault(r,len(roots))
nN=len(roots)
nbl=nb.tolist(); nodel=node_of.tolist()
visited=bytearray(N)
edges=[]  # (u,v,[pixel indices incl. end node pixels])
seen_direct=set()
def walk(p,q):
    path=[p,q]; prev,cur=p,q
    while nodel[cur]<0:
        visited[cur]=1
        nxt=-1
        for r in nbl[cur]:
            if r>=0 and r!=prev and r!=path[-2 if len(path)>1 else 0]:
                if nxt<0 or (nodel[r]>=0 and nodel[nxt]<0): nxt=r
        if nxt<0 or visited[nxt] and nodel[nxt]<0: return None if nxt<0 else path+[nxt]
        prev,cur=cur,nxt; path.append(cur)
    return path
for p in nodepx.tolist():
    u=nodel[p]
    for q in nbl[p]:
        if q<0: continue
        if nodel[q]>=0:
            v=nodel[q]
            if v!=u:
                key=(min(p,q),max(p,q))
                if key not in seen_direct: seen_direct.add(key); edges.append((u,v,[p,q]))
            continue
        if visited[q]: continue
        path=walk(p,q)
        if path is None: continue
        end=path[-1]
        edges.append((u,nodel[end] if nodel[end]>=0 else -1,path))
# pure cycles
for s in range(N):
    if not visited[s] and nodel[s]<0:
        nodel[s]=nN; nN+=1; visited[s]=1
        for q in nbl[s]:
            if q>=0 and not visited[q]:
                path=walk(s,q)
                if path: edges.append((nodel[s],nodel[path[-1]] if nodel[path[-1]]>=0 else nodel[s],path))
                break
edges=[e for e in edges if e[1]>=0]
print('raw nodes',nN,'edges',len(edges),f'{time.time()-t0:.0f}s')
# node positions
sx=np.zeros(nN);sy=np.zeros(nN);sc=np.zeros(nN)
nodearr=np.array(nodel)
m=nodearr>=0
np.add.at(sx,nodearr[m],px[m]+0.5);np.add.at(sy,nodearr[m],py[m]+0.5);np.add.at(sc,nodearr[m],1)
NX=(sx/np.maximum(sc,1)).tolist();NY=(sy/np.maximum(sc,1)).tolist()
PX=(px+0.5).tolist();PY=(py+0.5).tolist()
def plen(path):
    L=0.0
    for a,b in zip(path,path[1:]): L+=math.hypot(PX[a]-PX[b],PY[a]-PY[b])
    return L
# graph as dict of edges
E={}
adj=defaultdict(set)
for k,(u,v,path) in enumerate(edges):
    E[k]=[u,v,path,plen(path)]; adj[u].add(k); adj[v].add(k)
def remove_edge(k):
    u,v,_,_=E.pop(k); adj[u].discard(k); adj[v].discard(k)
VALID=HX>-10**8
ovl=lambda p: VALID[p] and HX[p]-HN[p]>THR
# 1) drop tiny self loops, prune short spurs
for it in range(4):
    rm=0
    for k in list(E):
        if k not in E: continue
        u,v,path,L=E[k]
        if u==v and L<40: remove_edge(k); rm+=1; continue
        du,dv=len(adj[u]),len(adj[v])
        if L<14 and ((du==1 and dv>=3) or (dv==1 and du>=3)): remove_edge(k); rm+=1
    print('prune pass',it,rm)
# 2) contract very short edges that lie fully inside an overpass overlap (so crossings become one node)
def contract(k):
    u,v,path,L=E.pop(k); adj[u].discard(k); adj[v].discard(k)
    if u==v: return
    for j in list(adj[v]):
        e=E[j]
        if e[0]==v: e[0]=u
        if e[1]==v: e[1]=u
        adj[u].add(j)
    adj[v].clear()
    NX[u]=(NX[u]+NX[v])/2; NY[u]=(NY[u]+NY[v])/2
cc=0
for k in list(E):
    if k in E:
        u,v,path,L=E[k]
        inner=[p for p in (path[1:-1] or path) if VALID[p]]
        if L<40 and u!=v and inner and all(HX[p]-HN[p]>THR for p in inner): contract(k); cc+=1
print('contracted',cc)
# 3) grade separation split
def edge_height(k,fromnode):
    u,v,path,L=E[k]
    seq=path if u==fromnode else path[::-1]
    if u==v: seq=path
    for p in seq[:120]:
        if VALID[p] and HX[p]-HN[p]<=OVL: return HX[p]
    vs=[HX[p] for p in seq[:120] if VALID[p]]
    return vs[-1] if vs else None
splits=0
for n in list(adj):
    ks=list(adj[n])
    if len(ks)<2: continue
    # overlap near node?
    near=False
    for k in ks:
        u,v,path,L=E[k]; seq=path if u==n else path[::-1]
        if any(ovl(p) for p in seq[:16]): near=True;break
    if not near: continue
    hs=sorted((h,k) for h,k in ((edge_height(k,n),k) for k in ks if E[k][0]!=E[k][1]) if h is not None)
    if not hs: continue
    groups=[[hs[0][1]]]
    for (h0,_),(h1,k) in zip(hs,hs[1:]):
        if h1-h0>THR: groups.append([k])
        else: groups[-1].append(k)
    if len(groups)<2: continue
    for g in groups[1:]:
        nn=len(NX); NX.append(NX[n]); NY.append(NY[n])
        for k in g:
            e=E[k]
            if e[0]==n: e[0]=nn
            elif e[1]==n: e[1]=nn
            adj[n].discard(k); adj[nn].add(k)
    splits+=1
print('grade-separated nodes',splits)
# 4) merge degree-2 chains
def merge_deg2():
    mg=0
    for n in list(adj):
        if len(adj[n])!=2: continue
        a,b=list(adj[n])
        if a==b or a not in E or b not in E: continue
        ea,eb=E[a],E[b]
        if ea[0]==ea[1] or eb[0]==eb[1]: continue
        pa=ea[2] if ea[1]==n else ea[2][::-1]   # ends at n
        pb=eb[2] if eb[0]==n else eb[2][::-1]   # starts at n
        ua=ea[0] if ea[1]==n else ea[1]; vb=eb[1] if eb[0]==n else eb[0]
        remove_edge(a); remove_edge(b)
        k=max(E)+1 if E else 0
        E[k]=[ua,vb,pa+pb[1:],ea[3]+eb[3]]; adj[ua].add(k); adj[vb].add(k); mg+=1
    return mg
print('merged',merge_deg2())
# second spur prune after merge
for it in range(2):
    rm=0
    for k in list(E):
        if k not in E: continue
        u,v,path,L=E[k]; du,dv=len(adj[u]),len(adj[v])
        if L<18 and ((du==1 and dv>=3) or (dv==1 and du>=3)): remove_edge(k); rm+=1
    print('prune2',rm, 'merged', merge_deg2())

# 4b) close small gaps: dead-end nodes that stop right next to another (same-level, non-highway) road
def node_height(n):
    for k in adj[n]:
        u,v,path,L=E[k]; seq=path if u==n else path[::-1]
        for p in seq[:20]:
            if VALID[p] and HX[p]-HN[p]<=OVL: return HX[p], k
    return None, None
def edge_cls(k):
    u,v,path,L=E[k]
    cls=[int(C[p]) for p in path if VALID[p] and HX[p]-HN[p]<=OVL] or [int(C[p]) for p in path]
    return max(set(cls),key=cls.count)
buckets=defaultdict(list)
for k,(u,v,path,L) in E.items():
    for j,p in enumerate(path):
        buckets[(int(PX[p])>>4,int(PY[p])>>4)].append((k,j))
props=defaultdict(list)
GAPMAX=9.0
stubs=[]
for n in list(adj):
    if len(adj[n])!=1: continue
    h,k0=node_height(n)
    if h is None: continue
    x,y=NX[n],NY[n]; best=None
    for bx in range((int(x)>>4)-1,(int(x)>>4)+2):
        for by in range((int(y)>>4)-1,(int(y)>>4)+2):
            for k,j in buckets.get((bx,by),()):
                if k==k0 or k not in E: continue
                p=E[k][2][j]; dd=math.hypot(PX[p]-x,PY[p]-y)
                if dd<=GAPMAX and (best is None or dd<best[0]): best=(dd,k,j)
    if not best: continue
    dd,k,j=best
    p=E[k][2][j]
    path_k=E[k][2]; th=None
    for off in range(0,26):
        for jj in (j-off,j+off):
            if 0<=jj<len(path_k):
                q=path_k[jj]
                if VALID[q] and HX[q]-HN[q]<=OVL: th=HX[q]; break
        if th is not None: break
    if th is None: continue
    if abs(th-h)>THR: stubs.append(n); continue
    props[k].append((j,n))
added=0
for k,lst in props.items():
    if k not in E: continue
    u,v,path,L=E.pop(k); adj[u].discard(k); adj[v].discard(k)
    lst=sorted(set(lst)); prevnode=u; prevj=0
    for j,n in lst:
        if j<=0: m=u
        elif j>=len(path)-1: m=v
        else:
            m=len(NX); NX.append(PX[path[j]]); NY.append(PY[path[j]])
            if j>prevj:
                kk=max(E)+1; seg=path[prevj:j+1]; E[kk]=[prevnode,m,seg,plen(seg)]; adj[prevnode].add(kk); adj[m].add(kk)
                prevnode,prevj=m,j
        kk=max(E)+1; seg=[path[j],path[j]]; E[kk]=[n,m,seg,math.hypot(NX[n]-NX[m],NY[n]-NY[m])]; adj[n].add(kk); adj[m].add(kk); added+=1
    kk=max(E)+1; seg=path[prevj:]; E[kk]=[prevnode,v,seg,plen(seg)]; adj[prevnode].add(kk); adj[v].add(kk)
print('gap links added',added)

# 4c) underpass stubs: a street split into two dead-ends on both sides of an overpass -> reconnect under it
def outward(n):
    k=next(iter(adj[n])); u,v,path,L=E[k]; seq=path if u==n else path[::-1]
    q=seq[min(len(seq)-1,12)]; dx,dy=NX[n]-PX[q],NY[n]-PY[q]; d=math.hypot(dx,dy) or 1
    return dx/d,dy/d
sinfo=[]
for n in stubs:
    if len(adj[n])!=1: continue
    h,_=node_height(n)
    if h is None: continue
    sinfo.append((n,h)+outward(n))
used_s=set(); paired=0
for i,(a,ha,ax,ay) in enumerate(sinfo):
    if a in used_s: continue
    best=None
    for b,hb,bx,by in sinfo:
        if b==a or b in used_s or abs(ha-hb)>1500: continue
        dx,dy=NX[b]-NX[a],NY[b]-NY[a]; d=math.hypot(dx,dy)
        if d<2 or d>110: continue
        ca=(dx*ax+dy*ay)/d; cb=-(dx*bx+dy*by)/d
        if ca>0.8 and cb>0.8 and (best is None or d<best[0]): best=(d,b)
    if best:
        d,b=best; kk=max(E)+1
        pa=next(iter(adj[a])); pb=next(iter(adj[b]))
        ea=E[pa][2]; eb=E[pb][2]
        pia=ea[0] if E[pa][0]==a else ea[-1]; pib=eb[0] if E[pb][0]==b else eb[-1]
        E[kk]=[a,b,[pia,pib],d]; adj[a].add(kk); adj[b].add(kk); used_s.update((a,b)); paired+=1
print('underpass stubs',len(sinfo),'paired',paired)
# 5) components, drop tiny
comp={};cid=0;clen=[]
for n in list(adj):
    if n in comp or not adj[n]: continue
    st=[n];comp[n]=cid;tot=0.0;seenE=set()
    while st:
        a=st.pop()
        for k in adj[a]:
            if k in seenE: continue
            seenE.add(k); e=E[k]; tot+=e[3]
            for b in (e[0],e[1]):
                if b not in comp: comp[b]=cid; st.append(b)
    clen.append(tot); cid+=1
keepc=set(i for i,l in enumerate(clen) if l>=150)
for k in list(E):
    if comp.get(E[k][0]) not in keepc: remove_edge(k)
print('components',cid,'kept',len(keepc),'edges',len(E))
# 6) classes + RDP
def rdp(pts,eps):
    if len(pts)<=2: return pts
    keep=[False]*len(pts);keep[0]=keep[-1]=True;st=[(0,len(pts)-1)]
    while st:
        s,e=st.pop();ax,ay=pts[s];bx,by=pts[e];dx,dy=bx-ax,by-ay;L2=dx*dx+dy*dy;best=-1;bi=-1
        for i in range(s+1,e):
            qx,qy=pts[i][0]-ax,pts[i][1]-ay
            t=0 if L2<1e-9 else max(0,min(1,(qx*dx+qy*dy)/L2))
            d2=(qx-t*dx)**2+(qy-t*dy)**2
            if d2>best: best=d2;bi=i
        if best>eps*eps: keep[bi]=True;st+=[(s,bi),(bi,e)]
    return [p for p,k in zip(pts,keep) if k]
used=sorted(set(n for k in E for n in E[k][:2]))
remap={n:i for i,n in enumerate(used)}
eu=[];ev=[];ecls=[];ecnt=[];pts=[]
for k,(u,v,path,L) in E.items():
    cls=[int(C[p]) for p in path if VALID[p] and HX[p]-HN[p]<=OVL] or [int(C[p]) for p in path]
    cl=max(set(cls),key=cls.count)
    poly=[(NX[u],NY[u])]+[(PX[p],PY[p]) for p in path[1:-1]]+[(NX[v],NY[v])]
    poly=rdp(poly,0.7)
    eu.append(remap[u]);ev.append(remap[v]);ecls.append(cl);ecnt.append(len(poly)-2);pts+=poly[1:-1]
q=lambda a: min(65535,max(0,int(round(a*3))))
nodes=[]
for n in used: nodes+= [q(NX[n]),q(NY[n])]
P=[]
for x,y in pts: P+=[q(x),q(y)]
nE=len(eu);nN2=len(used);nP=len(pts)
buf=b'RG01'+struct.pack('<III',nN2,nE,nP)
buf+=np.array(eu,'<u4').tobytes()+np.array(ev,'<u4').tobytes()+np.array(nodes,'<u2').tobytes()+np.array(P,'<u2').tobytes()+np.array(ecnt,'<u2').tobytes()+np.array(ecls,'u1').tobytes()
from collections import Counter
print('final nodes',nN2,'edges',nE,'pts',nP,'bytes',len(buf),'classes',Counter(ecls),f'{time.time()-t0:.0f}s')

# ---------------- 4. write road_graph.js ----------------
js=('// GTA 6 矢量道路中心线图（由游民星空 LMV1 矢量底图的道路三角面提取：1 世界单位/像素栅格化 → 骨架化 → 拓扑图；含立交高差分离）\n'
    '// 格式 RG01：nodes/edges/pts，坐标 = (世界坐标 - 5120) * 3，见 index.html 中的 RG 解码；重新生成：python tools/build_road_graph.py\n'
    'const ROAD_GRAPH_B64="'+base64.b64encode(buf).decode()+'";\n')
open(OUT_JS,'w',encoding='utf-8').write(js)
print('wrote',os.path.abspath(OUT_JS),len(js),'bytes')
