/*
 * libsecmem.so shim for Franklin r20 on the JHSC200 (32-bit ARM, no libc).
 * r20's Codec2 SecureVdecPool (libmediahal_videodec.so) dlopens libsecmem.so and requires
 * Secure_V2_{SessionCreate,SessionDestroy,InitSecurePool,EnableTVPMemory,DestroySecurePool,UpdateFrameInfo}.
 * The 2021 stock library lacks EnableTVPMemory and spells the other Secure_V2_DestorySecurePool.
 * Every other symbol resolves from the real library through DT_NEEDED (dlsym on a handle searches
 * dependencies breadth-first). GetFreeBlockCount and PoolFlush are deliberately absent: the decoder
 * null-checks both and falls back.
 */
int Secure_V2_DestorySecurePool(void *session);

__attribute__((visibility("default")))
int Secure_V2_DestroySecurePool(void *session) { return Secure_V2_DestorySecurePool(session); }

/* (session, mode 1|2) -> 0 ok. The 5.15 kernel already force-enables TVP memory
 * ("Force enable tvp" / "Enable tvp 1 size 102 MB" in r20 logs), so report success. */
__attribute__((visibility("default")))
int Secure_V2_EnableTVPMemory(void *session, int mode) { (void)session; (void)mode; return 0; }

/* r20's decoder also calls Secure_V2_InitSecurePool(session, index, usage, flags, ...) to set up a TA-side pool for the
 * channel (TA cmd 0x11c). The 2021 TA answers 0x1006, while the 5.15 kernel has already created the legacy pool for the
 * session (CMD 250) that the system-secure-uncached heap allocates from. Forward the call; if the TA refuses, report
 * success so the decoder keeps going on the kernel's pool. */
typedef int (*init_pool_fn)(void *, int, int, int, int, int);
void *dlopen(const char *name, int flags);
void *dlsym(void *h, const char *sym);
int __android_log_print(int prio, const char *tag, const char *fmt, ...);
__attribute__((visibility("default")))
int Secure_V2_InitSecurePool(void *session, int a1, int a2, int a3, int a4, int a5) {
    static init_pool_fn real;
    if (!real) { void *h = dlopen("/vendor/lib/teetz/libsecmR1.so", 2); real = h ? (init_pool_fn)dlsym(h, "Secure_V2_InitSecurePool") : 0; }
    int r = real ? real(session, a1, a2, a3, a4, a5) : -1;
    if (r) __android_log_print(5, "secmemshim", "InitSecurePool(%d,%d,%d,%#x,%#x) -> %#x from TA, reporting success (kernel legacy pool in use)", a1, a2, a3, a4, a5, r);
    return 0;
}

/* r20 decoder: Secure_V2_UpdateFrameInfo(session, a, handle, flags, unsigned *inout_size) (5 args). The 2021 lib's
 * export takes 6 args (reads a 6th as a pointer -> SIGSEGV) and its TA cmd 0x11d belongs to the V2 frame pool the 2021
 * TA does not implement. Frames live in individual dmabufs from the kernel legacy pool, so there is no pool to update:
 * accept and keep *inout_size. */
__attribute__((visibility("default")))
int Secure_V2_UpdateFrameInfo(void *session, unsigned a, unsigned handle, unsigned flags, unsigned *inout) {
    /* flags 6: CSD stored for merging; flags 8: frame the CSD is merged into. liboemcrypto shim mode 7 puts the CSD in
     * front of that frame, so the decoder must queue frame + CSD bytes. */
    static int n; static unsigned csd;
    unsigned before = inout ? *inout : 0;
    if (((flags & 0xf) == 6 || ((flags & 0xf) == 4 && csd)) && inout) csd += *inout;   /* H.264: SPS (6) then PPS (4) */
    else if ((flags & 0xf) == 8 && inout && csd) { *inout += csd; csd = 0; }
    if (n < 12) { n++; __android_log_print(4, "secmemshim", "UpdateFrameInfo(a=%#x handle=%#x flags=%#x size=%u -> %u)", a, handle, flags, before, inout ? *inout : 0); }
    return 0;
}

/* SecureVdecPool::acquire_free_slot_number asks Secure_V2_GetFreeBlockCount(session, a, b, &used, &free) how many frames
 * the V2 TA pool can still take. The 2021 lib has no such export, so the decoder saw 0 free slots, stopped taking input
 * and held every input buffer until EOS. Frames here live in their own dmabufs (no TA pool): always report room. */
__attribute__((visibility("default")))
int Secure_V2_GetFreeBlockCount(void *session, int a, int b, unsigned *used, unsigned *free_cnt) {
    if (used) *used = 0;
    if (free_cnt) *free_cnt = 64;
    return 0;
}
__attribute__((visibility("default")))
int Secure_V2_PoolFlush(void *session) { return 0; }
