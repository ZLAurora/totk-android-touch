/* Strict main patch decoding. IPS parsing/instruction classification adapted from PR #58.
 * No parsing or validation operation writes game memory. */
#pragma once
#include "mod_safety.h"
#include <stdio.h>
#include <strings.h>
#include <ctype.h>
#define MOD_IPS_RECORDS 4096u
#define MOD_IPS_FILE_MAX (1u << 20)
#define MOD_PATCH_RECORDS 65536u
#define MOD_PATCH_BYTES (64u << 20)
typedef struct {
    uint64_t addr; uint32_t len; const uint8_t *data; uint8_t fill,rle;
    const char *mod_id,*file;
} ModIpsRecord;
/* 0: a decoded instruction that names no x18 and is no system instruction; 1: names x18 (a conditional compare with the
   immediate 18 and a prefetch with operation 18 are taken for one); 2: an exception, system or hint instruction other
   than nop; 3: not one of the forms decoded here. */
static inline int mod_ips_insn(uint32_t w) {
    unsigned rd = w & 31, rn = w >> 5 & 31, ra = w >> 10 & 31, rm = w >> 16 & 31, op = w >> 25 & 15;
    if ((op & 14) == 8) {                                   /* data processing, immediate */
        unsigned kind = w >> 23 & 7;                        /* 0,1 adr(p); 2 add/sub; 4 logical; 5 move wide; 6 bitfield; 7 extract */
        if (kind == 3) return 3;                            /* add/sub with tags */
        return rd == 18 || (kind != 0 && kind != 1 && kind != 5 && rn == 18) || (kind == 7 && rm == 18);
    }
    if ((op & 14) == 10) {                                  /* branches, exceptions, system */
        if ((w & 0x7c000000) == 0x14000000) return 0;       /* b, bl */
        if ((w & 0xff000010) == 0x54000000) return 0;       /* b.cond */
        if ((w & 0x7e000000) == 0x34000000 || (w & 0x7e000000) == 0x36000000) return rd == 18;   /* cbz, cbnz, tbz, tbnz */
        if ((w & 0xff9ffc1f) == 0xd61f0000 && (w >> 21 & 3) != 3) return rn == 18;   /* br, blr, ret: not eret, drps or the authenticated forms */
        if (w == 0xd503201f) return 0;                      /* nop */
        return w >> 24 == 0xd4 || w >> 24 == 0xd5 ? 2 : 3;
    }
    if ((op & 5) == 4) {                                    /* loads and stores */
        unsigned vec = w >> 26 & 1, group = w >> 28 & 3;    /* 0 exclusive / vector structures; 1 literal; 2 pair; 3 single */
        if (group == 1) return w >> 24 & 1 ? 3 : !vec && rd == 18;   /* literal: no base register; bit 24: memory tags, memory copies */
        if (group == 0 && !vec) {                           /* exclusive, ordered, compare and swap */
            if (w >> 24 & 1) return 3;
            if ((w >> 21 & 1) && ra == 31 && !(w >> 23 & 1)) return 3;   /* casp: pairs of registers, the second of each implied */
            return rn == 18 || rd == 18 || rm == 18 || ra == 18;
        }
        if (group == 0) return rn == 18 || rm == 18;        /* vector structures: base and post-index register */
        if (group == 2) return rn == 18 || (!vec && (rd == 18 || ra == 18));
        if (w >> 24 & 1) return rn == 18 || (!vec && rd == 18);                              /* unsigned offset */
        if (!(w >> 21 & 1)) return (w >> 10 & 3) == 2 ? 3 : rn == 18 || (!vec && rd == 18);  /* unscaled, post- and pre-index; not unprivileged */
        if ((w >> 10 & 3) != 2) return 3;                   /* atomic memory operations, ld64b / st64b (which write x16..x23), authenticated loads */
        return rn == 18 || rm == 18 || (!vec && rd == 18);  /* register offset */
    }
    if ((op & 7) == 5) {                                    /* data processing, register */
        if (rd == 18 || rn == 18 || rm == 18) return 1;
        return (w & 0x1f000000) == 0x1b000000 && ra == 18;  /* madd, msub and the long forms */
    }
    if ((op & 7) == 7) {                                    /* floating point and vector: v18 is an ordinary register */
        if ((w & 0x5f000000) == 0x1e000000 && (!(w >> 21 & 1) || !(w & 0xfc00))) {   /* scalar <-> integer, with or without fraction bits */
            unsigned code = w >> 16 & 7;                    /* scvtf, ucvtf and fmov from a general register read it; the others write one */
            return (code == 2 || code == 3 || code == 7 ? rn : rd) == 18;
        }
        if ((w & 0xbfe08400) == 0x0e000400 && (w >> 11 & 1))   /* dup and ins from a general register (read), smov and umov (written) */
            return (w >> 13 & 1 ? rd : rn) == 18;
        return 0;
    }
    return 3;                                               /* reserved, SVE, SME */
}

