#define _GNU_SOURCE
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
#define _DARWIN_C_SOURCE
#endif
#include "capabilities.h"

#if defined(__linux__) || defined(__APPLE__)
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifdef __APPLE__
#include <crt_externs.h>
#else
extern char **environ;
#endif

static int64_t now_ms(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) return -1;
    return t.tv_sec*INT64_C(1000)+t.tv_nsec/1000000;
}

/* POSIX environment strings are bytes, not text. Exclude only the entry
 * that would cause FFmpeg to open a report file; never mutate environ. */
static char **ffmpeg_env(void) {
#ifdef __APPLE__
    char **host=*_NSGetEnviron();
#else
    char **host=environ;
#endif
    size_t n=0, used=0;
    while (host[n]) ++n;
    char **env=calloc(n+1,sizeof *env);
    if (!env) return NULL;
    for (size_t i=0; i<n; ++i)
        if (strncmp(host[i],"FFREPORT=",9)) env[used++]=host[i];
    return env;
}

static volatile sig_atomic_t ffmpeg_cancelled;

static void cancel_ffmpeg_probe(int signum) {
    ffmpeg_cancelled=signum;
}

static int spawn_ffmpeg(pid_t *pid, char *const argv[], char **env, int io,
                        const sigset_t *defaults, const sigset_t *mask) {
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    int err=posix_spawn_file_actions_init(&actions);
    if (err) return err;
    err=posix_spawnattr_init(&attr);
    if (!err) {
        if (!(err=posix_spawn_file_actions_adddup2(&actions,io,STDIN_FILENO)) &&
            !(err=posix_spawn_file_actions_adddup2(&actions,io,STDOUT_FILENO)) &&
            !(err=posix_spawn_file_actions_addopen(&actions,STDERR_FILENO,"/dev/null",O_WRONLY,0)) &&
            !(err=posix_spawnattr_setpgroup(&attr,0)) &&
            !(err=posix_spawnattr_setsigdefault(&attr,defaults)) &&
            !(err=posix_spawnattr_setsigmask(&attr,mask)) &&
            !(err=posix_spawnattr_setflags(&attr,POSIX_SPAWN_SETPGROUP|POSIX_SPAWN_SETSIGDEF|POSIX_SPAWN_SETSIGMASK)))
            err=posix_spawnp(pid,argv[0],&actions,&attr,argv,env);
        posix_spawnattr_destroy(&attr);
    }
    posix_spawn_file_actions_destroy(&actions);
    return err;
}

static int peek_ffmpeg(pid_t pid, siginfo_t *info) {
    *info=(siginfo_t){0};
    if (waitid(P_PID,(id_t)pid,info,WEXITED|WNOHANG|WNOWAIT)<0) return errno;
    return info->si_pid && info->si_pid!=pid ? ECHILD : 0;
}

/* One nonblocking full-duplex channel supports both FFmpeg pipe operands.
 * Output has one extra byte reserved for detecting overflow. Both phases
 * share the same absolute deadline, including wait after EOF. */
