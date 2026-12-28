/*
 * liboemcrypto.so shim for Franklin r20 on the JHSC200 (32-bit ARM).
 * The stock 2021 liboemcrypto (OEMCrypto v16) hands the secure destination "handle" straight to the Widevine TA.
 * On 11.4.5 that is an OMX secmem handle; on r20 the AIDL Widevine HAL passes a Codec2 native_handle (dmabuf fd),
 * which the TA cannot resolve (TA cmd 1093 -> 28). This shim wraps the two entry points that take a destination,
 * _oecc105 (DecryptCENC) and _oecc93 (CopyBuffer), and rewrites secure destinations:
 *   MODE 0: probe only (log what arrives and what /dev/secmem returns for the fd, pass through unchanged)
 *   MODE 1: handle <- ioctl(/dev/secmem, DMABUF_MANAGE_GET_HANDLE, fd)   (same ioctl as stock Secure_V2_FdToHandle)
 *   MODE 2: handle <- ioctl(/dev/secmem, DMABUF_MANAGE_GET_PHYADDR, fd)  (same ioctl as stock Secure_V2_FdToPaddr)
 *   MODE 3: handle <- secure_block_info.handle read by mmap of the dmabuf (amlogic_secure_dmabuf "system-secure-uncached")
 *   MODE 4: same page, state=1 (AML_SECURE_DMABUF_HEAP_LEGACY_GET_PHYADDR) then re-mmap: kernel puts the paddr in .handle
 *   MODE 5: stock lib reads native_handle data[0] as the TA handle (OMX layout: 0 fds, ints[0]=secmem handle); r20 gives
 *           {fds=1: dmabuf fd, ints: size,0,id} so data[0] is the fd. Pass a native_handle {12, 0, 1, block handle} instead.
 *   MODE 6: mode 5, then after a successful decrypt/copy publish the region's paddr to the heap so the V4L2 decoder can
 *           map the input dmabuf: block.state=1 + remap (kernel swaps the TA handle for its paddr, legacy pool), then
 *           block.paddr/psize + state=3 (AML_SECURE_DMABUF_HEAP_SETTING_PHYADDR) + remap (kernel fills the sg table).
 *   MODE 7: mode 6 + CSD merge. r20's Codec2 never queues the CSD (VPS/SPS/PPS) buffer: it expects the V2 TA to merge it
 *           into the next frame (UpdateFrameInfo flags 6 then 8), which the 2021 TA cannot. A CopyBuffer whose clear data
 *           is parameter sets is remembered; the next frame is decrypted at offset +csd_len and the CSD copied to offset 0.
 *           The libsecmem shim adds csd_len to the frame size the decoder queues.
 *   MODE 8: mode 7 + pre-write region sizing (block.unused=len, state=1: kernel renews the handle if the frame outgrew it).
 *   MODE 9: mode 8 + regions sized up front. The TA pool is a ring: a freed region is reusable only once every older one is
 *           freed too, and a session gets 512 handles in total (tools/secmem_shim/pooltest). In mode 8 every growth step
 *           therefore lost memory until the video ended, the pool filled up and the TA answered 28 (apps: "something went
 *           wrong" now and then). Now each input buffer gets a PRESIZE region on its first use (a CopyBuffer of zeros) and
 *           is renewed only for a frame larger than that. 8 buffers x 1 MB needs the 12 MB pool: secure_vdec_config 0x17c.
 *   (/dev/secmem is not reachable from hal_drm_widevine under SELinux; mmap of the dmabuf fd is.)
 * All other exports resolve from the real library (DT_NEEDED, renamed SONAME) inside the teetz bind mount.
 */
#include <stddef.h>
#include <stdint.h>

#ifndef MODE
#define MODE 0
#endif
#define REAL "/vendor/lib/teetz/liboemcrypR1.so"
#define TAG "oemshim"

