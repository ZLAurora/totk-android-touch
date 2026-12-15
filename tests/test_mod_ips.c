/* Synthetic patch records only. Parser and instruction-form fixtures adapted from PR #58. */
#include "../games/totk/runtime/mod_patch.h"
#include "test_mod_ips_forms.h"
#include <assert.h>
#define NOP 0xd503201fu
static unsigned cases,failed;
#define CHECK(c,what) do{cases++;if(!(c)){failed++;fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,what);}}while(0)
/* An IPS32 file from records {offset, length, bytes}; a NULL bytes pointer makes a run of the byte in `fill`. */
typedef struct { uint32_t off; uint16_t len; const void *bytes; uint8_t fill; } Rec;
static size_t make(uint8_t *out, const Rec *r, unsigned n) {
    size_t p = 0;
    memcpy(out, "IPS32", 5); p = 5;
    for (unsigned i = 0; i < n; i++) {
        out[p++] = (uint8_t)(r[i].off >> 24); out[p++] = (uint8_t)(r[i].off >> 16); out[p++] = (uint8_t)(r[i].off >> 8); out[p++] = (uint8_t)r[i].off;
        if (r[i].bytes) { out[p++] = (uint8_t)(r[i].len >> 8); out[p++] = (uint8_t)r[i].len; memcpy(out + p, r[i].bytes, r[i].len); p += r[i].len; }
        else { out[p++] = 0; out[p++] = 0; out[p++] = (uint8_t)(r[i].len >> 8); out[p++] = (uint8_t)r[i].len; out[p++] = r[i].fill; }
    }
    memcpy(out + p, "EEOF", 4);
    return p + 4;
}
static void parser(void) {
    uint8_t f[256];
    ModIpsRecord r[4];
    unsigned n;
    const uint32_t word = 0x52804008;
    Rec two[2] = {{0x200, 4, &word, 0}, {0x2300, 0x20, NULL, 0xab}};
    size_t size = make(f, two, 2);
    CHECK(!mod_ips_parse(f, size, r, 4, &n) && n == 2, "IPS32 with a record and a run");
    CHECK(r[0].addr == 0x100 && r[0].len == 4 && !r[0].rle && !memcmp(r[0].data, &word, 4), "record: address without the NSO header");
    CHECK(r[1].addr == 0x2200 && r[1].len == 0x20 && r[1].rle && r[1].fill == 0xab, "run: count and byte");
    static const uint8_t classic[] = {'P', 'A', 'T', 'C', 'H', 0x00, 0x02, 0x00, 0x00, 0x02, 0xaa, 0xbb, 'E', 'O', 'F'};
    CHECK(!mod_ips_parse(classic, sizeof classic, r, 4, &n) && n == 1 && r[0].addr == 0x100 && r[0].len == 2, "classic PATCH with 3-byte offsets");
    CHECK(mod_ips_parse(f, size - 1, r, 4, &n) != NULL, "end marker cut short");
    CHECK(mod_ips_parse(f, 9, r, 4, &n) != NULL, "cut inside the first record");
    CHECK(mod_ips_parse(f, 3, r, 4, &n) != NULL, "shorter than a header");
    CHECK(mod_ips_parse((const uint8_t *)"IPS33EEOF", 9, r, 4, &n) != NULL, "another header");
    f[size] = 0; CHECK(mod_ips_parse(f, size + 1, r, 4, &n) != NULL, "a byte after the end marker");
    CHECK(mod_ips_parse(f, size, r, 1, &n) != NULL, "more records than the table holds");
    Rec header[1] = {{0xfc, 4, &word, 0}};
    CHECK(mod_ips_parse(f, make(f, header, 1), r, 4, &n) != NULL, "record inside the NSO header");
    Rec empty[1] = {{0x200, 0, NULL, 0}};
    CHECK(mod_ips_parse(f, make(f, empty, 1), r, 4, &n) != NULL, "a run of no bytes");
    CHECK(!mod_ips_parse((const uint8_t *)"IPS32EEOF", 9, r, 4, &n) && n == 0, "a file with no record is valid and empty");
}