static uint32_t ffmpeg_run(char *const argv[], char **env, int64_t deadline,
                           const sigset_t *defaults, const sigset_t *mask,
                           const uint8_t *in, size_t left, uint8_t *out, size_t cap, size_t *used) {
    const int64_t start=now_ms();
    if (start<0) return BF_ENCODE_PROBE_FAILED;
    if (start>=deadline) return BF_ENCODE_TIMED_OUT;
    int fd[2];
    if (socketpair(AF_UNIX,SOCK_STREAM,0,fd)) return BF_ENCODE_PROBE_FAILED;
    uint32_t result=BF_ENCODE_PROBE_FAILED;
    pid_t pid;
    /* Don't let spawn actions or exec inherit either original socket fd. */
    for (int i=0; i<2; ++i) {
        if (fd[i]<=STDERR_FILENO) {
            int safe=fcntl(fd[i],F_DUPFD_CLOEXEC,STDERR_FILENO+1);
            if (safe<0) goto close_sockets;
            close(fd[i]);
            fd[i]=safe;
        } else if (fcntl(fd[i],F_SETFD,FD_CLOEXEC)<0) goto close_sockets;
    }
    const int parent=fd[0];
    if (fcntl(parent,F_SETFL,O_NONBLOCK)<0) goto close_sockets;
#ifdef __APPLE__
    const int yes=1, send_flags=0;
    if (setsockopt(parent,SOL_SOCKET,SO_NOSIGPIPE,&yes,sizeof yes)) goto close_sockets;
#else
    const int send_flags=MSG_NOSIGNAL;
#endif
    if (ffmpeg_cancelled) goto close_sockets;
    int err=spawn_ffmpeg(&pid,argv,env,fd[1],defaults,mask);
    if (err) {
        if (err==ENOENT || err==ENOTDIR) result=BF_ENCODE_NOT_FOUND;
        goto close_sockets;
    }
    close(fd[1]);
    fd[1]=-1;

    *used=0;
    int eof=0, input_open=1;
    siginfo_t info;
    for (;;) {
        if (ffmpeg_cancelled) break;
        int64_t now=now_ms();
        if (now<0) break;
        if (now>=deadline) { result=BF_ENCODE_TIMED_OUT; break; }
        const int remaining=(int)(deadline-now);
        if (!left && input_open) {
            shutdown(parent,SHUT_WR);
            input_open=0;
        }
        if (eof) {
            err=peek_ffmpeg(pid,&info);
            if (err==EINTR) continue;
            if (err) goto close_sockets;
            if (info.si_pid==pid) {
                result=info.si_code==CLD_EXITED && !info.si_status ? BF_ENCODE_VERIFIED : BF_ENCODE_FAILED;
                goto terminate_group;
            }
            poll(NULL,0,remaining<10 ? remaining : 10);
            continue;
        }

        struct pollfd ready={.fd=parent,.events=POLLIN | (left ? POLLOUT : 0)};
        // Bound the check-to-poll race if cancellation arrived just before poll.
        int hit=poll(&ready,1,remaining<25 ? remaining : 25);
        if (!hit || (hit<0 && errno==EINTR)) continue;
        if (hit<0 || (ready.revents&POLLNVAL)) break;
        if (ready.revents&(POLLIN|POLLHUP|POLLERR)) {
            ssize_t n=recv(parent,out+*used,cap+1-*used,0);
            if (n>0) {
                *used+=(size_t)n;
                if (*used>cap) { result=BF_ENCODE_TOO_LARGE; break; }
            } else if (!n || errno==ECONNRESET) {
                eof=1;
            } else if (errno!=EAGAIN && errno!=EINTR) break;
        }
        if (!eof && left && (ready.revents&POLLOUT)) {
            ssize_t n=send(parent,in,left,send_flags);
            if (n>0) { in+=n; left-=(size_t)n; }
            else if (n<0 && (errno==EPIPE || errno==ECONNRESET)) left=0;
            else if (n<0 && errno!=EAGAIN && errno!=EINTR) break;
        }
    }
    do { err=peek_ffmpeg(pid,&info); } while (err==EINTR);
    if (err) goto close_sockets; /* ECHILD: no owned PID to signal. */

terminate_group:
    /* Spawn created PGID=PID. Keep the owned leader unreaped until after
     * signaling that group, even when the leader already exited normally.
     * This cannot reach helpers that deliberately left the group. */
    kill(-pid,SIGKILL);
    if (!info.si_pid) kill(pid,SIGKILL); /* Also stop a live leader that moved groups. */
    while (waitpid(pid,NULL,0)<0 && errno==EINTR) {}

close_sockets:
    close(fd[0]);
    if (fd[1]>=0) close(fd[1]);
    return result;
}