int __android_log_print(int prio, const char *tag, const char *fmt, ...);
void *dlopen(const char *name, int flags);
void *dlsym(void *h, const char *sym);
int open(const char *path, int flags, ...);
int ioctl(int fd, int req, ...);
int *__errno(void);
int read(int fd, void *b, size_t n);
int close(int fd);
int snprintf(char *s, size_t n, const char *f, ...);
void *memcpy(void *d, const void *s, size_t n);
void *mmap(void *a, size_t l, int prot, int flags, int fd, long off);
int munmap(void *a, size_t l);

#define LOGI(...) __android_log_print(4, TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(6, TAG, __VA_ARGS__)

typedef struct { int version; int numFds; int numInts; int data[]; } native_handle_t;   /* cutils */
typedef struct {
    uint32_t type;                                       /* 0 clear, 1 secure, 2 direct */
    union {
        struct { uint8_t *address; size_t address_length; } clear;
        struct { void *handle; size_t handle_length; size_t offset; } secure;
        struct { uint8_t stream_id; } direct;
    } buffer;
} DestBufferDesc;
typedef struct { const uint8_t *input_data; size_t input_data_length; DestBufferDesc output_descriptor; } InOutPair;
typedef struct { size_t num_bytes_clear, num_bytes_encrypted; uint8_t subsample_flags; size_t block_offset; } SubSample;  /* OEMCrypto v16 */
typedef struct { InOutPair buffers; uint8_t iv[16]; const SubSample *subsamples; size_t subsamples_length; } SampleDesc;

typedef int (*decrypt_fn)(uint32_t, const SampleDesc *, size_t, const void *);
typedef int (*copy_fn)(uint32_t, const uint8_t *, size_t, const DestBufferDesc *, uint8_t);

static void *real(const char *sym) {
    static void *h;
    if (!h) h = dlopen(REAL, 2 /* RTLD_NOW */);
    void *f = h ? dlsym(h, sym) : 0;
    if (!f) LOGE("cannot resolve %s in %s", sym, REAL);
    return f;
}

static int secmem_fd(void) {
    static int fd = -2;
    if (fd == -2) { fd = open("/dev/secmem", 2 /* O_RDWR */ | 0x80000 /* O_CLOEXEC */);
                    if (fd < 0) LOGE("open /dev/secmem failed errno %d", *__errno()); }
    return fd;
}

typedef struct { uint32_t version, size, handle, unused, state, id_high, id_low, paddr, psize; } block_info;
/* read (and for MODE 4 request the legacy paddr through) the secure heap's shared block page */
static uint32_t block_lookup(int fd, int want_paddr, char *log, size_t loglen) {
    volatile block_info *b = (volatile block_info *)mmap(0, 4096, 3 /* RW */, 1 /* MAP_SHARED */, fd, 0);
    if ((long)b == -1) { snprintf(log, loglen, "mmap failed errno %d", *__errno()); return 0; }
    uint32_t v = b->version, sz = b->size, h = b->handle, st = b->state, pa = b->paddr;
    uint32_t out = h;
    if (want_paddr) {
        b->state = 1; b->unused = sz; munmap((void *)b, 4096);
        b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);
        if ((long)b == -1) { snprintf(log, loglen, "re-mmap failed errno %d", *__errno()); return 0; }
        out = b->handle;
    }
    snprintf(log, loglen, "block v=%u size=%#x handle=%#x state=%u paddr=%#x -> %#x", v, sz, h, st, pa, out);
    munmap((void *)b, 4096);
    return out;
}

