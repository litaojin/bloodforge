/* Local still-mesh bevel. The importer owns SDNA; this code sees only validated
 * packed mesh spans. Work in object space, emit ordinary face loops, then let
 * the existing still renderer tessellate and submit those loops. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { PROFILE_MAX = 5, FAN_MAX = 64, ARC_STEPS = 512 };
#define NONE UINT32_MAX

typedef struct { double x, y, z; } V;
typedef struct { uint32_t lo, hi, h; } Key;
typedef struct {
    uint32_t vertex, face, next, prev, twin, spoke;
    V delta;
    int selected;
} Half;
typedef struct { V normal; uint32_t first, end; int32_t slot; } Face;
typedef struct { float p[3], uv[2]; } Corner;
typedef struct { uint32_t end; int32_t slot; } Loop;
typedef struct {
    Corner *corners;
    Loop *faces;
    uint32_t nc, nf, cc, cf;
    uint64_t max_corners, max_triangles, triangles;
    int uv;
} Output;
typedef struct {
    const uint8_t *src_uv;
    uint32_t uv_stride;
    V *vertices;
    Half *half;
    Face *faces;
    uint32_t *head;
    double a[PROFILE_MAX+1], b[PROFILE_MAX+1];
    double width, profile;
    int32_t material;
    uint32_t seg;
} Work;

static V add(V a, V b) { return (V){a.x+b.x, a.y+b.y, a.z+b.z}; }
static V sub(V a, V b) { return (V){a.x-b.x, a.y-b.y, a.z-b.z}; }
static V mul(V a, double s) { return (V){a.x*s, a.y*s, a.z*s}; }
static double dot(V a, V b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
static V cross(V a, V b) { return (V){a.y*b.z-a.z*b.y, a.z*b.x-a.x*b.z, a.x*b.y-a.y*b.x}; }
static double length(V a) { return sqrt(dot(a,a)); }
static V unit(V a) { double d = length(a); return d > 0 ? mul(a,1/d) : (V){0,0,0}; }
static V point(const Work *m,uint32_t i) { return m->vertices[m->half[i].vertex]; }
static V inset(const Work *m,uint32_t i) { return add(point(m,i),mul(m->half[i].delta,m->width)); }

static uint32_t load(const uint8_t *s) {
    return (uint32_t)s[0] | (uint32_t)s[1]<<8 | (uint32_t)s[2]<<16 | (uint32_t)s[3]<<24;
}
static float read_f(const uint8_t *s) { uint32_t b=load(s); float f; memcpy(&f,&b,4); return f; }
static void store(uint8_t *s,uint32_t b) {
    for (unsigned i=0;i<4;i++) s[i]=(uint8_t)(b>>(8*i));
}
static void store_f(uint8_t *s,float f) { uint32_t b; memcpy(&b,&f,4); store(s,b); }
static int span(size_t size,uint64_t at,uint64_t n,unsigned stride) {
    return at<=size && n<=(size-at)/stride;
}
static int edge_order(const void *a,const void *b) {
    const Key *p=a,*q=b;
    if (p->lo!=q->lo) return p->lo<q->lo ? -1 : 1;
    if (p->hi!=q->hi) return p->hi<q->hi ? -1 : 1;
    return p->h<q->h ? -1 : p->h>q->h;
}
static void *reserve(void *p,uint32_t *cap,uint32_t n,size_t stride,uint64_t limit) {
    if (n<=*cap) return p;
    uint64_t c=(uint64_t)*cap*2+16;
    if (c<n) c=n;
    if (c>limit) c=limit;
    void *q=realloc(p,(size_t)c*stride);
    if (q) *cap=(uint32_t)c;
    return q;
}

/* Continue the source face's local linear UV chart, retaining its seams.
 * Generated faces use the chart of the incident face supplying their slot. */
