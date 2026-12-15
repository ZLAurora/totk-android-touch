/* v143 built-in ownership. Patch declarations and preflight expand the SAME site lists.
 * Reserve guards too, irrespective of launch settings. No guest bytes live here. */
#pragma once
#include <stdint.h>
#include <stddef.h>
#define MOD_PATCH_ROW(off,word) {off,word},
#define MOD_OFFSET_ROW(off,word) off,
#define MOD_BUILTIN_FXAA(X) X(0x586944,0x3906301f)
#define MOD_BUILTIN_FPS60(X) \
    X(0x2db204, 0x7100055f) \
    X(0x2db208, 0x1a9fa52a) \
    X(0x2db22c, 0xd503201f) \
    X(0x2db360, 0x710005bf) \
    X(0x2db36c, 0x1a9fc5ac) \
    X(0x2db340, 0x52800028) \
    X(0x2db34c, 0x1a9fa555)
#define MOD_BUILTIN_HYSTERESIS(X) \
    X(0x2db2b8, 0x528000cc) \
    X(0x2db354, 0x5280004c) \
    X(0x2db3f0, 0x52800049)
#define MOD_BUILTIN_HARDENING(X) \
    X(0x0a7ac4, 0) \
    X(0x95dd24, 0) \
    X(0x6155e4, 0) \
    X(0x615660, 0) \
    X(0x45c700, 0) \
    X(0x2b23c7c, 0) \
    X(0x42c3bc, 0) \
    X(0xa5a188, 0) \
    X(0x2db238, 0) \
    X(0xa5a670, 0)
#define MOD_BUILTIN_PREDICATES(X) \
    X(0xa5a18c, 0) \
    X(0xa5a660, 0) \
    X(0xa5a664, 0) \
    X(0xa5a668, 0) \
    X(0xa5a66c, 0) \
    X(0xa5a674, 0)
#define MOD_BUILTIN_CLOTH(X) \
    X(0x246eac, 0) \
    X(0x345904, 0) \
    X(0x24944c, 0) \
    X(0x28bc98, 0)
#define MOD_BUILTIN_REALTIME(X) \
    X(0x3e5658, 0) \
    X(0x2daa54, 0) \
    X(0x2daa58, 0) \
    X(0x2daa6c, 0) \
    X(0x2daa70, 0) \
    X(0x2daa74, 0) \
    X(0x2daa78, 0)
#define MOD_BUILTIN_BOUNCE(X) \
    X(0x562a64, 0) \
    X(0x562a68, 0) \
    X(0x562a6c, 0)
#define MOD_BUILTIN_SHADOW_RES(X) \
    X(0x6835a4, 0x5280000b|(n<<5)) \
    X(0x6835a8, 0x14000017) \
    X(0x683604, 0) \
    X(0x683608, 0) \
    X(0x68360c, 0) \
    X(0x683610, 0) \
    X(0x683614, 0) \
    X(0x683618, 0) \
    X(0x68361c, 0) \
    X(0x683620, 0) \
    X(0x683624, 0) \
    X(0x683628, 0) \
    X(0x68362c, 0) \
    X(0x683630, 0) \
    X(0x683634, 0) \
    X(0x683638, 0)
#define MOD_BUILTIN_FAR(X) \
    X(0x628c20, 0) \
    X(0x628c28, 0) \
    X(0x628c30, 0) \
    X(0x628c34, 0) \
    X(0x628c38, 0) \
    X(0x628c3c, 0)
#define MOD_BUILTIN_CASCADES(X) \
    X(0x683418, 0) \
    X(0x6834f8, 0) \
    X(0x6834fc, 0) \
    X(0x683500, 0) \
    X(0x683504, 0) \
    X(0x683518, 0) \
    X(0x68351c, 0) \
    X(0x68362c, 0)
#define MOD_BUILTIN_POINT(X) \
    X(0xb866b0, 0) \
    X(0xb866b4, 0) \
    X(0xb866b8, 0) \
    X(0xb866bc, 0) \
    X(0xb866c0, 0) \
    X(0xb866c4, 0) \
    X(0xb87574, 0)
#define MOD_BUILTIN_DRS_UNIT(X) \
    X(0x2d02094, 0)
#define MOD_BUILTIN_DRS60(X) \
    X(0x584e84, 0) \
    X(0x584e88, 0) \
    X(0x584e8c, 0) \
    X(0x584e90, 0) \
    X(0x584790, 0) \
    X(0x584b68, 0) \
    X(0x0a1bb0, 0) \
    X(0x0a1bb4, 0)
#define MOD_BUILTIN_FRAMEGEN(X) \
    X(0x584e84, 0) \
    X(0x584e88, 0) \
    X(0x584e8c, 0) \
    X(0x584e90, 0) \
    X(0x584790, 0) \
    X(0x584b68, 0) \
    X(0x0a1bb0, 0) \
    X(0x0a1bb4, 0) \
    X(0x5848a8, 0) \
    X(0x5848ac, 0) \
    X(0x5848b0, 0)
#define MOD_BUILTIN_MENU(X) \
    X(0x105bbcc, 0) \
    X(0x105bbd0, 0)