/* MODE 6: give the heap the physical address of the region the TA just wrote, so the decoder's sg table is valid */
static void publish_paddr(int fd, const char *who) {
    static int logged;
    volatile block_info *b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);
    if ((long)b == -1) { LOGE("%s publish: mmap errno %d", who, *__errno()); return; }
    uint32_t h = b->handle, sz = b->size;
    b->unused = 0; b->state = 1; munmap((void *)b, 4096);
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);
    if ((long)b == -1) { LOGE("%s publish: re-mmap errno %d", who, *__errno()); return; }
    uint32_t pa = b->handle;
    if (pa == h || !pa) { munmap((void *)b, 4096); if (logged++ < 12) LOGE("%s publish: no paddr for handle %#x", who, h); return; }
    b->paddr = pa; b->psize = sz; b->state = 3; munmap((void *)b, 4096);
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);           /* restores the handle, then sets the sg entry */
    if ((long)b == -1) { LOGE("%s publish: set mmap errno %d", who, *__errno()); return; }
    if (logged++ < 12) LOGI("%s publish: handle %#x -> paddr %#x size %#x (state now %u, handle %#x)", who, h, pa, sz, b->state, b->handle);
    munmap((void *)b, 4096);
}

/* MODE 8: before writing len bytes into this dmabuf, let the kernel (patch 0001) swap in a fresh TA handle when the frame
 * outgrows the region the TA sized on this handle's first write. Returns the TA handle to write to (0 on failure). */
__attribute__((unused)) static uint32_t prepare_handle(int fd, uint32_t len) {
    static int logged;
    volatile block_info *b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);
    if ((long)b == -1) return 0;
    uint32_t h0 = b->handle; b->unused = len; b->state = 1; munmap((void *)b, 4096);
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0); if ((long)b == -1) return 0; munmap((void *)b, 4096);   /* kernel acts */
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0); if ((long)b == -1) return 0;                              /* restores a hidden handle */
    uint32_t h = b->handle; munmap((void *)b, 4096);
    if (h != h0 && logged++ < 12) LOGI("renew: frame %u bytes outgrew handle %#x -> fresh handle %#x", len, h0, h);
    return h;
}

#if MODE >= 9
#ifndef PRESIZE
#define PRESIZE 0x100000
#endif
/* What the TA allocated for this buffer, kept in the buffer's own block page past the kernel's struct. The kernel zeroes
 * the page for every new buffer, so nothing stale survives (TA handle ids repeat after about 30 pools). */
typedef struct { uint32_t magic, handle, len; } region_note;
#define NOTE(b) ((volatile region_note *)((volatile char *)(b) + 0x800))
#define NOTE_MAGIC 0x4a485243
static uint32_t region_get(volatile block_info *b) { return NOTE(b)->magic == NOTE_MAGIC && NOTE(b)->handle == b->handle ? NOTE(b)->len : 0; }
static void region_set(int fd, uint32_t h, uint32_t len) {   /* after the first successful write, which fixes the size */
    volatile block_info *b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0); if ((long)b == -1) return;
    if (b->handle == h && !region_get(b)) { NOTE(b)->handle = h; NOTE(b)->len = len; NOTE(b)->magic = NOTE_MAGIC; }
    munmap((void *)b, 4096);
}
/* Returns the TA handle to write need bytes to. A buffer without a region, or with one that is too small, asks the kernel
 * for a fresh handle: it renews only when block.unused exceeds the last value it saw, so a rising number is passed. */
static uint32_t prepare_region(uint32_t session, int fd, uint32_t need) {
    static uint32_t seq = 0x01000000, logged; static uint8_t zero[PRESIZE];
    static copy_fn copy; if (!copy) copy = (copy_fn)real("_oecc93");
    volatile block_info *b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0);
    if ((long)b == -1) return 0;
    uint32_t h0 = b->handle, have = region_get(b), size = b->size;
    if (have && need <= have) { munmap((void *)b, 4096); return h0; }
    b->unused = __atomic_add_fetch(&seq, 1, __ATOMIC_RELAXED); b->state = 1; munmap((void *)b, 4096);
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0); if ((long)b == -1) return 0; munmap((void *)b, 4096);   /* kernel acts */
    b = (volatile block_info *)mmap(0, 4096, 3, 1, fd, 0); if ((long)b == -1) return 0;                              /* restores a hidden handle */
    uint32_t h = b->handle; munmap((void *)b, 4096);
    int pr = -1;
    if (need <= PRESIZE && size >= PRESIZE && copy) {
        struct { int version, numFds, numInts, h; } nh = { 12, 0, 1, (int)h };
        DestBufferDesc d; d.type = 1; d.buffer.secure.handle = &nh; d.buffer.secure.handle_length = PRESIZE; d.buffer.secure.offset = 0;
        pr = copy(session, zero, PRESIZE, &d, 3 /* first + last subsample */);
        if (!pr) region_set(fd, h, PRESIZE);
    }
    if (logged < 40) { logged++; LOGI("region: handle %#x (%u bytes) -> %#x for a %u-byte frame, presize %d", h0, have, h, need, pr); }
    return h;
}
#endif