static void sample_uv(const Work *m,uint32_t i,V p,float uv[2]) {
    if (!m->uv_stride) {
        uv[0]=read_f(m->src_uv);
        uv[1]=read_f(m->src_uv+4);
        return;
    }
    uint32_t j=m->half[i].prev,k=m->half[i].next;
    V a=sub(point(m,j),point(m,i)),b=sub(point(m,k),point(m,i)),v=sub(p,point(m,i));
    double aa=dot(a,a),bb=dot(b,b),ab=dot(a,b),den=dot(cross(a,b),cross(a,b));
    double s=0,t=0;
    if (den>1e-15*aa*bb) {
        s=(bb*dot(a,v)-ab*dot(b,v))/den;
        t=(aa*dot(b,v)-ab*dot(a,v))/den;
    }
    for (unsigned q=0;q<2;q++) {
        float base=read_f(m->src_uv+m->uv_stride*i+4*q);
        uv[q]=(float)(base+s*(read_f(m->src_uv+m->uv_stride*j+4*q)-base)+t*(read_f(m->src_uv+m->uv_stride*k+4*q)-base));
    }
}
static int emit(Output *o,const Work *m,const V *p,const uint32_t *src,uint32_t n,int32_t slot) {
    if (n>o->max_corners-o->nc || n-2>o->max_triangles-o->triangles) return 0;
    Corner *c=reserve(o->corners,&o->cc,o->nc+n,sizeof(*c),o->max_corners);
    if (!c) return 0;
    o->corners=c;
    Loop *f=reserve(o->faces,&o->cf,o->nf+1,sizeof(*f),o->max_triangles);
    if (!f) return 0;
    o->faces=f;
    for (uint32_t i=0;i<n;i++) {
        Corner *v=&c[o->nc++];
        v->p[0]=(float)p[i].x;
        v->p[1]=(float)p[i].y;
        v->p[2]=(float)p[i].z;
        if (o->uv) sample_uv(m,src[i],p[i],v->uv);
    }
    f[o->nf++]=(Loop){o->nc,slot};
    o->triangles+=n-2;
    return 1;
}
static int cap_face(Output *o,const Work *m,const V *p,uint32_t n,uint32_t src) {
    uint32_t refs[4]={src,src,src,src};
    int32_t slot=m->material>=0 ? m->material : m->faces[m->half[src].face].slot;
    return emit(o,m,p,refs,n,slot);
}

/* Profiles are sampled at equal chord-length intervals in the unit profile
 * plane. A circle has the analytic solution; for other exponents integrate
 * half the symmetric superellipse, parameterized by its less steep axis. */
static void profile(Work *m) {
    m->a[0]=m->b[m->seg]=1;
    if (m->profile==0.5) {
        for (uint32_t i=1;i<m->seg;i++) {
            double t=(1.57079632679489661923*i)/m->seg;
            m->a[i]=1-sin(t);
            m->b[i]=1-cos(t);
        }
        return;
    }
    double r=-1.3862943611198906188/log(m->profile), diag=sqrt(m->profile);
    if (m->seg==2) {
        /* There is just one interior sample, on the symmetry diagonal. */
        m->a[1]=m->b[1]=1-diag;
        return;
    }
    double run[ARC_STEPS+1]={0}, ys[ARC_STEPS+1]={1};
    for (unsigned i=1;i<=ARC_STEPS;i++) {
        ys[i]=pow(fmax(0,1-pow(diag*i/ARC_STEPS,r)),1/r);
        run[i]=run[i-1]+hypot(diag/ARC_STEPS,ys[i]-ys[i-1]);
    }
    unsigned j=1;
    for (uint32_t i=1;i<=m->seg/2;i++) {
        double d=2*run[ARC_STEPS]*i/m->seg;
        while (run[j]<d) j++;
        double t=(d-run[j-1])/(run[j]-run[j-1]);
        double x=diag*(j-1+t)/ARC_STEPS, y=ys[j-1]+t*(ys[j]-ys[j-1]);
        m->a[i]=m->b[m->seg-i]=1-x;
        m->b[i]=m->a[m->seg-i]=1-y;
    }
}

/* Two face-plane offset lines meet at each replacement corner. Clamp a
 * single width for this object before any offset face edge reverses. */
