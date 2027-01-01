/* Shared host and CUDA tracing math. Include after the scalar math and preview headers. */
#ifdef __CUDACC__
#define BF_TRACE static __device__
#else
#define BF_TRACE static
#endif
typedef struct { size_t attempts_left, bytes_left, pixel_work_left; } DecodeWork;
#define PI 3.14159265358979323846f
#define TRI_LIMIT 4000000u
#define MATERIAL_LIMIT 32768u
#define LIGHT_LIMIT 256u
#define TEXTURE_LIMIT BF_PREVIEW_TEXTURE_LIMIT
#define TEXELS_LIMIT BF_PREVIEW_TEXELS_LIMIT
#define LEAF 6u
#define BUILD_DEPTH 40u
#define THREAD_LIMIT 64
#define ROW_BATCH 4u

typedef struct { float x, y, z; } V;
BF_TRACE V v(float x, float y, float z) { return (V){x,y,z}; }
BF_TRACE V add(V a,V b) { return v(a.x+b.x,a.y+b.y,a.z+b.z); }
BF_TRACE V sub(V a,V b) { return v(a.x-b.x,a.y-b.y,a.z-b.z); }
BF_TRACE V scale(V a,float s) { return v(a.x*s,a.y*s,a.z*s); }
BF_TRACE V mul(V a,V b) { return v(a.x*b.x,a.y*b.y,a.z*b.z); }
#ifdef __CUDACC__
/* Match the reference Clang/x86 FMA order at path-sensitive operations.
 * Keep --fmad=false elsewhere: contracting across vector helpers also
 * shifts rays near shared edges and can change later RNG consumption. */