static uint32_t ffmpeg_probe(const sigset_t *defaults, const sigset_t *mask) {
    char *encode[]={"ffmpeg","-nostdin","-v","error","-f","rawvideo","-pixel_format","rgb24",
        "-video_size","16x16","-framerate","24","-i","pipe:0","-frames:v","1","-an",
        "-threads","4","-c:v","libx264","-preset","fast","-crf","19","-maxrate","12M",
        "-bufsize","24M","-pix_fmt","yuv420p","-movflags","+frag_keyframe+empty_moov","-f","mp4","pipe:1",NULL};
    char *decode[]={"ffmpeg","-nostdin","-v","error","-xerror","-err_detect","explode","-threads","1",
        "-max_pixels","4096","-c:v","h264","-protocol_whitelist","pipe","-f","mp4","-i","pipe:0",
        "-map","0:v:0","-an",
        "-threads","1","-pix_fmt","yuv420p","-f","yuv4mpegpipe","pipe:1",NULL};
    uint8_t rgb[16*16*3], mp4[16384+1], yuv[1024+1];
    memset(rgb,128,sizeof rgb);
    size_t encoded, decoded;
    int64_t start=now_ms();
    if (start<0) return BF_ENCODE_PROBE_FAILED;
    char **env=ffmpeg_env();
    if (!env) return BF_ENCODE_PROBE_FAILED;
    const int64_t deadline=start+3000;
    uint32_t result=ffmpeg_run(encode,env,deadline,defaults,mask,rgb,sizeof rgb,mp4,sizeof mp4-1,&encoded);
    if (result==BF_ENCODE_VERIFIED && !ffmpeg_cancelled) {
        if (!encoded) result=BF_ENCODE_FAILED;
        else result=ffmpeg_run(decode,env,deadline,defaults,mask,mp4,encoded,yuv,sizeof yuv-1,&decoded);
    }
    free(env);
    if (ffmpeg_cancelled) return BF_ENCODE_PROBE_FAILED;
    if (result!=BF_ENCODE_VERIFIED) return result;

    /* Require one complete 16x16 frame from the H.264 decoder, not box
     * markers or a successful exit. The Y4M header carries the dimensions. */
    const char header[]="YUV4MPEG2 W16 H16 ", frame[]="FRAME\n";
    const uint8_t *end=memchr(yuv,'\n',decoded);
    if (!end || decoded<sizeof header-1 || memcmp(yuv,header,sizeof header-1)) return BF_ENCODE_FAILED;
    const size_t pos=(size_t)(end+1-yuv);
    if (decoded-pos!=sizeof frame-1+384 || memcmp(yuv+pos,frame,sizeof frame-1)) return BF_ENCODE_FAILED;
    const uint8_t *pixels=yuv+pos+sizeof frame-1;
    for (size_t i=0; i<384; ++i)
        if (abs((int)pixels[i]-(i<256 ? 126 : 128))>2) return BF_ENCODE_FAILED;
    return BF_ENCODE_VERIFIED;
}