static int offsets(Work *m,uint32_t nc) {
    for (uint32_t i=0;i<nc;i++) {
        Half *h=&m->half[i];
        int incoming=m->half[h->prev].selected;
        if (!h->selected && !incoming) continue;
        V a=unit(sub(point(m,i),point(m,h->prev))), b=unit(sub(point(m,h->next),point(m,i)));
        V n=m->faces[h->face].normal, ia=cross(n,a), ib=cross(n,b);
        double ca=dot(ia,ib), s=dot(a,ib);
        if (fabs(s)<1e-8) {
            if (h->selected!=incoming || ca<0.99) return 0;
            h->delta=ia;
        } else {
            h->delta=add(mul(ia,incoming),mul(a,(h->selected-ca*incoming)/s));
        }
    }
    for (uint32_t i=0;i<nc;i++) {
        uint32_t j=m->half[i].next;
        V edge=sub(point(m,j),point(m,i));
        double len=length(edge);
        double shrink=dot(sub(m->half[i].delta,m->half[j].delta),edge);
        // Leave a sub-pixel margin so a limiting face does not collapse
        // when its vertices are rounded to float32 again in world space.
        if (shrink>0) m->width=fmin(m->width,(1-1e-6)*len*len/shrink);
    }
    return 1;
}

/* In a cross section, the two untrimmed face planes meet on the old
 * edge. Use that intersection at each end, including the axial slip of
 * the inset corner when several incident edges have been selected. */
static V profile_control(const Work *m,uint32_t h,V p,V q) {
    V v=point(m,h), e=unit(sub(point(m,m->half[h].next),v));
    double tp=dot(sub(p,v),e),tq=dot(sub(q,v),e);
    return add(v,mul(e,(tp+tq)*0.5));
}
static V arc(const Work *m,uint32_t h,V p,V q,uint32_t j) {
    if (j==0) return p;
    if (j==m->seg) return q;
    V c=profile_control(m,h,p,q);
    return add(add(mul(p,m->a[j]),mul(q,m->b[j])),mul(c,1-m->a[j]-m->b[j]));
}
static int strips(Output *o,const Work *m,uint32_t nc) {
    for (uint32_t i=0;i<nc;i++) {
        const Half *h=&m->half[i];
        uint32_t t=h->twin;
        if (!h->selected || i>t) continue;
        uint32_t j=h->next,k=m->half[t].next;
        V a=inset(m,i),b=inset(m,j),c=inset(m,k),d=inset(m,t);
        for (uint32_t s=0;s<m->seg;s++) {
            V p[4]={arc(m,t,d,b,m->seg-s),arc(m,i,a,c,s),
                    arc(m,i,a,c,s+1),arc(m,t,d,b,m->seg-s-1)};
            uint32_t refs[4];
            // With two strips each belongs to the face on its side of the
            // midpoint. Only odd profiles need a tie-break for a middle strip.
            int use_first=s<m->seg/2 || ((m->seg&1) && s==m->seg/2 && h->vertex>m->half[j].vertex);
            refs[0]=refs[3]=use_first ? j : t;
            refs[1]=refs[2]=use_first ? i : k;
            int32_t mat=m->material>=0 ? m->material : m->faces[use_first ? h->face : m->half[t].face].slot;
            if (!emit(o,m,p,refs,4,mat)) return 0;
        }
    }
    return 1;
}

/* A trihedral right-angle round has a spherical patch with its three
 * great-circle boundaries fixed by the strips. Two segments meet at one
 * common center; odd segment counts leave a central triangle. */