#define MOD_BUILTIN_OUTPUT(X) \
    X(0xbdb578, 0) \
    X(0xbdb584, 0) \
    X(0x3dcb28, 0) \
    X(0x3dcb2c, 0) \
    X(0x3dcb30, 0)
#define MOD_BUILTIN_RENDER(X) \
    X(0x585e48, 0) \
    X(0x585e50, 0x2d420460) \
    X(0x585e54, 0) \
    X(0x585e60, 0xbd0cca61)
#define MOD_BUILTIN_BENCH(X) \
    X(0x68c0bc, 0) \
    X(0x68c0c0, 0) \
    X(0x68c0c4, 0) \
    X(0x68c0c8, 0) \
    X(0x68c0cc, 0) \
    X(0x68c0d0, 0) \
    X(0x68c0d4, 0) \
    X(0x68c0d8, 0) \
    X(0x68c0dc, 0) \
    X(0x68c0e0, 0) \
    X(0x68c0e4, 0) \
    X(0x68c0e8, 0) \
    X(0x68c0ec, 0) \
    X(0x68c0f0, 0) \
    X(0x68c0f4, 0) \
    X(0x68c0f8, 0) \
    X(0x68c0fc, 0) \
    X(0x68c100, 0) \
    X(0x68c104, 0) \
    X(0x68c108, 0) \
    X(0x68c10c, 0) \
    X(0x68c110, 0) \
    X(0x68c114, 0) \
    X(0x68c118, 0) \
    X(0x68c11c, 0) \
    X(0x68c120, 0) \
    X(0x68c124, 0) \
    X(0x68c128, 0) \
    X(0x68c540, 0) \
    X(0x68c544, 0) \
    X(0x68c760, 0) \
    X(0x68c764, 0) \
    X(0x68c768, 0) \
    X(0x68c76c, 0) \
    X(0x68c770, 0) \
    X(0x68c774, 0) \
    X(0x68c778, 0) \
    X(0x68c290, 0) \
    X(0x68c294, 0) \
    X(0x68c298, 0) \
    X(0x68c29c, 0) \
    X(0x68c2a0, 0) \
    X(0x68c2a4, 0) \
    X(0x68c2a8, 0) \
    X(0x68c2ac, 0)
#define MOD_BUILTIN_ASPECT(X) X(0x628c74,0) X(0xb43460,0) X(0x1ff04f4,0) X(0x253fbb0,0)
/* The native controller assumes its present-interval setter and double-buffer
 * configuration are unchanged: changing either fights host/native frame pacing,
 * even without directly overlapping one of our instruction replacements. */
#define MOD_BUILTIN_PACING(X) X(0x1047b2c,0) X(0xbe14a8,0)
typedef struct {uint64_t offset,length;const char *owner;} ModBuiltinRange;
static inline const char *mods_builtin_owner(uint64_t a,uint64_t z,uint64_t text_end,uint64_t file_size) {
    static const ModBuiltinRange ranges[]={
#define MOD_OWNER_ROW(off,word) {off,4,"60 FPS controller"},
        MOD_BUILTIN_FPS60(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"60 FPS hysteresis"},
        MOD_BUILTIN_HYSTERESIS(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"FPS60 hardening"},
        MOD_BUILTIN_HARDENING(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"FPS60 hardening"},
        MOD_BUILTIN_PREDICATES(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"cloth/hair real time"},
        MOD_BUILTIN_CLOTH(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"real-time frame step"},
        MOD_BUILTIN_REALTIME(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"slow-motion fix"},
        MOD_BUILTIN_BOUNCE(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"shadow resolution"},
        MOD_BUILTIN_SHADOW_RES(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"far clamp"},
        MOD_BUILTIN_FAR(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"shadow cascades"},
        MOD_BUILTIN_CASCADES(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"point shadows"},
        MOD_BUILTIN_POINT(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"DRS time unit"},
        MOD_BUILTIN_DRS_UNIT(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"DRS60"},
        MOD_BUILTIN_DRS60(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"DRS framegen"},
        MOD_BUILTIN_FRAMEGEN(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"menu capture"},
        MOD_BUILTIN_MENU(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"output resolution"},
        MOD_BUILTIN_OUTPUT(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"render resolution"},
        MOD_BUILTIN_RENDER(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"benchmark time"},
        MOD_BUILTIN_BENCH(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"camera aspect"},
        MOD_BUILTIN_ASPECT(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"native frame pacing"},
        MOD_BUILTIN_PACING(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
#define MOD_OWNER_ROW(off,word) {off,4,"FXAA"},
        MOD_BUILTIN_FXAA(MOD_OWNER_ROW)
#undef MOD_OWNER_ROW
    };
    for(size_t i=0;i<sizeof ranges/sizeof *ranges;i++)
        if(a<ranges[i].offset+ranges[i].length&&ranges[i].offset<a+z)return ranges[i].owner;
    /* The shared text-tail arena ends at thermal-step's +916 +108.
     * Do not mistake the rest of a host page for owned original rodata/data. */
    uint64_t arena=(text_end+15)&~15ULL;
    if((a<arena+1024&&arena<a+z)||a>=file_size)
        return "native generated veneers/data";
    return NULL;
}
