/* Included by loader.c after source image authentication and relocation support. */
#include "mod_runtime.h"
#include "mod_builtin.h"
void runtime_mods_apply(Module *m,const char *rewritten_dir) {
    ModPlan *plan=runtime_mods_plan();if(plan->vanilla)return;
    const char *developer=plan->managed?NULL:getenv("TOTK_PCHTXT");
    if(!plan->npatch&&(!developer||!*developer||!strcmp(developer,"0")))return;
    ModError error={0};ModSafety safety={0};char path[4096];
    if(strcmp(m->name,"main"))return;
#if defined(TOTK_PIN_ANDROID_MOD_SAFETY_SHA256)
    if(snprintf(path,sizeof path,"%s/" MOD_SAFETY_NAME,rewritten_dir)>=(int)sizeof path)mods_error(&error,"safety_path",NULL,"safety path is too long");
    else {
        const char *why=mods_load_safety(path,TOTK_PIN_ANDROID_MOD_SAFETY_SHA256,m->digest,host_sha256_hex,&safety);
        if(why)mods_error(&error,!strcmp(why,"missing")?"safety_missing":"safety_stale",NULL,"prepare exact main safety metadata before enabling code patches");
    }
#else
    (void)rewritten_dir;(void)path;
    mods_error(&error,"safety_unavailable",NULL,"this build has no authenticated main safety metadata pin");
#endif
    if(error.code)runtime_mods_fail(&error);
    ModIpsRecord *records=NULL;unsigned count=0;
    if(plan->npatch) {
        if(mods_patch_set(plan,host_sha256_hex,&safety,mods_builtin_owner,m->file_size,&records,&count,&error))runtime_mods_fail(&error);
    } else {
        int fd=open(developer,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);uint8_t *bytes=NULL;size_t n=0;
        if(fd<0||mods_read_fd(fd,MOD_IPS_FILE_MAX,&bytes,&n)){if(fd>=0)close(fd);mods_error(&error,"patch_io",NULL,"developer pchtxt is missing, unsafe or oversized");error.file=developer;runtime_mods_fail(&error);}close(fd);
        records=calloc(MOD_IPS_RECORDS,sizeof *records);if(!records)runtime_fail("[mods] patch memory");uint8_t id[32];
        const char *why=mod_pchtxt_parse(bytes,n,records,MOD_IPS_RECORDS,&count,id);
        if(!why&&memcmp(id,safety.build_id,32))why="developer patch targets another build";
        unsigned bad=0,other=0;if(!why)why=mod_patch_check(&safety,records,count,mods_builtin_owner,m->file_size,&bad,&other);
        if(why){mods_error(&error,"patch_safety",NULL,why);error.file=developer;if(count){error.offset=records[bad].addr;error.length=records[bad].len;}runtime_mods_fail(&error);}
        mod_patch_apply(m->base,records,count);free(bytes);free(records);mods_safety_free(&safety);
        fprintf(stderr,"[mods] code=patches_applied source=developer records=%u\n",count);return;
    }
    /* Entire selected set has validated against pristine, authenticated metadata. */
    mod_patch_apply(m->base,records,count);
    fprintf(stderr,"[mods] code=patches_applied revision=%s files=%zu records=%u\n",plan->revision,plan->npatch,count);
    free(records);mods_safety_free(&safety);
    for(size_t i=0;i<plan->count;i++)if(plan->items[i].patch){free(plan->items[i].bytes);plan->items[i].bytes=NULL;close(plan->items[i].fd);plan->items[i].fd=-1;}
}