static int spherical_cap(Output *o,const Work *m,const uint32_t *ids) {
    if (m->profile!=0.5) return -1;
    V a[3], e[3], p=point(m,ids[0]);
    for (unsigned i=0;i<3;i++) {
        a[i]=inset(m,ids[i]);
        e[i]=unit(sub(point(m,m->half[ids[i]].next),p));
    }
    if (fabs(dot(e[0],e[1]))>1e-5 || fabs(dot(e[1],e[2]))>1e-5 || fabs(dot(e[2],e[0]))>1e-5) return -1;
    V center=add(p,mul(add(add(e[0],e[1]),e[2]),m->width));
    V apex={0,0,0};
    if (m->seg==2) {
        V r=sub(p,center);
        apex=add(center,mul(unit(r),m->width));
    }
    V grid[3][3][3];
    unsigned n=m->seg/2;
    for (unsigned i=0;i<3;i++) {
        unsigned prev=(i+2)%3,next=(i+1)%3;
        for (unsigned u=0;u<=n;u++) for (unsigned v=0;v<=n;v++) {
            if (v==0) grid[i][u][v]=arc(m,ids[prev],a[prev],a[i],m->seg-u);
            else if (u==0) grid[i][u][v]=arc(m,ids[i],a[i],a[next],v);
            else if (m->seg==2) grid[i][u][v]=apex;
            else {
                double x=(1-m->a[u])/(1-m->b[u]), y=(1-m->a[v])/(1-m->b[v]);
                V r=add(add(sub(a[i],center),mul(sub(a[prev],center),x)),mul(sub(a[next],center),y));
                grid[i][u][v]=add(center,mul(unit(r),m->width));
            }
        }
        for (unsigned u=0;u<n;u++) for (unsigned v=0;v<n;v++) {
            V f[]={grid[i][u][v],grid[i][u+1][v],grid[i][u+1][v+1],grid[i][u][v+1]};
            if (!cap_face(o,m,f,4,ids[i])) return 0;
        }
    }
    if (m->seg==2) return 1;
    for (unsigned i=0;i<3;i++) {
        unsigned j=(i+1)%3;
        for (unsigned s=0;s<n;s++) {
            V f[]={grid[i][s][n],grid[i][s+1][n],grid[j][n][s+1],grid[j][n][s]};
            if (!cap_face(o,m,f,4,ids[i])) return 0;
        }
    }
    V f[]={grid[0][n][n],grid[2][n][n],grid[1][n][n]};
    return cap_face(o,m,f,3,ids[0]);
}

/* A supported vertex has one cycle or one boundary-to-boundary chain.
 * Check before emission: an open fan must not hide a disconnected closed
 * fan at the same vertex and cause its bevel cap to be skipped. */
static int connected_fans(const Work *m,uint32_t nv) {
    for (uint32_t v=0;v<nv;v++) {
        uint32_t head=m->head[v], start=head, total=0, boundaries=0;
        if (head==NONE) continue;
        for (uint32_t i=head;i!=NONE;i=m->half[i].spoke) {
            total++;
            if (m->half[i].twin==NONE) {
                if (++boundaries>1) return 0;
                start=i;
            }
        }
        uint32_t i=start;
        for (uint32_t k=0;k<total;k++) {
            if (i==NONE || (k && i==start)) return 0;
            i=m->half[m->half[i].prev].twin;
        }
        if (i!=(boundaries ? NONE : start)) return 0;
    }
    return 1;
}

/* Follow ordered vertex fans, never weld by position. Open border strips
 * terminate rather than inventing a back face. At a closed mixed-valence
 * junction the oriented profile rim bounds a local patch. */
static int junctions(Output *o,const Work *m,uint32_t nv) {
    for (uint32_t v=0;v<nv;v++) {
        uint32_t start=m->head[v], total=0, selected=0;
        int open=0;
        for (uint32_t i=start;i!=NONE;i=m->half[i].spoke) {
            total++;
            selected+=m->half[i].selected!=0;
            open |= m->half[i].twin==NONE;
        }
        if (!selected || open) continue;
        if (total>FAN_MAX) return -1;
        uint32_t ids[FAN_MAX], i=start;
        for (uint32_t k=0;k<total;k++) {
            if (i==NONE || (k && i==start) || m->half[i].twin==NONE) return -1;
            ids[k]=i;
            i=m->half[m->half[i].twin].next;
        }
        if (i!=start) return -1;
        if (total==3 && selected==3) {
            int result=spherical_cap(o,m,ids);
            if (result>=0) { if (!result) return 0; continue; }
        }
        V rim[FAN_MAX*PROFILE_MAX], center={0,0,0};
        uint32_t src[FAN_MAX*PROFILE_MAX], size=0;
        for (uint32_t k=0;k<total;k++) {
            uint32_t h=ids[k], next=ids[(k+1)%total];
            V a=inset(m,h),b=inset(m,next);
            uint32_t n=m->half[h].selected ? m->seg : 1;
            for (uint32_t s=0;s<n;s++) {
                V q=n==1 ? a : arc(m,h,a,b,s);
                if (size && length(sub(rim[size-1],q))<=m->width*1e-9) continue;
                center=add(center,q);
                rim[size]=q;
                src[size++]=h;
            }
        }
        if (size<3) continue;
        center=mul(center,1.0/size);
        for (uint32_t k=0;k<size;k++) {
            V p[]={rim[(k+1)%size],rim[k],center};
            if (length(cross(sub(p[1],p[0]),sub(p[2],p[0])))<=m->width*m->width*1e-9) continue;
            if (!cap_face(o,m,p,3,src[k])) return 0;
        }
    }
    return 1;
}