/* The text address a new instruction at a branches to, or UINT64_MAX when it is not a direct branch. */
static inline uint64_t mod_ips_target(uint32_t w, uint64_t a) {
    int64_t off;
    if ((w & 0x7c000000) == 0x14000000) { off = (int64_t)(w & 0x03ffffff); if (off & 0x02000000) off -= 0x04000000; }
    else if ((w & 0xff000010) == 0x54000000 || (w & 0x7e000000) == 0x34000000) { off = (int64_t)(w >> 5 & 0x7ffff); if (off & 0x40000) off -= 0x80000; }
    else if ((w & 0x7e000000) == 0x36000000) { off = (int64_t)(w >> 5 & 0x3fff); if (off & 0x2000) off -= 0x4000; }
    else return UINT64_MAX;
    return a + (uint64_t)(off * 4);
}

/* Parse an IPS32 or PATCH file. NULL and the records (pointing into f), or what is wrong with it. */
static inline const char *mod_ips_parse(const uint8_t *f, size_t size, ModIpsRecord *r, unsigned cap, unsigned *count) {
    *count = 0;
    if (size < 5) return "not an IPS file";
    int wide = !memcmp(f, "IPS32", 5);
    if (!wide && memcmp(f, "PATCH", 5)) return "not an IPS file (no IPS32 or PATCH header)";
    size_t on = wide ? 4 : 3, p = 5;
    for (;;) {
        if (size - p >= on && !memcmp(f + p, wide ? "EEOF" : "EOF", on)) { p += on; break; }
        if (size - p < on + 2) return "the file ends inside a record (or has no end marker)";
        uint64_t off = 0;
        for (size_t k = 0; k < on; k++) off = off << 8 | f[p + k];
        unsigned len = (unsigned)f[p + on] << 8 | f[p + on + 1];
        p += on + 2;
        ModIpsRecord rec = {0};
        if (!len) {                                         /* a run: count, byte */
            if (size - p < 3) return "the file ends inside a record (or has no end marker)";
            rec.len = (unsigned)f[p] << 8 | f[p + 1]; rec.fill = f[p + 2]; rec.rle = 1; p += 3;
            if (!rec.len) return "a run of no bytes";
        } else {
            if (size - p < len) return "the file ends inside a record (or has no end marker)";
            rec.len = len; rec.data = f + p; p += len;
        }
        if (off < 0x100) return "a record inside the NSO header (offsets count its 0x100 bytes)";
        rec.addr = off - 0x100;
        if (*count == cap) return "too many records";
        r[(*count)++] = rec;
    }
    return p == size ? NULL : "bytes after the end marker";
}


