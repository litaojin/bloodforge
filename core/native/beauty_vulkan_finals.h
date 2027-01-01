/* Included once by beauty.c. Scene stays private to the SDK-free core. */
#include "vulkan_finals_abi.h"

#ifdef __linux__
static int vkf_fd=-1;
static void *vkf_module, *vkf_context;
static VkfCloseV1 *vkf_close;
static VkfRenderV1 *vkf_render;
static VkfRenderPointV1 *vkf_render_point;
static VkfRenderTextureV1 *vkf_render_texture;
static VkfRenderDirectionalV1 *vkf_render_directional;
static VkfRenderDirectionalTextureV1 *vkf_render_directional_texture;
static VkfRenderMixedV1 *vkf_render_mixed;
static VkfRenderMixedTextureV1 *vkf_render_mixed_texture;
static VkfRenderDiskV1 *vkf_render_disk;
static VkfRenderDiskTextureV1 *vkf_render_disk_texture;
static VkfRenderDiskDirectionalV1 *vkf_render_disk_directional;
static VkfRenderDiskDirectionalTextureV1 *vkf_render_disk_directional_texture;
#endif

void bf_vk_finals_close(void) {
#ifdef __linux__
    if (vkf_context) vkf_close(vkf_context);
    if (vkf_module) dlclose(vkf_module);
    if (vkf_fd>=0) close(vkf_fd);
    vkf_fd=-1;
    vkf_context=NULL; vkf_module=NULL; vkf_close=NULL; vkf_render=NULL; vkf_render_point=NULL; vkf_render_texture=NULL;
    vkf_render_directional=NULL; vkf_render_directional_texture=NULL;
    vkf_render_mixed=NULL; vkf_render_mixed_texture=NULL;
    vkf_render_disk=NULL; vkf_render_disk_texture=NULL;
    vkf_render_disk_directional=NULL; vkf_render_disk_directional_texture=NULL;
#endif
}