uint32_t bf_capability_encoder(void) {
    /* CLI dispatch runs before the task pool, with no competing reaper.
     * Refuse auto-reaping dispositions: even waitid cannot pin those PIDs. */
    struct sigaction chld;
    if (sigaction(SIGCHLD,NULL,&chld) || chld.sa_handler!=SIG_DFL || (chld.sa_flags&SA_NOCLDWAIT))
        return BF_ENCODE_PROBE_FAILED;

    const int cancel_signals[]={SIGINT,SIGTERM};
    sigset_t cancel_set, saved_mask, child_mask;
    sigemptyset(&cancel_set);
    sigaddset(&cancel_set,SIGINT);
    sigaddset(&cancel_set,SIGTERM);
    if (sigprocmask(SIG_BLOCK,&cancel_set,&saved_mask)) return BF_ENCODE_PROBE_FAILED;
    child_mask=saved_mask;
    sigdelset(&child_mask,SIGINT);
    sigdelset(&child_mask,SIGTERM);

    struct sigaction old[2], notice={0};
    notice.sa_handler=cancel_ffmpeg_probe;
    notice.sa_mask=cancel_set;
    ffmpeg_cancelled=0;
    size_t installed=0;
    uint32_t result=BF_ENCODE_PROBE_FAILED;
    for (; installed<2; ++installed) {
        const int signum=cancel_signals[installed];
        if (sigaction(signum,NULL,&old[installed])) goto restore;
        if (old[installed].sa_handler!=SIG_IGN && sigaction(signum,&notice,NULL)) goto restore;
    }
    if (sigprocmask(SIG_SETMASK,&saved_mask,NULL)) goto restore;
    result=ffmpeg_probe(&cancel_set,&child_mask);
    if (sigprocmask(SIG_BLOCK,&cancel_set,NULL)) _exit(1);

restore:
    /* The group has already been signaled while its leader was owned, then
     * reaped. Restore with cancellation blocked so neither a caught signal
     * nor a signal pending during the transition can be lost. */
    for (size_t i=0; i<installed; ++i)
        if (sigaction(cancel_signals[i],&old[i],NULL)) _exit(1);
    const int caught=ffmpeg_cancelled;
    if (caught) raise(caught);
    if (sigprocmask(SIG_SETMASK,&saved_mask,NULL)) _exit(1);
    if (caught) _exit(128+caught); /* A restored non-default handler may return. */
    return result;
}
#else
uint32_t bf_capability_encoder(void) { return BF_ENCODE_PROBE_FAILED; }
#endif

#ifdef __linux__
#include "preview_egl.h"
#include "preview_vulkan.h"
#include <stdio.h>
#include <sys/resource.h>