void bf_bevel_free(uint64_t handle) {
    Output *o=(Output *)(uintptr_t)handle;
    if (o) { free(o->corners); free(o->faces); free(o); }
}

/* layout: vertices, corners, faces, XYZ offset/stride, corner offset/stride,
 * face boundary offset, material offset/stride, UV offset/stride, output limits.
 * UINT64_MAX denotes a missing material/UV span; stride zero is constant. */
uint64_t bf_bevel_new(const uint8_t *data,size_t size,const uint64_t *l,size_t nl,
                      const double *p,size_t np,uint32_t seg,int32_t material) {
    if (nl!=14 || np!=3 || (seg!=2 && seg!=3 && seg!=5) || !(p[0]>0) || !(p[1]>=0 && p[1]<=3.141593) ||
        !(p[2]>=0.05 && p[2]<=0.95)) return 3;
    if (!l[0] || !l[1] || !l[2] || l[2]>l[1]/3 || l[0]>1000000 || l[1]>1000000 ||
        l[12]>8000000 || l[13]>20000000) return 2;
    uint32_t nv=(uint32_t)l[0],nc=(uint32_t)l[1],nf=(uint32_t)l[2];
    if (!span(size,l[3],l[4]?nv:1,12) || !span(size,l[5],l[6]?nc:1,4) || !span(size,l[7],nf+1,4) ||
        (l[8]!=UINT64_MAX && !span(size,l[8],l[9]?nf:1,4)) ||
        (l[10]!=UINT64_MAX && !span(size,l[10],l[11]?nc:1,8)) ||
        (l[4]!=0 && l[4]!=12) || (l[6]!=0 && l[6]!=4) || (l[9]!=0 && l[9]!=4) ||
        (l[11]!=0 && l[11]!=8)) return 3;
    if (load(data+l[7])!=0 || load(data+l[7]+4*nf)!=nc) return 3;
    uint64_t result=2;
    Work m={.src_uv=l[10]==UINT64_MAX ? NULL : data+l[10],.uv_stride=(uint32_t)l[11],
            .width=p[0],.profile=p[2],.material=material,.seg=seg};
    Output *o=calloc(1,sizeof(*o));
    Key *keys=malloc((size_t)nc*sizeof(*keys));
    m.vertices=malloc((size_t)nv*sizeof(*m.vertices));
    m.half=calloc(nc,sizeof(*m.half));
    m.faces=malloc((size_t)nf*sizeof(*m.faces));
    m.head=malloc((size_t)nv*sizeof(*m.head));
    if (!o || !keys || !m.vertices || !m.half || !m.faces || !m.head) goto done;
    o->max_corners=l[12];
    o->max_triangles=l[13];
    o->uv=m.src_uv!=NULL;
    for (uint32_t i=0;i<nv;i++) {
        const uint8_t *s=data+l[3]+l[4]*i;
        V v={read_f(s),read_f(s+4),read_f(s+8)};
        if (!isfinite(v.x) || !isfinite(v.y) || !isfinite(v.z)) { result=3; goto done; }
        m.vertices[i]=v;
        m.head[i]=NONE;
    }
    for (uint32_t i=0,first=0;i<nf;i++) {
        uint32_t end=load(data+l[7]+4*(i+1));
        if (end<first+3 || end>nc) { result=3; goto done; }
        if (end-first>512) { result=1; goto done; }
        V normal={0,0,0};
        for (uint32_t h=first;h<end;h++) {
            uint32_t next=h+1==end?first:h+1,prev=h==first?end-1:h-1;
            uint32_t a=load(data+l[5]+l[6]*h), b=load(data+l[5]+l[6]*next);
            if (a>=nv || b>=nv) { result=3; goto done; }
            m.half[h]=(Half){.vertex=a,.face=i,.next=next,.prev=prev,.twin=NONE,.spoke=m.head[a]};
            m.head[a]=h;
            keys[h]=(Key){a<b?a:b,a<b?b:a,h};
        }
        V origin=point(&m,first);
        for (uint32_t h=first+1;h+1<end;h++)
            normal=add(normal,cross(sub(point(&m,h),origin),sub(point(&m,h+1),origin)));
        int32_t slot=l[8]==UINT64_MAX ? 0 : (int32_t)load(data+l[8]+l[9]*i);
        m.faces[i]=(Face){unit(normal),first,end,slot};
        first=end;
    }
    qsort(keys,nc,sizeof(*keys),edge_order);
    double threshold=cos(p[1]);
    uint32_t selected=0;
    for (uint32_t i=0,j;i<nc;i=j) {
        Key a=keys[i];
        for (j=i+1;j<nc && keys[j].lo==a.lo && keys[j].hi==a.hi;j++) {}
        if (j!=i+2 || a.lo==a.hi) continue;
        Half *h=&m.half[a.h], *t=&m.half[keys[i+1].h];
        if (h->vertex==t->vertex || h->face==t->face) continue;
        h->twin=keys[i+1].h;
        t->twin=a.h;
        V x=m.faces[h->face].normal,y=m.faces[t->face].normal;
        if (dot(x,x)>0 && dot(y,y)>0 && dot(x,y)<threshold) {
            h->selected=t->selected=1;
            selected++;
        }
    }
    free(keys);
    keys=NULL;
    if (!selected) { result=0; goto done; }
    if (!connected_fans(&m,nv) || !offsets(&m,nc)) { result=1; goto done; }
    profile(&m);
    for (uint32_t i=0;i<nf;i++) {
        Face f=m.faces[i];
        V coords[512];
        uint32_t refs[512];
        for (uint32_t j=f.first;j<f.end;j++) {
            coords[j-f.first]=inset(&m,j);
            refs[j-f.first]=j;
        }
        if (!emit(o,&m,coords,refs,f.end-f.first,f.slot)) goto done;
    }
    if (!strips(o,&m,nc)) goto done;
    int caps=junctions(o,&m,nv);
    if (caps<=0) { result=caps<0 ? 1 : 2; goto done; }
    result=(uint64_t)(uintptr_t)o;
    o=NULL;
done:
    free(keys);
    free(m.vertices);
    free(m.half);
    free(m.faces);
    free(m.head);
    bf_bevel_free((uint64_t)(uintptr_t)o);
    return result;
}