static inline int mod_patch_order(const void *a,const void *b) {
    const ModIpsRecord *x=a,*y=b;return x->addr<y->addr?-1:x->addr>y->addr;
}
static inline const char *mod_pchtxt_parse(uint8_t *text,size_t size,ModIpsRecord *r,unsigned cap,
                                         unsigned *count,uint8_t id[32]) {
    *count=0;int identity=0,enabled=0,state=0,shift_seen=0;size_t pos=0;
    if(size>=3&&!memcmp(text,"\xef\xbb\xbf",3))pos=3;
    while(pos<size) {
        size_t begin=pos;while(pos<size&&text[pos]!='\n')pos++;
        size_t n=pos-begin;if(pos<size)text[pos++]=0;
        if(n>8192)return "pchtxt line exceeds 8192 bytes";
        char *line=(char *)text+begin;
        if(memchr(line,0,n))return "NUL in pchtxt";
        if(n&&line[n-1]=='\r')line[--n]=0;
        /* Buffer must have one spare NUL, also when the last line has no LF. */
        line[n]=0;
        char *comment=strstr(line,"//");if(comment)*comment=0;
        comment=strchr(line,'#');if(comment)*comment=0;
        comment=strchr(line,';');if(comment)*comment=0;
        while(*line==' '||*line=='\t')line++;
        size_t len=strlen(line);while(len&&(line[len-1]==' '||line[len-1]=='\t'))line[--len]=0;
        if(!*line)continue;
        if(!strcmp(line,"@stop"))break;
        if(!strncmp(line,"@nsobid-",8)) {
            if(identity||state||!mods_build_id(line+8,id))return "missing, duplicate or incomplete pchtxt build ID";
            identity=1;continue;
        }
        if(!strcmp(line,"@enabled")||!strcmp(line,"@disabled")) {
            if(!identity)return "pchtxt section before build ID";
            state=1;enabled=!strcmp(line,"@enabled");continue;
        }
        if(!strncmp(line,"@flag ",6)) {
            const char *flag=line+6;
            if(!strcmp(flag,"print_values"))continue;
            if(!strncmp(flag,"offset_shift ",13)&&!shift_seen&&(!strcmp(flag+13,"0")||!strcmp(flag+13,"0x0")||!strcmp(flag+13,"0x100"))) {
                shift_seen=1;continue; /* text addresses are already module-relative */
            }
            return "unsupported pchtxt flag";
        }
        if(*line=='@')return "unsupported pchtxt directive";
        if(!identity||!state)return "pchtxt write before identity/section";
        char *space=strpbrk(line," \t");
        if(!space)return "malformed pchtxt write";
        *space++=0;size_t offlen=strlen(line);
        if(!offlen||offlen>16)return "invalid pchtxt offset";
        uint64_t off=0;
        for(size_t i=0;i<offlen;i++) {
            unsigned c=(unsigned char)line[i],v;
            if(c>='0'&&c<='9')v=c-'0';else if(c>='a'&&c<='f')v=c-'a'+10;else if(c>='A'&&c<='F')v=c-'A'+10;else return "invalid pchtxt offset";
            off=(off<<4)|v;
        }
        while(*space==' '||*space=='\t')space++;
        size_t bytes=strlen(space);
        if(!bytes||bytes%2||strspn(space,"0123456789abcdefABCDEF")!=bytes)return "malformed pchtxt hex bytes";
        bytes/=2;if(bytes>UINT32_MAX||bytes>UINT64_MAX-off)return "pchtxt range overflow";
        if(!enabled)continue;
        if(*count==cap)return "too many patch records";
        if(!mods_unhex(space,bytes*2,(uint8_t *)space,bytes))return "malformed pchtxt bytes";
        r[(*count)++]=(ModIpsRecord){.addr=off,.len=(uint32_t)bytes,.data=(uint8_t *)space};
    }
    return identity?NULL:"missing pchtxt build ID";
}

typedef const char *(*ModReservation)(uint64_t offset,uint64_t length,uint64_t text_end,uint64_t file_size);
/* Complete selected-set validation, against immutable safety metadata, before the
 * first memcpy. Sorting never changes winner/order semantics: overlaps are errors. */
static inline const char *mod_patch_check(const ModSafety *s,ModIpsRecord *r,unsigned n,
                                         ModReservation reserved,uint64_t file_size,unsigned *bad,unsigned *other) {
    qsort(r,n,sizeof *r,mod_patch_order);uint64_t expanded=0;
    for(unsigned i=0;i<n;i++) {
        *bad=i;*other=i;uint64_t a=r[i].addr,z=r[i].len;
        if(!z||z>UINT64_MAX-a)return "patch range overflow";
        if(i&&a<r[i-1].addr+r[i-1].len){*other=i-1;return "patch records overlap";}
        if(z>MOD_PATCH_BYTES-expanded)return "expanded patch set exceeds 64 MiB";
        expanded+=z;
        const char *owner=reserved?reserved(a,z,s->text_end,file_size):NULL;
        if(owner)return owner;
        const ModSafetyRange *over=mods_safety_overlap(s,a,z);
        if(over)return over->head==UINT64_MAX?"loader metadata or relocated pointer":"rewritten original span";
        if(a<s->text_end&&z<=s->text_end-a) {
            if((a|z)&3)return "text writes must be whole aligned instructions";
            for(uint64_t p=0;p<z;p+=4) {
                uint32_t word;if(r[i].rle)word=r[i].fill*0x01010101u;else memcpy(&word,r[i].data+p,4);
                int kind=mod_ips_insn(word);
                if(kind)return kind==1?"new instruction names x18":kind==2?"new system/exception/hint instruction":"unknown instruction form";
                uint64_t target=mod_ips_target(word,a+p);
                if(target!=UINT64_MAX) {
                    const ModSafetyRange *t=mods_safety_overlap(s,target,4);
                    if((target&3)||target>=s->text_end||(t&&t->head!=target))return "branch targets non-executable text or rewritten tail";
                }
            }
        } else if(!(a>=s->ro_start&&a<=s->ro_end&&z<=s->ro_end-a)&&
                  !(a>=s->data_start&&a<=s->data_end&&z<=s->data_end-a))
            return "write outside original initialized segments (BSS/gap/rewrite area)";
    }
    return NULL;
}
static inline void mod_patch_apply(uint8_t *image,const ModIpsRecord *r,unsigned n) {
    for(unsigned i=0;i<n;i++) {
        if(r[i].rle)memset(image+r[i].addr,r[i].fill,r[i].len);
        else memcpy(image+r[i].addr,r[i].data,r[i].len);
    }
}