static int dest_fd(const DestBufferDesc *d) {
    const native_handle_t *nh = (const native_handle_t *)d->buffer.secure.handle;
    if (d->type != 1 || !nh || nh->version != (int)sizeof(native_handle_t) || nh->numFds < 1 || nh->numFds >= 8) return -1;
    return nh->data[0];
}

/* returns translated value or 0 (unchanged) */
static uintptr_t translate(const DestBufferDesc *d, const char *who) {
    static int logged;
    if (d->type != 1) return 0;
    const native_handle_t *nh = (const native_handle_t *)d->buffer.secure.handle;
    int fd = -1;
    if (nh && nh->version == (int)sizeof(native_handle_t) && nh->numFds >= 1 && nh->numFds < 8) fd = nh->data[0];
    long h = -1, p = -1; int s = (MODE == 1 || MODE == 2 || MODE == 0) ? secmem_fd() : -1;
    char blog[160] = ""; uint32_t bv = 0;
    if (fd >= 0 && (MODE >= 3 || MODE == 0)) bv = block_lookup(fd, MODE == 4, blog, sizeof blog);
    if (fd >= 0 && s >= 0) { int a = fd; h = ioctl(s, (int)0xc0045302, &a); a = fd; p = ioctl(s, (int)0xc0045303, &a); }
    if (logged < 12) {
        char path[64], info[200]; int n = 0;
        snprintf(path, sizeof path, "/proc/self/fdinfo/%d", fd);
        int q = open(path, 0x80000); if (q >= 0) { n = read(q, info, sizeof info - 1); close(q); }
        info[n > 0 ? n : 0] = 0; for (int k = 0; k < n; k++) if (info[k] == '\n') info[k] = ' ';
        LOGI("%s: ints %#x %#x %#x | secmem fd %d | fdinfo: %s", who,
             nh && nh->numInts > 0 ? nh->data[nh->numFds] : -1, nh && nh->numInts > 1 ? nh->data[nh->numFds + 1] : -1,
             nh && nh->numInts > 2 ? nh->data[nh->numFds + 2] : -1, s, info);
        logged++;
        LOGI("%s: %s", who, blog);
        LOGI("%s: secure dest handle=%p len=%zu off=%zu | native_handle v=%d fds=%d ints=%d fd0=%d | GET_HANDLE=%#lx GET_PHYADDR=%#lx (errno %d)",
             who, d->buffer.secure.handle, d->buffer.secure.handle_length, d->buffer.secure.offset,
             nh ? nh->version : -1, nh ? nh->numFds : -1, nh ? nh->numInts : -1, fd, h, p, *__errno());
    }
#if MODE == 1
    return (fd >= 0 && h > 0) ? (uintptr_t)h : 0;
#elif MODE == 2
    return (fd >= 0 && p > 0 && p != -1) ? (uintptr_t)p : 0;
#elif MODE >= 3
    return (fd >= 0 && bv) ? (uintptr_t)bv : 0;
#else
    (void)bv; return 0;
#endif
}