uint64_t bf_bevel_counts(uint64_t handle) {
    const Output *o=(const Output *)(uintptr_t)handle;
    return (uint64_t)o->nf<<32 | o->nc;
}

/* Flat geometry spans, matching MeshTopology. The handle never escapes mesh
 * preparation; the caller owns the renderer-facing bytes. */
uint32_t bf_bevel_copy(uint64_t handle,uint8_t *b,size_t n) {
    const Output *o=(const Output *)(uintptr_t)handle;
    size_t indices=(size_t)o->nc*12, offsets=indices+(size_t)o->nc*4;
    size_t slots=offsets+(size_t)(o->nf+1)*4, uv=slots+(size_t)o->nf*4;
    if (n!=uv+(o->uv ? (size_t)o->nc*8 : 0)) return 0;
    store(b+offsets,0);
    for (uint32_t i=0;i<o->nc;i++) {
        for (unsigned k=0;k<3;k++) store_f(b+12*i+4*k,o->corners[i].p[k]);
        store(b+indices+4*i,i);
        if (o->uv) for (unsigned k=0;k<2;k++) store_f(b+uv+8*i+4*k,o->corners[i].uv[k]);
    }
    for (uint32_t i=0;i<o->nf;i++) {
        store(b+offsets+4*(i+1),o->faces[i].end);
        store(b+slots+4*i,(uint32_t)o->faces[i].slot);
    }
    return 1;
}