static uint32_t vkf_open(uint32_t software,uint32_t point,int directional,int disk,const Scene *textured,uint8_t *revision,size_t size) {
#ifdef __linux__
    if (vkf_fd>=0 || size!=BF_VKF_REVISION || software>1 || point>1) return 0;
    VkfImage images[BF_VKF_TEXTURES];
    if (textured) {
        if (!textured->tint_textures || !textured->nx || textured->nx>BF_VKF_TEXTURES || textured->texels>BF_VKF_TEXELS) {
            fprintf(stderr,"Vulkan finals: texture atlas limit (256 images, 1048576 total texels) exceeded\n");
            return 0;
        }
        for (uint32_t i=0;i<textured->nx;i++) {
            const Tex *t=&textured->tex[i];
            if (!t->rgb || t->w<=0 || t->h<=0) return 0;
            images[i]=(VkfImage){t->rgb,(uint32_t)t->w,(uint32_t)t->h};
        }
    }
    char path[4096], fdpath[64];
    const char file[]="bloodforge-vulkan-finals-v1.so";
    ssize_t len=readlink("/proc/self/exe",path,sizeof path);
    if (len<=0 || (size_t)len>=sizeof path) return 0;
    path[len]=0;
    char *slash=strrchr(path,'/');
    if (!slash || (size_t)(slash+1-path)+sizeof file>sizeof path) return 0;
    memcpy(slash+1,file,sizeof file);
    vkf_fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    struct stat st;
    if (vkf_fd<0 || fstat(vkf_fd,&st) || !S_ISREG(st.st_mode) || st.st_size<=0 || st.st_size>16777216) {
        fprintf(stderr,"Vulkan finals: missing or invalid adjacent %s\n",file);
        goto failed;
    }
    /* The checkpoint hashes this same open inode. Install modules by rename. */
    snprintf(fdpath,sizeof fdpath,"/proc/self/fd/%d",vkf_fd);
    vkf_module=dlopen(fdpath,RTLD_NOW|RTLD_LOCAL);
    if (!vkf_module) {
        fprintf(stderr,"Vulkan finals: cannot load module or dependencies: %s\n",dlerror());
        goto failed;
    }
    VkfOpenV1 *init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_v1");
    vkf_close=(VkfCloseV1 *)dlsym(vkf_module,"bf_vk_finals_close_v1");
    vkf_render=(VkfRenderV1 *)dlsym(vkf_module,"bf_vk_finals_render_v1");
    if (!init || !vkf_close || !vkf_render) {
        fprintf(stderr,"Vulkan finals: incompatible module ABI\n");
        goto failed;
    }
    const int mixed=point && directional;
    if (textured) {
        VkfOpenTextureV1 *open_texture;
        if (disk && directional) {
            open_texture=(VkfOpenTextureV1 *)dlsym(vkf_module,"bf_vk_finals_open_disk_directional_texture_v1");
            vkf_render_disk_directional_texture=(VkfRenderDiskDirectionalTextureV1 *)dlsym(vkf_module,"bf_vk_finals_render_disk_directional_texture_v1");
            if (!open_texture || !vkf_render_disk_directional_texture) {
                fprintf(stderr,"Vulkan finals: adjacent module does not support project disk and directional lights with textures; rebuild vulkan-finals-module\n");
                goto failed;
            }
        } else if (disk) {
            open_texture=(VkfOpenTextureV1 *)dlsym(vkf_module,"bf_vk_finals_open_disk_texture_v1");
            vkf_render_disk_texture=(VkfRenderDiskTextureV1 *)dlsym(vkf_module,"bf_vk_finals_render_disk_texture_v1");
            if (!open_texture || !vkf_render_disk_texture) {
                fprintf(stderr,"Vulkan finals: adjacent module does not support project disk lights with textures; rebuild vulkan-finals-module\n");
                goto failed;
            }
        } else if (mixed) {
            open_texture=(VkfOpenTextureV1 *)dlsym(vkf_module,"bf_vk_finals_open_mixed_texture_v1");
            vkf_render_mixed_texture=(VkfRenderMixedTextureV1 *)dlsym(vkf_module,"bf_vk_finals_render_mixed_texture_v1");
            if (!open_texture || !vkf_render_mixed_texture) {
                fprintf(stderr,"Vulkan finals: adjacent module does not support mixed project lights with textures; rebuild vulkan-finals-module\n");
                goto failed;
            }
        } else if (directional) {
            open_texture=(VkfOpenTextureV1 *)dlsym(vkf_module,"bf_vk_finals_open_directional_texture_v1");
            vkf_render_directional_texture=(VkfRenderDirectionalTextureV1 *)dlsym(vkf_module,"bf_vk_finals_render_directional_texture_v1");
            if (!open_texture || !vkf_render_directional_texture) {
                fprintf(stderr,"Vulkan finals: adjacent module does not support project directional lights with textures; rebuild vulkan-finals-module\n");
                goto failed;
            }
        } else {
            open_texture=(VkfOpenTextureV1 *)dlsym(vkf_module,"bf_vk_finals_open_texture_v1");
            vkf_render_texture=(VkfRenderTextureV1 *)dlsym(vkf_module,"bf_vk_finals_render_texture_v1");
            if (!open_texture || !vkf_render_texture) {
                fprintf(stderr,"Vulkan finals: adjacent module does not support project textures; rebuild vulkan-finals-module\n");
                goto failed;
            }
        }
        vkf_context=open_texture(software,revision,images,textured->nx,textured->srgb);
    } else if (disk && directional) {
        init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_disk_directional_v1");
        vkf_render_disk_directional=(VkfRenderDiskDirectionalV1 *)dlsym(vkf_module,"bf_vk_finals_render_disk_directional_v1");
        if (!init || !vkf_render_disk_directional) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support project disk and directional lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    } else if (disk) {
        init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_disk_v1");
        vkf_render_disk=(VkfRenderDiskV1 *)dlsym(vkf_module,"bf_vk_finals_render_disk_v1");
        if (!init || !vkf_render_disk) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support project disk lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    } else if (mixed) {
        init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_mixed_v1");
        vkf_render_mixed=(VkfRenderMixedV1 *)dlsym(vkf_module,"bf_vk_finals_render_mixed_v1");
        if (!init || !vkf_render_mixed) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support mixed project lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    } else if (directional) {
        init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_directional_v1");
        vkf_render_directional=(VkfRenderDirectionalV1 *)dlsym(vkf_module,"bf_vk_finals_render_directional_v1");
        if (!init || !vkf_render_directional) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support project directional lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    } else if (point) {
        vkf_render_point=(VkfRenderPointV1 *)dlsym(vkf_module,"bf_vk_finals_render_point_v1");
        if (!vkf_render_point) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support point lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    }
    if (!textured) vkf_context=init(software,revision);
    if (!vkf_context) goto failed;
    return (uint32_t)vkf_fd+1;
failed:
    bf_vk_finals_close();
#else
    (void)software; (void)point; (void)directional; (void)disk; (void)textured; (void)revision; (void)size;
    fprintf(stderr,"Vulkan finals: optional module is supported only on Linux\n");
#endif
    return 0;
}

