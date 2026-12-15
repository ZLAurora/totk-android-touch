/* Shared managed-root syntax, protected paths and priority resolution. */
#pragma once
#include "mod_plan.h"
#include <inttypes.h>
typedef struct {char *path,*sha,*original;uint64_t size;} ModRomfsRow;
enum { MOD_ROMFS_HEAP=1, MOD_ROMFS_DRS=2, MOD_ROMFS_UI=4, MOD_ROMFS_GAMEOVER=8 };
typedef struct { const char *path,*owner,*setting; unsigned flag; } ModRomfsBuiltin;
static inline const ModRomfsBuiltin *mods_romfs_builtin(const char *path) {
    static const ModRomfsBuiltin builtins[] = {
        {"System/HeapSize/Product.Nin_NX_NVN.HeapDef.byml.zs","native output/scene HeapDef","Output resolution (TOTK_OUTPUT_RES), render resolution (TOTK_RENDER_RES), or TOTK_ROMFS_PATCHES",MOD_ROMFS_HEAP},
        {"Pack/Bootup.Nin_NX_NVN.pack.zs","native DRS Bootup","Dynamic resolution (TOTK_DRS_MIN), or TOTK_ROMFS_PATCHES",MOD_ROMFS_DRS},
        {"UI/LayoutArchive/Common.Product.140.Nin_NX_NVN.blarc.zs","native UI layout","Built-in UI overlay (TOTK_ROMFS_PATCHES; ultrawide TOTK_ASPECT / TOTK_OUTPUT_RES)",MOD_ROMFS_UI},
        {"Event/EventFlow/DmF_SY_GameOver.bfevfl.zs","native game-over flow","Built-in game-over overlay (TOTK_ROMFS_PATCHES)",MOD_ROMFS_GAMEOVER}
    };
    for(size_t i=0;i<sizeof builtins/sizeof *builtins;i++)if(!strcmp(path,builtins[i].path))return &builtins[i];
    return NULL;
}
static inline int mods_romfs_conflict(const char *path,unsigned active,const char *mod,ModError *e) {
    const ModRomfsBuiltin *b=mods_romfs_builtin(path);
    if(!b||!(b->flag&active))return 0;
    *e=(ModError){.code="romfs_builtin",.mod_id=mod,.file=path,.owner=b->owner,.message=b->setting};
    return 1;
}
static inline const char *mods_romfs_row(char *line,ModRomfsRow *row) {
    size_t len=strlen(line);if(!len||line[len-1]!='\n')return "manifest line is truncated or too long";
    line[--len]=0;if(len&&line[len-1]=='\r')return "manifest must use LF";
    char *f[5];if(mods_fields(line,f,5)!=4||!mods_path_ok(f[0]))return "malformed manifest path/fields";
    if(!*f[1]||strspn(f[1],"0123456789")!=strlen(f[1]))return "invalid manifest size";
    errno=0;char *end;unsigned long long size=strtoull(f[1],&end,10);
    if(errno||*end||size>(64ull<<30))return "manifest size out of bounds";
    uint8_t hash[32];if(strlen(f[2])!=64||!mods_unhex(f[2],64,hash,32)||
       (strcmp(f[3],"-")&&(strlen(f[3])!=64||!mods_unhex(f[3],64,hash,32))))return "invalid manifest digest";
    *row=(ModRomfsRow){f[0],f[2],f[3],size};return NULL;
}
typedef struct {const char *path,*owner;size_t root,slot;} ModFileChoice;
static inline int mods_choice_order(const void *a,const void *b) {
    const ModFileChoice *x=a,*y=b;int c=strcmp(x->path,y->path);return c?c:x->root<y->root?-1:x->root>y->root;
}
static inline size_t mods_choice_lower(const ModFileChoice *v,size_t n,const char *s) {
    size_t lo=0,hi=n;while(lo<hi){size_t m=lo+(hi-lo)/2;if(strcmp(v[m].path,s)<0)lo=m+1;else hi=m;}return lo;
}
/* Sorted path runs choose a stable first root. A file at any parent component is
 * a blocking layout conflict, including when another name sorts between them. */
static inline const char *mods_choices_sort(ModFileChoice *v,size_t n,const ModPlan *plan,ModError *e) {
    qsort(v,n,sizeof *v,mods_choice_order);
    for(size_t i=0;i<n;i++) {
        if(i&&!strcmp(v[i].path,v[i-1].path)&&v[i].root==v[i-1].root){*e=(ModError){.code="romfs_duplicate",.mod_id=v[i].owner,.file=v[i].path,.source=plan->items[v[i].root].path,.owner=plan->items[v[i-1].root].path,.message="duplicate path in one root"};return e->message;}
        char parent[4096];strcpy(parent,v[i].path);
        for(char *p=parent;(p=strchr(p,'/'))!=NULL;p++) {
            *p=0;size_t k=mods_choice_lower(v,n,parent);int found=k<n&&!strcmp(v[k].path,parent);*p='/';
            if(found){*e=(ModError){.code="romfs_prefix",.mod_id=v[i].owner,.file=v[i].path,.source=plan->items[v[i].root].path,.owner=plan->items[v[k].root].path,.message="a selected file is also a parent directory"};return e->message;}
        }
    }
    return NULL;
}
