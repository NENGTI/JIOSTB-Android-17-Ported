/* Link-time stand-ins so the shim gets DT_NEEDED on bionic's libc/liblog/libdl (resolved for real at runtime). */
#ifdef LIBC
int open(const char *p, int f, ...) { return -1; } int ioctl(int fd, int r, ...) { return -1; }
int *__errno(void) { return 0; } int read(int f, void *b, unsigned n) { return -1; } int close(int f) { return -1; } int snprintf(char *s, unsigned n, const char *f, ...) { return 0; } void *mmap(void *a, unsigned l, int p, int f, int fd, long o) { return 0; } int munmap(void *a, unsigned l) { return 0; } void *memcpy(void *d, const void *s, unsigned n) { return d; }
#endif
#ifdef LIBLOG
int __android_log_print(int p, const char *t, const char *f, ...) { return 0; }
#endif
#ifdef LIBDL
void *dlopen(const char *n, int f) { return 0; } void *dlsym(void *h, const char *s) { return 0; }
#endif
#ifdef REALOEM
int _oecc105(void) { return 0; }
#endif