#define MAXS 64
#if MODE >= 7
static uint8_t g_csd[8192]; static size_t g_csd_len; static uint32_t g_csd_sess;
/* clear buffer that starts with H.264 SPS/PPS or HEVC VPS/SPS/PPS */
static int is_csd(const uint8_t *d, size_t n) {
    if (!d || n < 6 || n > sizeof g_csd) return 0;
    size_t o = (d[0] == 0 && d[1] == 0 && d[2] == 0 && d[3] == 1) ? 4 : (d[0] == 0 && d[1] == 0 && d[2] == 1) ? 3 : 0;
    if (!o) return 0;
    int hevc = (d[o] >> 1) & 0x3f, avc = d[o] & 0x1f;
    return (hevc >= 32 && hevc <= 34) || avc == 7 || avc == 8;
}
#endif
__attribute__((visibility("default")))
int _oecc105(uint32_t session, const SampleDesc *samples, size_t n, const void *pattern) {
    static decrypt_fn f; if (!f) f = (decrypt_fn)real("_oecc105"); if (!f) return 28;
    if (!samples || n == 0 || n > MAXS) return f(session, samples, n, pattern);
    SampleDesc tmp[MAXS]; int changed = 0;
    struct { int version, numFds, numInts, h; } nhs[MAXS];
    memcpy(tmp, samples, n * sizeof(SampleDesc));
    for (size_t i = 0; i < n; i++) {
        uintptr_t v = translate(&tmp[i].buffers.output_descriptor, "DecryptCENC");
        if (!v) continue;
#if MODE >= 5
        nhs[i].version = 12; nhs[i].numFds = 0; nhs[i].numInts = 1; nhs[i].h = (int)v;
        tmp[i].buffers.output_descriptor.buffer.secure.handle = &nhs[i];
#else
        tmp[i].buffers.output_descriptor.buffer.secure.handle = (void *)v;
#endif
        changed = 1;
    }
#if MODE >= 7
    /* CSD merge: sample 0 becomes CSD (clear) + original sample, written at offset 0 in one call */
    size_t merged = 0; int fd0 = dest_fd(&samples[0].buffers.output_descriptor);
    static uint8_t g_in[0x200000 + sizeof g_csd]; static SubSample g_sub[256];
    if (changed && g_csd_len && g_csd_sess == session && fd0 >= 0 && samples[0].subsamples && samples[0].subsamples_length > 0
        && samples[0].subsamples_length <= 256 && samples[0].buffers.input_data_length <= 0x200000) {
        size_t in = samples[0].buffers.input_data_length;
        memcpy(g_in, g_csd, g_csd_len); memcpy(g_in + g_csd_len, samples[0].buffers.input_data, in);
        memcpy(g_sub, samples[0].subsamples, samples[0].subsamples_length * sizeof(SubSample));
        g_sub[0].num_bytes_clear += g_csd_len;
        tmp[0].buffers.input_data = g_in; tmp[0].buffers.input_data_length = in + g_csd_len; tmp[0].subsamples = g_sub;
        tmp[0].buffers.output_descriptor.buffer.secure.handle_length += g_csd_len;   /* dmabuf is 2 MB; length was the sample's */
        for (size_t i = 1; i < n; i++)
            if (dest_fd(&samples[i].buffers.output_descriptor) == fd0) {
                tmp[i].buffers.output_descriptor.buffer.secure.offset += g_csd_len;
                tmp[i].buffers.output_descriptor.buffer.secure.handle_length += g_csd_len;
            }
        merged = g_csd_len;
    }
#endif
#if MODE >= 9
    uint32_t rh[MAXS], rl[MAXS]; int rf[MAXS]; int nr = 0;
#endif
#if MODE >= 8
    if (changed) {   /* size each destination's TA region for what is about to be written */
        for (size_t i = 0; i < n; i++) {
            int fd = dest_fd(&samples[i].buffers.output_descriptor); if (fd < 0) continue;
            int first = 1; for (size_t k = 0; k < i; k++) if (dest_fd(&samples[k].buffers.output_descriptor) == fd) first = 0;
            if (!first) continue;
            size_t need = 0;
            for (size_t k = i; k < n; k++) if (dest_fd(&samples[k].buffers.output_descriptor) == fd) {
                size_t e = tmp[k].buffers.output_descriptor.buffer.secure.offset + tmp[k].buffers.input_data_length; if (e > need) need = e; }
#if MODE >= 9
            uint32_t h = prepare_region(session, fd, (uint32_t)need); if (h) { rf[nr] = fd; rh[nr] = h; rl[nr++] = (uint32_t)need; }
#else
            uint32_t h = prepare_handle(fd, (uint32_t)need);
#endif
            if (h) for (size_t k = i; k < n; k++) if (dest_fd(&samples[k].buffers.output_descriptor) == fd) nhs[k].h = (int)h;
        }
    }
#endif
    int r = f(session, changed ? tmp : samples, n, pattern);
#if MODE >= 9
    if (!r) for (int i = 0; i < nr; i++) region_set(rf[i], rh[i], rl[i]);
#endif
    if (r) LOGE("DecryptCENC -> %d (mode %d, translated %d)", r, MODE, changed);
#if MODE >= 7
    if (merged) { LOGI("CSD merge: %zu CSD bytes prepended to a %zu-byte sample (%zu subsamples, %zu samples) -> %d", merged,
                       samples[0].buffers.input_data_length, samples[0].subsamples_length, n, r); g_csd_len = 0; }
#endif
#if MODE >= 6
    if (!r && changed) {
        int done[MAXS]; int nd = 0;
        for (size_t i = 0; i < n; i++) {
            int fd = dest_fd(&samples[i].buffers.output_descriptor), seen = 0;
            if (fd < 0) continue;
            for (int k = 0; k < nd; k++) if (done[k] == fd) seen = 1;
            if (!seen) { done[nd++] = fd; publish_paddr(fd, "DecryptCENC"); }
        }
    }
#endif
    return r;
}

