/* Exact original-address safety metadata. Little endian on disk, independent of TOTKTAB1.
 * Header (256 bytes), sorted 24-byte ranges, then SHA-256 of all preceding bytes (32 bytes).
 * The compiled whole-file pin authenticates the ranges; the trailer detects incomplete writes. */
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
#define MOD_SAFETY_HEADER 256u
#define MOD_SAFETY_MAX (32u << 20)
#define MOD_SAFETY_NAME "mod-safety-v1.bin"
#define MOD_MAIN_BUILD_ID "277178b7dba1b6d4949a84778d4abc58b31b34f500000000000000000000000000"
/* head == UINT64_MAX: metadata/relocation, never a branch destination. */
typedef struct { uint64_t start, end, head; } ModSafetyRange;
typedef struct {
    uint8_t build_id[32];
    char image_sha[65];
    uint64_t text_end, ro_start, ro_end, data_start, data_end;
    ModSafetyRange *ranges;
    size_t count;
} ModSafety;
static inline uint64_t mods_le(const uint8_t *p, unsigned n) {
    uint64_t v=0; for(unsigned i=0;i<n;i++)v|=(uint64_t)p[i]<<(8*i); return v;
}
static inline void mods_putle(uint8_t *p,uint64_t v,unsigned n) { for(unsigned i=0;i<n;i++)p[i]=(uint8_t)(v>>(8*i)); }
static inline int mods_unhex(const char *s,size_t n,uint8_t *out,size_t cap) {
    if(!n || n%2 || n/2>cap)return 0;
    for(size_t i=0;i<n;i++) {
        unsigned c=(unsigned char)s[i],v;
        if(c>='0'&&c<='9')v=c-'0'; else if(c>='a'&&c<='f')v=c-'a'+10; else if(c>='A'&&c<='F')v=c-'A'+10; else return 0;
        if(i%2)out[i/2]|=(uint8_t)v;else out[i/2]=(uint8_t)(v<<4);
    }
    if(n/2<cap)memset(out+n/2,0,cap-n/2);
    return 1;
}
static inline int mods_build_id(const char *s,uint8_t out[32]) {
    size_t n=strlen(s); return n>=40&&n<=64&&mods_unhex(s,n,out,32);
}
static inline int mods_range_order(const void *a,const void *b) {
    const ModSafetyRange *x=a,*y=b;
    return x->start<y->start?-1:x->start>y->start?1:x->end<y->end?-1:x->end>y->end;
}
static inline void mods_safety_free(ModSafety *s) { free(s->ranges); memset(s,0,sizeof *s); }
/* Input digest/trailer is checked by the caller's SHA implementation before decoding. */
static inline const char *mods_safety_decode(const uint8_t *b,size_t n,const char *image,ModSafety *s) {
    if(n<MOD_SAFETY_HEADER+32||n>MOD_SAFETY_MAX||memcmp(b,"TOTKMSF1",8)||mods_le(b+8,4)!=1)return "invalid safety header";
    size_t count=(size_t)mods_le(b+12,4);
    if(count>(n-MOD_SAFETY_HEADER-32)/24||n!=MOD_SAFETY_HEADER+24*count+32)return "invalid safety bounds";
    if(memcmp(b+16,"main\0\0\0\0",8)||memcmp(b+24,"v143\0\0\0\0",8))return "safety module/version mismatch";
    uint8_t expected[32];mods_unhex(MOD_MAIN_BUILD_ID,64,expected,32);
    if(memcmp(b+32,expected,32)||memcmp(b+64,image,64))return "stale safety identity";
    for(size_t i=168;i<MOD_SAFETY_HEADER;i++)if(b[i])return "invalid safety reserved bytes";
    memset(s,0,sizeof *s);memcpy(s->build_id,b+32,32);memcpy(s->image_sha,b+64,64);
    s->text_end=mods_le(b+128,8);s->ro_start=mods_le(b+136,8);s->ro_end=mods_le(b+144,8);
    s->data_start=mods_le(b+152,8);s->data_end=mods_le(b+160,8);
    if(!s->text_end||(s->text_end&3)||s->text_end>s->ro_start||s->ro_start>s->ro_end||s->ro_end>s->data_start||s->data_start>s->data_end)return "invalid original segments";
    s->ranges=calloc(count?count:1,sizeof *s->ranges);if(!s->ranges)return "out of memory";s->count=count;
    for(size_t i=0;i<count;i++) {
        const uint8_t *p=b+MOD_SAFETY_HEADER+24*i;
        ModSafetyRange r={mods_le(p,8),mods_le(p+8,8),mods_le(p+16,8)};
        if(r.start>=r.end||r.end>s->data_end||(i&&s->ranges[i-1].end>r.start)||
           (r.head!=UINT64_MAX&&(r.head!=r.start||(r.head&3)||r.end>s->text_end))) {mods_safety_free(s);return "invalid safety intervals";}
        s->ranges[i]=r;
    }
    return NULL;
}
static inline const ModSafetyRange *mods_safety_overlap(const ModSafety *s,uint64_t a,uint64_t n) {
    size_t lo=0,hi=s->count;while(lo<hi){size_t m=lo+(hi-lo)/2;if(s->ranges[m].end<=a)lo=m+1;else hi=m;}
    return lo<s->count&&n&&(s->ranges[lo].start<=a||s->ranges[lo].start-a<n)?&s->ranges[lo]:NULL;
}