BF_TRACE float dot(V a,V b) { return __fmaf_rn(a.z,b.z,__fmaf_rn(a.x,b.x,a.y*b.y)); }
BF_TRACE V cross(V a,V b) {
    return v(__fmaf_rn(a.y,b.z,-a.z*b.y),__fmaf_rn(a.z,b.x,-a.x*b.z),__fmaf_rn(a.x,b.y,-a.y*b.x));
}
#else
BF_TRACE float dot(V a,V b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
BF_TRACE V cross(V a,V b) { return v(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x); }
#endif
BF_TRACE V unit(V a) { float q=dot(a,a); return q>0 && isfinite(q)?scale(a,1/sqrtf(q)):v(0,0,0); }
BF_TRACE V lo(V a,V b) { return v(fminf(a.x,b.x),fminf(a.y,b.y),fminf(a.z,b.z)); }
BF_TRACE V hi(V a,V b) { return v(fmaxf(a.x,b.x),fmaxf(a.y,b.y),fmaxf(a.z,b.z)); }
BF_TRACE float axis(V a,unsigned i) { return i==0?a.x:i==1?a.y:a.z; }
BF_TRACE float sat(float x) { return fmaxf(0,fminf(1,x)); }
BF_TRACE V from(const double *a) { return v((float)a[0],(float)a[1],(float)a[2]); }
BF_TRACE int bounded(const double *a,size_t n,double cap) {
    for (size_t i=0;i<n;++i) if (!isfinite(a[i]) || fabs(a[i])>cap) return 0;
    return 1;
}

typedef struct { V p, ab, ac; float uv[6]; uint32_t m; } Tri;
typedef struct { double origin[3]; uint32_t track, translate; } MotionTri;
typedef struct { V lo,hi; uint32_t first,count,right; } Node;
typedef struct { V base, emission; float rough, metal; uint32_t tex; } Mat;
typedef struct { V p, n, u, w, power; float area; uint8_t kind, disk; } Light;
typedef struct { unsigned char *rgb; int w,h; } Tex;
typedef struct {
    Tri *tri; uint32_t nt, ct;
    MotionTri *motion; uint32_t cmotion, tracks, active_track;
    uint32_t active_translate;
    uint8_t *hidden;
    int any_hidden;
    double motion_extrema[6];
    uint32_t motion_limit;
    Node *nodes; uint32_t nn, cn;
    Mat *mat; uint32_t nm, cm;
    Light lights[LIGHT_LIMIT]; uint32_t nl;
    Tex tex[TEXTURE_LIMIT]; uint32_t nx, texels;
    int limited_decode_work, strict_decode;
    DecodeWork decode_work;
    float srgb[256];
    int tint_textures;
} Scene;
BF_TRACE int triangle_hidden(const Scene *s,uint32_t i) {
    return s->hidden[s->motion[i].track]!=0;
}
typedef struct { V o,d,inv; float min,max; } Ray;
typedef struct { float t,u,v; uint32_t tri; } Hit;
BF_TRACE Ray ray(V o,V d,float min,float max) { return (Ray){o,d,v(1/d.x,1/d.y,1/d.z),min,max}; }
BF_TRACE int slab(float o,float d,float inv,float a,float b,float *t0,float *t1) {
    if (fabsf(d)<1e-30f) return o>=a && o<=b;
    float x=(a-o)*inv,y=(b-o)*inv;
    float l=x<y?x:y,h=x<y?y:x;
    if (l>*t0) *t0=l;
    if (h<*t1) *t1=h;
    return *t0<=*t1;
}
BF_TRACE float bounds(const Node *n,const Ray *r,float t) {
    if (n->lo.x>n->hi.x) return INFINITY; // no visible triangles in the subtree
    float lo=r->min;
    if (slab(r->o.x,r->d.x,r->inv.x,n->lo.x,n->hi.x,&lo,&t) &&
        slab(r->o.y,r->d.y,r->inv.y,n->lo.y,n->hi.y,&lo,&t) &&
        slab(r->o.z,r->d.z,r->inv.z,n->lo.z,n->hi.z,&lo,&t)) return lo;
    return INFINITY;
}
BF_TRACE int triangle(const Tri *t,const Ray *r,Hit *h,uint32_t i) {
    V p=cross(r->d,t->ac);
    float det=dot(t->ab,p);
    if (fabsf(det)<1e-18f) return 0;
    float inv=1/det;
    V a=sub(r->o,t->p);
    float u=dot(a,p)*inv;
    if (u<0 || u>1) return 0;
    V q=cross(a,t->ab);
    float b=dot(r->d,q)*inv;
    if (b<0 || u+b>1) return 0;
    float distance=dot(t->ac,q)*inv;
    if (distance<r->min || distance>=h->t) return 0;
    *h=(Hit){distance,u,b,i}; return 1;
}
BF_TRACE int trace(const Scene *s,Ray r,Hit *h,int any) {
    if (!s->nn) return 0;
    struct Work { uint32_t i; float near; } stack[BUILD_DEPTH+2];
    unsigned depth=0;
    stack[depth++]=(struct Work){0,bounds(&s->nodes[0],&r,r.max)};
    h->t=r.max; h->tri=UINT32_MAX;
    while (depth) {
        struct Work w=stack[--depth];
        if (w.near>=h->t) continue;
        const Node *b=&s->nodes[w.i];
        if (b->count) {
            for (uint32_t i=b->first;i<b->first+b->count;++i) {
                if (s->any_hidden && triangle_hidden(s,i)) continue;
                if (triangle(&s->tri[i],&r,h,i) && any) return 1;
            }
        } else {
            struct Work a={b->first,bounds(&s->nodes[b->first],&r,h->t)};
            struct Work z={b->right,bounds(&s->nodes[b->right],&r,h->t)};
            if (a.near>z.near) { struct Work q=a; a=z; z=q; }
            if (z.near<h->t) stack[depth++]=z;
            if (a.near<h->t) stack[depth++]=a;
        }
    }
    return h->tri!=UINT32_MAX;
}

BF_TRACE uint32_t hash(uint32_t x) { x^=x>>16; x*=0x7feb352du; x^=x>>15; x*=0x846ca68bu; return x^(x>>16); }
BF_TRACE float sample(uint32_t *rng) { *rng+=0x9e3779b9u; return (hash(*rng)>>8)*0x1p-24f; }
BF_TRACE V mix(V a,V b,float t) { return add(scale(a,1-t),scale(b,t)); }
BF_TRACE V texel(const Scene *s,const Tex *t,int x,int y) {
    x=(x%t->w+t->w)%t->w; y=(y%t->h+t->h)%t->h;
    const uint8_t *p=t->rgb+3*((size_t)y*t->w+x);
    return v(s->srgb[p[0]],s->srgb[p[1]],s->srgb[p[2]]);
}
/* Inputs are Blender UV. Packed decoder rows are top-first; flip V here only. */
BF_TRACE V sample_uv(const Scene *s,const Tex *t,float u,float y) {
    u=(u-floorf(u))*t->w-.5f; y=(1-y+floorf(y))*t->h-.5f;
    int a=(int)floorf(u),b=(int)floorf(y);
    return mix(mix(texel(s,t,a,b),texel(s,t,a+1,b),u-a),mix(texel(s,t,a,b+1),texel(s,t,a+1,b+1),u-a),y-b);
}
BF_TRACE V sample_texture(const Scene *s,const Tex *t,const Tri *tri,const Hit *h) {
    float k=1-h->u-h->v;
    float u=k*tri->uv[0]+h->u*tri->uv[2]+h->v*tri->uv[4];
    float y=k*tri->uv[1]+h->u*tri->uv[3]+h->v*tri->uv[5];
    return sample_uv(s,t,u,y);
}

/* Direct illumination uses shadow rays and matching area-geometry terms.
 * Indirect illumination samples a diffuse/GGX mixture; area lamps are sampled
 * analytically at each hit (not intersectable geometry, no double counting). */
BF_TRACE float distribution(float nh,float a2) {
#ifdef __CUDACC__
    /* One rounding after the squared half-angle, as on the reference CPU.
     * A one-ulp shift here also affects throughput via the mixture PDF. */
    float k=__fmaf_rn(nh*nh,a2-1,1.0f);
#else
    float k=nh*nh*(a2-1)+1;
#endif
    return a2/(PI*k*k);
}
BF_TRACE float mask(float cosine,float a2) {
    return 2*cosine/(cosine+sqrtf(a2+(1-a2)*cosine*cosine));
}
BF_TRACE V bsdf(V n,V wo,V wi,V base,float metal,float a2,float nv,float nl,float *pdf) {
    V h=unit(add(wo,wi));
    float nh=sat(dot(n,h)), vh=sat(dot(wo,h));
    if (vh<=0 || nv<=0 || nl<=0) { *pdf=0; return v(0,0,0); }
    float f=1-vh; f=f*f*f*f*f;
    V f0=mix(v(.04f,.04f,.04f),base,metal), fr=mix(f0,v(1,1,1),f);
    float d=distribution(nh,a2), g=mask(nl,a2)*mask(nv,a2);
    float spec_prob=.35f+.55f*metal;
    *pdf=(1-spec_prob)*nl/PI+spec_prob*d*nh/(4*vh);
    return add(scale(mul(base,sub(v(1,1,1),fr)),(1-metal)/PI),scale(fr,d*g/(4*nl*nv)));
}
#ifdef __CUDACC__
/* Only for sampled azimuths in [0,2*pi]. Match the reference glibc float
 * approximation, not correctly rounded sin/cos: even one ulp can shift a
 * second hit enough to amplify a nearby point light's inverse-square term.
 * Coefficients from Arm optimized-routines v23.01 math/sincosf_data.c (MIT).
 * Copyright (c) 2018-2019, Arm Limited.
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE. */
BF_TRACE void bounce_sincos(float az,float *sn,float *cs) {
    int q=__double2int_rn((double)az*0x1.45f306dc9c883p-1);
    double x=(double)az-q*0x1.921fb54442d18p0;
    double z=x*x;
    double s=x+x*z*(-0x1.555545995a603p-3+z*(0x1.1107605230bc4p-7-z*0x1.994eb3774cf24p-13));
    double c=1+z*(-0x1.ffffffd0c621cp-2+z*(0x1.55553e1068f19p-5+
             z*(-0x1.6c087e89a359dp-10+z*0x1.99343027bf8c3p-16)));
    double sine=q&1?c:s, cosine=q&1?s:c;
    *sn=(float)((q&2)?-sine:sine);
    *cs=(float)(((q+1)&2)?-cosine:cosine);
}
#endif
BF_TRACE V hemisphere(V n,float az,float cos_theta) {
    V t=unit(cross(fabsf(n.z)<.9f?v(0,0,1):v(0,1,0),n));
    V b=cross(n,t);
#ifdef __CUDACC__
    float r=sqrtf(fmaxf(0,__fmaf_rn(-cos_theta,cos_theta,1.0f)));
    float sn,cs;
    bounce_sincos(az,&sn,&cs);
    return unit(add(scale(n,cos_theta),add(scale(t,r*cs),scale(b,r*sn))));
#else
    float r=sqrtf(fmaxf(0,1-cos_theta*cos_theta));
    return unit(add(scale(n,cos_theta),add(scale(t,r*cosf(az)),scale(b,r*sinf(az)))));
#endif
}
BF_TRACE V direct(const Scene *s,V pos,V n,V wo,V base,float metal,float a2,float nv,uint32_t *rng) {
    V out=v(0,0,0);
    for (uint32_t i=0;i<s->nl;++i) {
        const Light *l=&s->lights[i];
        V wi=l->n;
        float max=FLT_MAX, falloff=1;
        if (l->kind!=1) {
            V q=l->p;
            if (l->kind==4) {
                float x=sample(rng), y=sample(rng);
                if (l->disk) { float r=.5f*sqrtf(x), az=2*PI*y; x=.5f+r*cosf(az); y=.5f+r*sinf(az); }
                q=add(q,add(scale(l->u,x-.5f),scale(l->w,y-.5f)));
            }
            wi=sub(q,pos);
            float d2=dot(wi,wi);
            if (d2<1e-12f) continue;
            float d=sqrtf(d2);
            wi=scale(wi,1/d); max=d; falloff=1/d2;
            /* Light emits along local -Z; wi points back toward the light. */
            if (l->kind==4) falloff*=fmaxf(0,dot(l->n,wi))*l->area;
        }
        float nl=dot(n,wi);
        if (nl<=0 || falloff<=0) continue;
        Hit shadow;
        if (trace(s,ray(pos,wi,0,max),&shadow,1)) continue;
        float unused;
        V f=bsdf(n,wo,wi,base,metal,a2,nv,nl,&unused);
        out=add(out,scale(mul(f,l->power),nl*falloff));
    }
    return out;
}
typedef struct {
    V low,high;
    double from_min,from_max,to_min,to_max,stop_low,stop_high;
    float power;
    int gradient;
} Environment;

BF_TRACE Environment environment(const double *a) {
    return (Environment){from(a),from(a+3),a[6],a[7],a[8],a[9],a[10],a[11],(float)a[12],a[13]==1};
}

BF_TRACE V environment_radiance(const Environment *e,V direction) {
    if (!e->gradient) return e->low;
    /* Cycles initializes the World shading normal as -ray.D. The clamped
     * linear Map Range feeds an RGB linear Color Ramp, then Background. */
    double t=(-direction.z-e->from_min)/(e->from_max-e->from_min);
    double mapped=e->to_min+fmin(1.0,fmax(0.0,t))*(e->to_max-e->to_min);
    float fac=(float)fmin(1.0,fmax(0.0,(mapped-e->stop_low)/(e->stop_high-e->stop_low)));
    V color=scale(mix(e->low,e->high,fac),e->power);
    return v(fminf(1e6f,fmaxf(0,color.x)),fminf(1e6f,fmaxf(0,color.y)),fminf(1e6f,fmaxf(0,color.z)));
}

BF_TRACE V path(const Scene *s,Ray r,unsigned depth,const Environment *env,const Environment *background,uint32_t *rng) {
    V total=v(0,0,0), beta=v(1,1,1);
    for (unsigned bounce=0;bounce<depth;++bounce) {
#ifdef __CUDACC__
        atomicAdd(&ray_counts[bounce != 0],1ULL);
#endif
        Hit h;
        if (!trace(s,r,&h,0)) return add(total,mul(beta,environment_radiance(bounce?env:background,r.d)));
        const Tri *t=&s->tri[h.tri]; const Mat *m=&s->mat[t->m];
        V n=unit(cross(t->ab,t->ac)), wo=scale(r.d,-1);
        if (dot(n,wo)<0) n=scale(n,-1);
        float nv=dot(n,wo);
        if (nv<=0) break;
        V base=m->tex?sample_texture(s,&s->tex[m->tex-1],t,&h):m->base;
        if (m->tex && s->tint_textures) base=mul(base,m->base);
        V p=add(r.o,scale(r.d,h.t));
        float eps=fmaxf(1e-5f,8*FLT_EPSILON*fmaxf(fabsf(p.x),fmaxf(fabsf(p.y),fabsf(p.z))));
        p=add(p,scale(n,eps));
        float rough2=m->rough*m->rough,a2=rough2*rough2;
        total=add(total,mul(beta,add(m->emission,direct(s,p,n,wo,base,m->metal,a2,nv,rng))));
        /* The last escape still contributes environment, but no extra surface bounce. */
        float pick=sample(rng), az=2*PI*sample(rng), u=sample(rng);
        V wi;
        if (pick<.35f+.55f*m->metal) {
#ifdef __CUDACC__
            V half=hemisphere(n,az,sqrtf((1-u)/__fmaf_rn(a2-1,u,1.0f)));
#else
            V half=hemisphere(n,az,sqrtf((1-u)/(1+(a2-1)*u)));
#endif
            wi=sub(scale(half,2*dot(half,wo)),wo);
        } else wi=hemisphere(n,az,sqrtf(1-u));
        float nl=dot(n,wi), pdf;
        if (nl<=0) break;
        V f=bsdf(n,wo,wi,base,m->metal,a2,nv,nl,&pdf);
        if (pdf<=0 || !isfinite(pdf)) break;
        beta=mul(beta,scale(f,nl/pdf));
        if (bounce>=2) {
            float survival=fmaxf(.05f,fminf(.95f,fmaxf(beta.x,fmaxf(beta.y,beta.z))));
            if (sample(rng)>=survival) break;
            beta=scale(beta,1/survival);
        }
        r=ray(p,wi,0,FLT_MAX);
        if (bounce+1==depth) {
            /* Use just BSDF-sampled escape (no second environment estimate). */
            V light=environment_radiance(env,r.d);
            if ((light.x || light.y || light.z) && !trace(s,r,&h,1)) total=add(total,mul(beta,light));
        }
    }
    return total;
}
#undef BF_TRACE