static void instructions(void) {
    static const struct { uint32_t word; int kind; const char *what; } t[] = {
        {NOP, 0, "nop"}, {0x52804008, 0, "mov w8, #0x200"}, {0xd2808009, 0, "mov x9, #0x400"}, {0x91004820, 0, "add x0, x1, #18"},
        {0x14000001, 0, "b"}, {0x94000001, 0, "bl"}, {0x54000040, 0, "b.eq"}, {0xd65f03c0, 0, "ret"}, {0xb4000040, 0, "cbz x0"},
        {0xa9bf7bfd, 0, "stp x29, x30, [sp, #-16]!"}, {0xf9400020, 0, "ldr x0, [x1]"}, {0x18000040, 0, "ldr w0, literal"},
        {0x3dc00012, 0, "ldr q18, [x0]"}, {0x9e660020, 0, "fmov x0, d1"}, {0x1e202820, 0, "fadd s0, s1, s0"}, {0xaa0103e0, 0, "mov x0, x1"},
        {0xd2800032, 1, "mov x18, #1"}, {0x91000640, 1, "add x0, x18, #1"}, {0xaa1203e0, 1, "mov x0, x18"}, {0xf9400240, 1, "ldr x0, [x18]"},
        {0xf9400012, 1, "ldr x18, [x0]"}, {0xa9004be0, 1, "stp x0, x18, [sp]"}, {0xf8726820, 1, "ldr x0, [x1, x18]"},
        {0x9b024820, 1, "madd x0, x1, x2, x18"}, {0xd61f0240, 1, "br x18"}, {0xb4000052, 1, "cbz x18"}, {0x58000052, 1, "ldr x18, literal"},
        {0xd4000001, 2, "svc #0"}, {0xd53bd040, 2, "mrs x0, tpidr_el0"}, {0xd51bd040, 2, "msr tpidr_el0, x0"}, {0xd53be020, 2, "mrs x0, cntpct_el0"},
        {0x9e670012, 0, "fmov d18, x0"}, {0x00000000, 3, "udf"}, {0x05200000, 3, "an SVE encoding"}, {0x91800000, 3, "add with tags"},
        {0xd9200000, 3, "stg (memory tags)"}, {0x54000050, 3, "bc.eq"}, {0xd503233f, 2, "paciasp (a hint)"}, {0xd503203f, 2, "yield"}, {0xd4200000, 2, "brk"},
        {0xf83fd010, 3, "ld64b x16, [x0] (writes x16..x23)"}, {0xf83f9010, 3, "st64b"}, {0xd69f03e0, 3, "eret"}, {0xd6bf03e0, 3, "drps"}, {0xd61f081f, 3, "braaz x0"},
        {0xd63f0020, 0, "blr x1"}, {0xd61f0200, 0, "br x16"}, {0x48207c82, 3, "casp x0, x1, x2, x3, [x4]"}, {0xc8a07c41, 0, "cas x0, x1, [x2]"}, {0xc8b27c41, 1, "cas x18, x1, [x2]"},
        {0xf8200041, 3, "ldadd x0, x1, [x2]"}, {0xf8400841, 3, "ldtr x1, [x2]"}, {0xf8408441, 0, "ldr x1, [x2], #8"}, {0x1d000400, 3, "a memory copy encoding"},
    };
    for (unsigned i = 0; i < sizeof t / sizeof *t; i++) CHECK(mod_ips_insn(t[i].word) == t[i].kind, t[i].what);
    for (unsigned i = 0; i < sizeof ips_forms / sizeof *ips_forms; i++) CHECK(mod_ips_insn(ips_forms[i].word) == ips_forms[i].kind, ips_forms[i].what);
}