uint32_t bf_vk_finals_open(uint32_t software,uint32_t point,uint8_t *revision,size_t size) {
    return vkf_open(software,point,0,0,NULL,revision,size);
}

uint32_t bf_vk_finals_open_directional(uint32_t software,uint8_t *revision,size_t size) {
    return vkf_open(software,0,1,0,NULL,revision,size);
}

uint32_t bf_vk_finals_open_texture(uint32_t software,uint64_t id,uint8_t *revision,size_t size) {
    if (!id) return 0;
    return vkf_open(software,0,0,0,(const Scene *)(uintptr_t)id,revision,size);
}

uint32_t bf_vk_finals_open_directional_texture(uint32_t software,uint64_t id,uint8_t *revision,size_t size) {
    if (!id) return 0;
    return vkf_open(software,0,1,0,(const Scene *)(uintptr_t)id,revision,size);
}

uint32_t bf_vk_finals_open_mixed(uint32_t software,uint64_t id,uint8_t *revision,size_t size) {
    const Scene *s=(const Scene *)(uintptr_t)id;
    if (!s) return 0;
    return vkf_open(software,1,1,0,s->nx?s:NULL,revision,size);
}

uint32_t bf_vk_finals_open_disk(uint32_t software,uint8_t *revision,size_t size) {
    return vkf_open(software,0,0,1,NULL,revision,size);
}

uint32_t bf_vk_finals_open_disk_combined(uint32_t software,uint64_t id,uint32_t directional,uint8_t *revision,size_t size) {
    const Scene *s=(const Scene *)(uintptr_t)id;
    if (!s || directional>1 || (!directional && !s->nx)) return 0;
    return vkf_open(software,0,directional,1,s->nx?s:NULL,revision,size);
}

static uint32_t vkf_admit(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                          uint32_t spp,uint32_t depth,int project) {
    const Scene *s=(const Scene *)(uintptr_t)id;
    if (!s) return 0;
    if (!s->nt || s->nt>BF_VKF_TRIS || !s->nn || s->nn>BF_VKF_NODES ||
        !s->nm || s->nm>BF_VKF_MATS || s->nl>(project?2u:1u) ||
        (s->nx && (!project || !s->tint_textures)) || s->any_hidden || s->motion ||
        !w || w>BF_VKF_SIDE || !h || h>BF_VKF_SIDE || !spp || spp>BF_VKF_SPP || depth!=BF_VKF_DEPTH ||
        !bf_beauty_validate_camera(a,n) || a[32]!=0 || a[46]!=0) return 0;
    for (uint32_t i=0;i<s->nl;i++) {
        const Light *l=&s->lights[i];
        if (l->kind!=0 && !(project && (l->kind==1 || (l->kind==4 && l->disk==1)))) return 0;
    }
    // Exactly point + directional or disk + directional, in either authored order.
    if (s->nl==2 && (s->lights[0].kind==1)==(s->lights[1].kind==1)) return 0;
    for (uint32_t i=0;i<s->nm;i++) if (s->mat[i].tex>s->nx) return 0;
    if (s->nx) for (uint32_t i=0;i<s->nt;i++) {
        const Tri *t=&s->tri[i];
        if (t->m>=s->nm) return 0;
        if (s->mat[t->m].tex) for (unsigned j=0;j<6;j++) if (!isfinite(t->uv[j])) return 0;
    }
    return 1;
}