void bf_egl_close(uint64_t id);
uint32_t bf_egl_triangle(uint64_t id, uint64_t scene, const double *a, size_t n, uint32_t rgb, uint32_t material);
uint32_t bf_egl_upload(uint64_t id);
uint32_t bf_egl_render(uint64_t id, const double *camera, size_t n, uint8_t *rgb, size_t len);
uint32_t bf_vulkan_clay(uint32_t backend, uint32_t w, uint32_t h, const float *vertices,
    uint64_t count, uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_color(uint32_t backend, uint32_t w, uint32_t h, uint64_t scene, const float *vertices,
    uint64_t count, uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_open(uint32_t backend, uint32_t w, uint32_t h, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_depth_open(uint32_t backend, uint32_t w, uint32_t h, uint32_t keys, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_ids_open(uint32_t backend, uint32_t w, uint32_t h, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_color_open(uint32_t backend, uint32_t w, uint32_t h, uint64_t scene,
    const uint32_t *ids, uint64_t count, uint64_t *handle, uint64_t handles,
    uint8_t *info, uint64_t info_size);
uint32_t bf_vulkan_frame(uint64_t handle, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size);
void bf_vulkan_close(uint64_t handle);
uint64_t bf_beauty_new_video(void);
uint32_t bf_beauty_texture(uint64_t scene, const uint8_t *src, size_t size);
void bf_beauty_free(uint64_t scene);

#define SIDE 8u
#define CENTER (3*(SIDE*(SIDE/2)+SIDE/2))
#define BOTTOM_LEFT (3*SIDE*(SIDE-1))
#define PROBE_MS 4000

/* A single nonblocking write/read, smaller than Linux PIPE_BUF. */
typedef struct { uint32_t code; uint8_t detail[BF_VULKAN_INFO], layout_rgb[BF_CAP_LAYOUT_BYTES]; } Result;

static uint32_t probe_egl(uint32_t backend) {
    BfEglOpenStatus status;
    uint64_t ctx=bf_egl_open_with_status(backend,SIDE,SIDE,&status);
    if (!ctx) {
        if (status==BF_EGL_OPEN_RUNTIME_UNAVAILABLE) return BF_CAP_BACKEND_UNAVAILABLE;
        if (status==BF_EGL_OPEN_DEVICE_UNAVAILABLE) return BF_CAP_DEVICE_UNAVAILABLE;
        return BF_CAP_PROBE_FAILED;
    }
    const double tri[15]={-1.8,-1.8,2, 1.8,-1.8,2, 0,1.8,2};
    const double camera[18]={1,0,0,0, 0,1,0,0, 0,0,1,0, 0.1,100,1,1,0,0};
    uint8_t rgb[3*SIDE*SIDE]={0};
    const int ok=bf_egl_triangle(ctx,0,tri,15,0xff8020,0) && bf_egl_upload(ctx) &&
        bf_egl_render(ctx,camera,18,rgb,sizeof rgb);
    bf_egl_close(ctx);
    return ok && rgb[0]==28 && rgb[1]==32 && rgb[2]==40 &&
        rgb[CENTER]>rgb[CENTER+1] && rgb[CENTER+1]>rgb[CENTER+2] ? BF_CAP_VERIFIED : BF_CAP_PROBE_FAILED;
}

/* A two-texel RGB PNG: (232,73,29), (41,154,216). Use the same in-memory
 * packed-image decoder and Color session entry points as saved video. */
static uint32_t probe_color_video(uint32_t backend, uint8_t *info) {
    static const uint8_t packed[]={
        0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
        0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x7b, 0x40, 0xe8, 0xdd, 0x00, 0x00, 0x00,
        0x0f, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9c, 0x63, 0x78, 0xe1, 0x29, 0xab,
        0x39, 0xeb, 0x06, 0x00, 0x09, 0xdf, 0x02, 0xea, 0x5e, 0x3a, 0x65, 0x33,
        0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82,
    };
    uint64_t scene=bf_beauty_new_video(), ctx=0;
    uint32_t image=scene ? bf_beauty_texture(scene,packed,sizeof packed) : 0;
    if (!image) {
        bf_beauty_free(scene);
        snprintf((char *)info,BF_VULKAN_INFO,"Could not decode the synthetic packed Color texture.");
        return BF_VK_FAILED;
    }
    uint32_t status=bf_vulkan_color_open(backend,SIDE,SIDE,scene,&image,1,&ctx,1,info,BF_VULKAN_INFO);
    bf_beauty_free(scene); /* The session must own its atlas before the first frame. */
    if (status!=BF_VK_OK) return status;

    const uint8_t expected[2][3]={{232,73,29},{41,154,216}};
    for (unsigned i=0; i<2; ++i) {
        const float u=i ? .75f : .25f;
        const float tri[]={-.9f,-.9f,.5f,0,u,.5f,1,(float)image,
                            .9f,-.9f,.5f,0,u,.5f,1,(float)image,
                              0,.9f,.5f,0,u,.5f,1,(float)image};
        uint8_t rgb[3*SIDE*SIDE]={0};
        status=bf_vulkan_frame(ctx,tri,sizeof tri/sizeof *tri,rgb,sizeof rgb,info,BF_VULKAN_INFO);
        if (status!=BF_VK_OK) break;
        if (rgb[BOTTOM_LEFT]!=28 || rgb[BOTTOM_LEFT+1]!=31 || rgb[BOTTOM_LEFT+2]!=38 ||
            abs(rgb[CENTER]-expected[i][0])>1 || abs(rgb[CENTER+1]-expected[i][1])>1 ||
            abs(rgb[CENTER+2]-expected[i][2])>1) {
            snprintf((char *)info,BF_VULKAN_INFO,"Vulkan Color session readback did not match its packed texture.");
            status=BF_VK_FAILED;
            break;
        }
    }
    bf_vulkan_close(ctx);
    return status;
}

static const float clay[]={-.9f,-.9f,.5f,.75f, .9f,-.9f,.5f,.75f, 0,.9f,.5f,.75f};

static uint32_t probe_layout(uint32_t backend, uint8_t *rgb, uint8_t *info) {
    const unsigned side=BF_CAP_LAYOUT_SIDE;
    uint64_t ctx=0;
    uint32_t status=bf_vulkan_open(backend,side,side,&ctx,1,info,BF_VULKAN_INFO);
    if (status!=BF_VK_OK) return status;
    status=bf_vulkan_frame(ctx,clay,sizeof clay/sizeof *clay,rgb,BF_CAP_LAYOUT_BYTES,info,BF_VULKAN_INFO);
    bf_vulkan_close(ctx);
    if (status!=BF_VK_OK) return status;
    const uint8_t visible[]={191,191,191}, background[]={28,31,38};
    if (memcmp(rgb+3*(side*(side/2)+side/2),visible,3) ||
        memcmp(rgb+3*side*(side-1),background,3)) {
        snprintf((char *)info,BF_VULKAN_INFO,"Vulkan Layout raster readback did not match its expected pixels.");
        return BF_VK_FAILED;
    }
    return BF_VK_OK;
}

static uint32_t probe_numeric(uint32_t lane, uint32_t backend, uint8_t *info) {
    const int ids=lane==BF_CAP_OBJECT_IDS;
    /* Same projected triangle twice: first at 2 m (1/.5), second at 4 m.
     * The flat ID is raw uint32 bits, not an integer-to-float conversion. */
    float tri[]={-.9f,-.9f,.5f,1, .9f,-.9f,.5f,1, 0,.9f,.5f,1,
                 -.9f,-.9f,.25f,1, .9f,-.9f,.25f,1, 0,.9f,.25f,1};
    if (ids) {
        const uint32_t tags[]={UINT32_C(0x4b123457),UINT32_C(0x4b654321)};
        for (unsigned i=0; i<6; ++i) memcpy(&tri[4*i+3], &tags[i/3], sizeof tags[0]);
    }
    uint64_t ctx=0;
    uint32_t status=ids ? bf_vulkan_ids_open(backend,SIDE,SIDE,&ctx,1,info,BF_VULKAN_INFO)
        : bf_vulkan_depth_open(backend,SIDE,SIDE,0,&ctx,1,info,BF_VULKAN_INFO);
    if (status!=BF_VK_OK) return status;
    uint8_t pixels[4*SIDE*SIDE]={0};
    status=bf_vulkan_frame(ctx,tri,sizeof tri/sizeof *tri,pixels,sizeof pixels,info,BF_VULKAN_INFO);
    bf_vulkan_close(ctx);
    if (status!=BF_VK_OK) return status;
    const uint8_t background[]={0,0,0,0}, depth[]={0,0,0,0x40}, id[]={0x57,0x34,0x12,0x4b};
    if (memcmp(pixels+4*(SIDE*(SIDE/2)+SIDE/2),ids ? id : depth,4) ||
        memcmp(pixels+4*SIDE*(SIDE-1),background,4)) {
        snprintf((char *)info,BF_VULKAN_INFO,"Vulkan %s session readback did not match its expected values.",
                 ids ? "object ID" : "metric depth");
        return BF_VK_FAILED;
    }
    return BF_VK_OK;
}

static uint32_t probe_raster(uint32_t lane, uint32_t backend, uint8_t *info, uint8_t *layout_rgb) {
    const float color[]={-.9f,-.9f,.5f,0xff8020,0,0,1,0, .9f,-.9f,.5f,0xff8020,0,0,1,0,
                         0,.9f,.5f,0xff8020,0,0,1,0};
    uint8_t rgb[3*SIDE*SIDE]={0};
    uint32_t result;
    if (lane==BF_CAP_COLOR_VIDEO) {
        result=probe_color_video(backend,info);
    } else if (lane==BF_CAP_LAYOUT_VIDEO) {
        result=probe_layout(backend,layout_rgb,info);
    } else if (lane==BF_CAP_LINEAR_DEPTH || lane==BF_CAP_OBJECT_IDS) {
        result=probe_numeric(lane,backend,info);
    } else if (lane==BF_CAP_COLOR_STILL) {
        result=bf_vulkan_color(backend,SIDE,SIDE,0,color,24,rgb,sizeof rgb,info,BF_VULKAN_INFO);
    } else if (lane==BF_CAP_CLAY_VIDEO) {
        uint64_t ctx=0;
        result=bf_vulkan_open(backend,SIDE,SIDE,&ctx,1,info,BF_VULKAN_INFO);
        if (result==BF_VK_OK) {
            result=bf_vulkan_frame(ctx,clay,12,rgb,sizeof rgb,info,BF_VULKAN_INFO);
            bf_vulkan_close(ctx);
        }
    } else {
        result=bf_vulkan_clay(backend,SIDE,SIDE,clay,12,rgb,sizeof rgb,info,BF_VULKAN_INFO);
    }
    switch (result) {
    case BF_VK_OK:
        if (lane>=BF_CAP_COLOR_VIDEO) return BF_CAP_VERIFIED;
        if (rgb[BOTTOM_LEFT]==28 && rgb[BOTTOM_LEFT+1]==31 && rgb[BOTTOM_LEFT+2]==38 &&
            (lane==BF_CAP_COLOR_STILL ? (rgb[CENTER]==255 && rgb[CENTER+1]==128 && rgb[CENTER+2]==32) :
             (rgb[CENTER]==191 && rgb[CENTER+1]==191 && rgb[CENTER+2]==191))) return BF_CAP_VERIFIED;
        snprintf((char *)info,BF_VULKAN_INFO,"Vulkan triangle readback did not match its expected pixels.");
        return BF_CAP_PROBE_FAILED;
    case BF_VK_LOADER_UNAVAILABLE:
    case BF_VK_MODULE_MISSING: case BF_VK_MODULE_LOAD_FAILED: case BF_VK_MODULE_BAD_ABI:
    case BF_VK_MODULE_NO_SESSION: case BF_VK_MODULE_NO_COLOR:
        return BF_CAP_BACKEND_UNAVAILABLE;
    case BF_VK_MODULE_NO_COLOR_SESSION:
        snprintf((char *)info,BF_VULKAN_INFO,"Optional Vulkan module lacks the Color video session ABI; rebuild it with make vulkan.");
        return BF_CAP_BACKEND_UNAVAILABLE;
    case BF_VK_MODULE_NO_DEPTH_SESSION: case BF_VK_MODULE_NO_IDS_SESSION:
        snprintf((char *)info,BF_VULKAN_INFO,"Optional Vulkan module lacks the %s session ABI; rebuild it with make vulkan.",
                 result==BF_VK_MODULE_NO_IDS_SESSION ? "object ID" : "metric depth");
        return BF_CAP_BACKEND_UNAVAILABLE;
    case BF_VK_NO_DEVICE: case BF_VK_NO_DRIVER:
        return BF_CAP_DEVICE_UNAVAILABLE;
    default:
        return BF_CAP_PROBE_FAILED;
    }
}

static void worker(uint32_t probe, uint32_t software, int reply, int diagnostics) {
    const struct rlimit no_core={0,0};
    int quiet=open("/dev/null",O_WRONLY|O_CLOEXEC);
    if (quiet<0 || dup2(quiet,STDOUT_FILENO)<0 || dup2(diagnostics,STDERR_FILENO)<0 ||
        setrlimit(RLIMIT_CORE,&no_core)) _Exit(1);
    close(quiet);
    close(diagnostics);
    /* Disable implicit caches in Mesa and NVIDIA, in this worker only. */
    if (setenv("MESA_SHADER_CACHE_DISABLE","true",1) || setenv("__GL_SHADER_DISK_CACHE","0",1)) _Exit(1);
    Result result={0};
    if (probe==BF_CAP_EGL) result.code=probe_egl(software+1);
    else if (probe==BF_CAP_COMPUTE) result.code=bf_probe_vulkan_compute(software);
    else result.code=probe_raster(probe,software+1,result.detail,result.layout_rgb);
    ssize_t sent;
    do { sent=write(reply,&result,sizeof result); } while (sent<0 && errno==EINTR);
    /* Never run driver exit handlers: an unsuccessful submission may have
     * been quarantined. No user job or output is open in this process. */
    _Exit(sent==sizeof result ? 0 : 1);
}

/* Keep SDK and product filenames out of the report. Reuse render entry points
 * (or an embedded implementation of those entry points) in short-lived workers.
 * Called by CLI dispatch before the application task pool is installed. */
uint32_t bf_capability_probe(uint32_t probe, uint32_t software, uint8_t *detail, size_t size,
                             uint8_t *layout_rgb, size_t layout_size) {
    if (!size) return BF_CAP_WORKER_FAILED;
    detail[0]=0;
    if (probe>BF_CAP_OBJECT_IDS || software>1 ||
        (probe==BF_CAP_LAYOUT_VIDEO && layout_size!=BF_CAP_LAYOUT_BYTES)) return BF_CAP_WORKER_FAILED;
    int reply[2], diagnostics[2];
    if (pipe2(reply,O_CLOEXEC|O_NONBLOCK)) return BF_CAP_WORKER_FAILED;
    if (pipe2(diagnostics,O_CLOEXEC|O_NONBLOCK)) {
        close(reply[0]); close(reply[1]);
        return BF_CAP_WORKER_FAILED;
    }
    int64_t start=now_ms();
    pid_t pid=start<0 ? -1 : fork();
    if (!pid) {
        close(reply[0]); close(diagnostics[0]);
        worker(probe,software,reply[1],diagnostics[1]);
    }
    close(reply[1]); close(diagnostics[1]);
    uint32_t code=BF_CAP_WORKER_FAILED;
    if (pid>0) {
        Result result={0};
        struct pollfd ready={.fd=reply[0],.events=POLLIN};
        int hit;
        for (;;) {
            int64_t now=now_ms();
            if (now<0) { hit=-1; break; }
            int64_t remaining=start+PROBE_MS-now;
            if (remaining<=0) { hit=0; break; }
            hit=poll(&ready,1,(int)remaining);
            if (hit>=0 || errno!=EINTR) break;
        }
        ssize_t count=-1;
        if (hit>0) {
            do { count=read(reply[0],&result,sizeof result); } while (count<0 && errno==EINTR);
        } else {
            kill(pid,SIGKILL);
        }
        int status;
        pid_t done;
        do { done=waitpid(pid,&status,0); } while (done<0 && errno==EINTR);
        if (!hit) code=BF_CAP_TIMED_OUT;
        else if (count==sizeof result && done==pid && WIFEXITED(status) && !WEXITSTATUS(status)) code=result.code;
        if (code==BF_CAP_VERIFIED && probe==BF_CAP_LAYOUT_VIDEO)
            memcpy(layout_rgb,result.layout_rgb,sizeof result.layout_rgb);
        uint8_t log[512]={0};
        ssize_t logged=read(diagnostics[0],log,sizeof log-1);
        const uint8_t *source=result.detail[0] ? result.detail : log;
        size_t length=result.detail[0] ? sizeof result.detail : (logged>0 ? (size_t)logged : 0);
        /* Only one short printable line reaches either report format. */
        size_t i=0;
        for (; i<length && i<size-1 && source[i] && source[i]!='\n'; i++)
            detail[i]=source[i]<32 || source[i]>126 ? '?' : source[i];
        detail[i]=0;
    }
    close(reply[0]); close(diagnostics[0]);
    return code;
}
#else
uint32_t bf_capability_probe(uint32_t probe, uint32_t software, uint8_t *detail, size_t size,
                             uint8_t *layout_rgb, size_t layout_size) {
    (void)probe; (void)software; (void)layout_rgb; (void)layout_size;
    if (size) detail[0]=0;
    return BF_CAP_PLATFORM_UNSUPPORTED;
}
#endif