__attribute__((visibility("default")))
int _oecc93(uint32_t session, const uint8_t *data, size_t len, const DestBufferDesc *out, uint8_t flags) {
    static copy_fn f; if (!f) f = (copy_fn)real("_oecc93"); if (!f) return 28;
    if (!out) return f(session, data, len, out, flags);
    DestBufferDesc d = *out; uintptr_t v = translate(&d, "CopyBuffer");
#if MODE >= 5
    struct { int version, numFds, numInts, h; } nh1 = { 12, 0, 1, (int)v };
#if MODE >= 8
#if MODE >= 9
    uint32_t need = v ? (uint32_t)(out->buffer.secure.offset + len) : 0;
    if (v) { uint32_t h = prepare_region(session, dest_fd(out), need); if (h) nh1.h = (int)h; }
#else
    if (v) { uint32_t h = prepare_handle(dest_fd(out), (uint32_t)(out->buffer.secure.offset + len)); if (h) nh1.h = (int)h; }
#endif
#endif
    if (v) d.buffer.secure.handle = &nh1;
#else
    if (v) d.buffer.secure.handle = (void *)v;
#endif
    int r = f(session, data, len, v ? &d : out, flags);
#if MODE >= 9
    if (!r && v) region_set(dest_fd(out), (uint32_t)nh1.h, need);
#endif
    if (r) LOGE("CopyBuffer -> %d (mode %d, translated %d)", r, MODE, v != 0);
#if MODE >= 7
    if (!r && v && is_csd(data, len)) {   /* H.264 sends SPS and PPS as two CSD buffers: accumulate */
        if (g_csd_sess != session) g_csd_len = 0;
        if (g_csd_len + len <= sizeof g_csd) { memcpy(g_csd + g_csd_len, data, len); g_csd_len += len; g_csd_sess = session; }
        LOGI("CSD seen (%zu bytes, %zu pending), merging into next frame", len, g_csd_len);
    }
#endif
#if MODE >= 6
    if (!r && v) publish_paddr(dest_fd(out), "CopyBuffer");
#endif
    return r;
}