uint32_t bf_vk_finals_admit(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                            uint32_t spp,uint32_t depth) {
    return vkf_admit(id,a,n,w,h,spp,depth,0);
}

uint32_t bf_vk_project_finals_admit(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                                    uint32_t spp,uint32_t depth) {
    return vkf_admit(id,a,n,w,h,spp,depth,1);
}

#ifdef __linux__
static void vkf_xyz(float *out,V x) { out[0]=x.x; out[1]=x.y; out[2]=x.z; }
#endif

static uint32_t vkf_render_output(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                                  uint32_t spp,uint32_t depth,uint8_t *buffer,size_t size,int display) {
#ifdef __linux__
    const int textured=(vkf_render_texture || vkf_render_directional_texture || vkf_render_mixed_texture ||
                        vkf_render_disk_texture || vkf_render_disk_directional_texture) && !display;
    const int directional=(vkf_render_directional || vkf_render_directional_texture) && !display;
    const int mixed=(vkf_render_mixed || vkf_render_mixed_texture) && !display;
    const int disk_sun=(vkf_render_disk_directional || vkf_render_disk_directional_texture) && !display;
    const int disk=(vkf_render_disk || vkf_render_disk_texture || disk_sun) && !display;
    if (!vkf_context || !vkf_admit(id,a,n,w,h,spp,depth,textured || directional || mixed || disk) ||
        size!=(display?3ULL*w:(8+12ULL*w))*h) return 0;
    const Scene *s=(const Scene *)(uintptr_t)id;
    const unsigned disk_index=(s->nl==2 && s->lights[0].kind==1)?1:0;
    if ((display && s->nl) || textured!=!!s->nx || (mixed || disk_sun)!=(s->nl==2) ||
        disk!=(s->nl && s->lights[disk_index].kind==4) ||
        directional!=(s->nl==1 && s->lights[0].kind==1)) return 0;
    VkfTri *tris=textured?NULL:calloc(s->nt,sizeof *tris);
    VkfTexTri *uv=textured?calloc(s->nt,sizeof *uv):NULL;
    VkfNode *nodes=calloc(s->nn,sizeof *nodes);
    VkfMat *mats=calloc(s->nm,sizeof *mats);
    VkfPixel *out=malloc((size_t)w*h*sizeof *out);
    int ok=(tris || uv) && nodes && mats && out;
    if (!ok) goto done;
    for (uint32_t i=0;i<s->nt;i++) {
        const Tri *t=&s->tri[i];
        VkfTri *packed=textured?&uv[i].tri:&tris[i];
        vkf_xyz(packed->p,t->p); vkf_xyz(packed->ab,t->ab); vkf_xyz(packed->ac,t->ac);
        packed->m=t->m;
        if (textured) {
            packed->m|=s->mat[t->m].tex<<16;
            packed->ab[3]=t->uv[0]; packed->ac[3]=t->uv[1];
            memcpy(uv[i].uv_tail,t->uv+2,sizeof uv[i].uv_tail);
        }
    }
    for (uint32_t i=0;i<s->nn;i++) {
        const Node *b=&s->nodes[i];
        vkf_xyz(nodes[i].lo,b->lo); vkf_xyz(nodes[i].hi,b->hi);
        nodes[i].first=b->first; nodes[i].count=b->count; nodes[i].child[0]=b->right;
    }
    for (uint32_t i=0;i<s->nm;i++) {
        const Mat *m=&s->mat[i];
        vkf_xyz(mats[i].base_rough,m->base); vkf_xyz(mats[i].emission_metal,m->emission);
        mats[i].base_rough[3]=m->rough; mats[i].emission_metal[3]=m->metal;
    }
    VkfFrame frame={.right={0,0,0,(float)a[16]}, .up={0,0,0,(float)a[17]},
                    .film={(float)a[12],(float)a[13],(float)a[14],(float)a[15]},
                    .env_exposure={0,0,0,(float)a[18]}, .dims={w,h,spp,0}};
    vkf_xyz(frame.eye,from(a)); vkf_xyz(frame.right,from(a+3)); vkf_xyz(frame.up,from(a+6));
    vkf_xyz(frame.forward,from(a+9)); vkf_xyz(frame.env_exposure,from(a+19)); vkf_xyz(frame.bg,from(a+33));
    if (disk) {
        const Light *l=&s->lights[disk_index];
        VkfDisk light={.center_area={0,0,0,l->area}};
        vkf_xyz(light.center_area,l->p);
        vkf_xyz(light.incident,l->n);
        vkf_xyz(light.power,l->power);
        vkf_xyz(light.span_u,l->u);
        vkf_xyz(light.span_v,l->w);
        if (disk_sun) {
            const Light *sun=&s->lights[1-disk_index];
            VkfDiskDirectional both={.disk=light};
            vkf_xyz(both.directional.incident,sun->n);
            vkf_xyz(both.directional.power,sun->power);
            if (textured) ok=vkf_render_disk_directional_texture(vkf_context,uv,s->nt,nodes,s->nn,mats,s->nm,&frame,&both,out);
            else ok=vkf_render_disk_directional(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&both,out);
        } else if (textured) ok=vkf_render_disk_texture(vkf_context,uv,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
        else ok=vkf_render_disk(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
    } else if (mixed) {
        const unsigned sun=s->lights[0].kind==1?0:1;
        VkfMixed light={.point={.position_active={0,0,0,1}}};
        vkf_xyz(light.directional.incident,s->lights[sun].n);
        vkf_xyz(light.directional.power,s->lights[sun].power);
        vkf_xyz(light.point.position_active,s->lights[1-sun].p);
        vkf_xyz(light.point.power,s->lights[1-sun].power);
        if (textured) {
            ok=vkf_render_mixed_texture(vkf_context,uv,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
        } else ok=vkf_render_mixed(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
    } else if (directional) {
        VkfDirectional light={0};
        vkf_xyz(light.incident,s->lights[0].n);
        vkf_xyz(light.power,s->lights[0].power);
        if (textured) {
            ok=vkf_render_directional_texture(vkf_context,uv,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
        } else ok=vkf_render_directional(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&light,out);
    } else {
        VkfPoint point={.position_active={0,0,0,1}};
        if (s->nl) {
            vkf_xyz(point.position_active,s->lights[0].p);
            vkf_xyz(point.power,s->lights[0].power);
        }
        if (textured) {
            ok=vkf_render_texture(vkf_context,uv,s->nt,nodes,s->nn,mats,s->nm,&frame,s->nl?&point:NULL,out);
        } else if (s->nl) {
            ok=vkf_render_point && vkf_render_point(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&point,out);
        } else ok=vkf_render(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,out);
    }
    for (uint32_t y=0;ok && y<h;y++) {
        uint8_t *row=buffer+(size_t)y*(display?3*w:8+12*w);
        if (!display) { le32(row,y); le32(row+4,12*w); }
        for (uint32_t x=0;x<w;x++) {
            const float *rgb=out[y*w+x].rgb;
            if (!isfinite(rgb[0]) || !isfinite(rgb[1]) || !isfinite(rgb[2])) { ok=0; break; }
            if (display) {
                for (uint32_t c=0;c<3;c++) row[3*x+c]=channel(rgb[c]);
            } else {
                le_float(row+8+4*x,rgb[2]);
                le_float(row+8+4*(w+x),rgb[1]);
                le_float(row+8+4*(2*w+x),rgb[0]);
            }
        }
    }
done:
    free(out); free(mats); free(nodes); free(uv); free(tris);
    return ok;
#else
    (void)id; (void)a; (void)n; (void)w; (void)h; (void)spp; (void)depth; (void)buffer; (void)size; (void)display;
    return 0;
#endif
}

uint32_t bf_vk_finals_render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                            uint32_t spp,uint32_t depth,uint8_t *rows,size_t size) {
    return vkf_render_output(id,a,n,w,h,spp,depth,rows,size,0);
}

uint32_t bf_vk_beauty_render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                            uint32_t spp,uint32_t depth,uint8_t *rgb,size_t size) {
    return vkf_render_output(id,a,n,w,h,spp,depth,rgb,size,1);
}