static void complete_set(void) {
 ModSafetyRange ranges[]={{0x40,0x44,0x40},{0x80,0x98,0x80},{0x400,0x408,0x400},{0x2100,0x2124,UINT64_MAX},{0x3100,0x3108,UINT64_MAX}};
 ModSafety s={.text_end=0x1000,.ro_start=0x2000,.ro_end=0x2f00,.data_start=0x3000,.data_end=0x3400,.ranges=ranges,.count=5};
 uint32_t mov=0x52804008,branch_head=0x17ffffd0,branch_tail=0x17ffffe1;uint8_t bytes[16]={1,2,3,4},image[0x4000]={0},before[0x4000];unsigned bad,other;
 ModIpsRecord r[4]={{.addr=0x100,.len=4,.data=(uint8_t *)&mov},{.addr=0x3200,.len=4,.data=bytes}};
 CHECK(!mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other),"disjoint text and initialized data accepted");
 mod_patch_apply(image,r,2);CHECK(!memcmp(image+0x100,&mov,4)&&!memcmp(image+0x3200,bytes,4),"exact writes");memcpy(before,image,sizeof image);
 r[1].addr=0x3400;CHECK(mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other)!=NULL,"BSS refused");CHECK(!memcmp(image,before,sizeof image),"last-record failure performs no writes");
 r[1].addr=0x2f00;CHECK(mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other)!=NULL,"original rodata padding refused");
 for(unsigned i=0;i<8;i++){r[1].addr=0x3100+i;r[1].len=1;CHECK(mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other)!=NULL,"every byte of relocation refused");}
 r[1].addr=0x2102;CHECK(mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other)!=NULL,"build note metadata refused");
 r[0].addr=0x84;r[0].len=4;CHECK(mod_patch_check(&s,r,1,NULL,sizeof image,&bad,&other)!=NULL,"exact rewritten tail refused");
 r[0].addr=0x98;CHECK(!mod_patch_check(&s,r,1,NULL,sizeof image,&bad,&other),"first executing word after exact window accepted");
 r[0].addr=0x100;r[0].data=(uint8_t *)&branch_head;CHECK(!mod_patch_check(&s,r,1,NULL,sizeof image,&bad,&other),"branch to rewrite head accepted");
 r[0].data=(uint8_t *)&branch_tail;CHECK(mod_patch_check(&s,r,1,NULL,sizeof image,&bad,&other)!=NULL,"branch to bypassed tail refused");
 r[0]=(ModIpsRecord){.addr=0x3200,.len=4,.data=bytes,.file="one.ips"};r[1]=(ModIpsRecord){.addr=0x3200,.len=4,.data=bytes,.file="two.pchtxt"};
 CHECK(mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other)!=NULL&&bad!=other,"cross-format identical writes still overlap");
 r[1].addr=0x3204;CHECK(!mod_patch_check(&s,r,2,NULL,sizeof image,&bad,&other),"adjacent records accepted");
}
static void pchtxt(void) {
 uint8_t text[1024];ModIpsRecord r[8];unsigned n;uint8_t id[32],expected[32];mods_unhex(MOD_MAIN_BUILD_ID,64,expected,32);
 const char *good="\xef\xbb\xbf@nsobid-277178B7DBA1B6D4949A84778D4ABC58B31B34F5\r\n@flag offset_shift 0x100\r\n@flag print_values\n@enabled\n00000100 1F2003D5 // nop\n@disabled\n00000104 FFFFFFFF\n@enabled\n00003200 AABB\n@stop\nannotation is not payload";
 strcpy((char *)text,good);CHECK(!mod_pchtxt_parse(text,strlen(good),r,8,&n,id)&&n==2&&!memcmp(id,expected,32),"BOM CRLF disabled sections and stop");
 CHECK(r[0].addr==0x100&&r[0].data[0]==0x1f&&r[1].addr==0x3200,"offset shift is not subtracted twice; hex decoded in place");
 const char *bad[]={"@enabled\n100 0102", "@nsobid-277178B7DBA1B6D4949A84778D4ABC58\n@enabled\n100 0102", "@flag offset_shift 4", "@nsobid-277178B7DBA1B6D4949A84778D4ABC58B31B34F5\n100 0102", "@nsobid-277178B7DBA1B6D4949A84778D4ABC58B31B34F5\n@enabled\n100 0G", "@nsobid-277178B7DBA1B6D4949A84778D4ABC58B31B34F5\n@enabled\n100 0"};
 for(unsigned i=0;i<sizeof bad/sizeof *bad;i++){strcpy((char *)text,bad[i]);CHECK(mod_pchtxt_parse(text,strlen(bad[i]),r,8,&n,id)!=NULL,"malformed pchtxt refused");}
 CHECK(!mods_build_id("277178B7DBA1B6D4949A84778D4ABC58",id),"16-byte build prefix refused");
}
int main(void){parser();instructions();complete_set();pchtxt();return failed?1:0;}
