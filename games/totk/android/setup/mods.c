/* Mod manager's non-mutating preflight and main-only metadata preparation.
 * The format/range/priority validators are the same headers runtime startup uses. */
#include "setup_internal.h"
#include "rewrite/rewrite.h"
#include "totk_pins.h"
#include "../../runtime/mod_romfs.h"
#include "../../runtime/mod_builtin.h"
#include "../../runtime/romfs_proof.h"
#include "../../runtime/mod_romfs_settings.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>

static void error_json(Buf *b,const ModError *e) {
    buf_puts(b,"{\"code\":");buf_jstr(b,e->code?e->code:"mods");
    buf_puts(b,",\"modId\":");buf_jstr(b,e->mod_id?e->mod_id:"");
    buf_puts(b,",\"file\":");buf_jstr(b,e->file?e->file:"");
    buf_puts(b,",\"source\":");buf_jstr(b,e->source?e->source:"");
    buf_printf(b,",\"offset\":%llu,\"length\":%llu,\"owner\":",(unsigned long long)e->offset,(unsigned long long)e->length);buf_jstr(b,e->owner?e->owner:"");
    buf_puts(b,",\"message\":");buf_jstr(b,e->message?e->message:"");buf_puts(b,"}");
}
static Json *request_json(const char *text,size_t len,ModError *e,const char **game) {
    char why[256]="";Json *j=len<=(1u<<20)?json_parse(text,len,why,sizeof why):NULL;
    const char *g=j?json_str(j,"gameDir"):NULL;
    if(!g||g[0]!='/'||strlen(g)>=SETUP_PATH-128){mods_error(e,"request",NULL,"request needs an absolute gameDir");if(j){json_free(j);free(j);}return NULL;}
    *game=g;return j;
}
typedef struct { const char *key; char *value; } LaunchValue;
typedef struct { LaunchValue values[9]; } LaunchEnv;
static const char *launch_get(void *ctx,const char *key) {
    LaunchEnv *env=ctx;
    for(size_t i=0;i<9;i++)if(!strcmp(env->values[i].key,key))return env->values[i].value;
    return NULL;
}
static int launch_file(LaunchEnv *env,const char *path,int menu) {
    FILE *f=fopen(path,"r");if(!f)return errno==ENOENT?0:-1;
    char line[2048],*key,*value;int rc=0;
    while(!rc&&fgets(line,sizeof line,f))if(env_line(line,&key,&value)==1&&(!menu||settings_key(key))){
        for(size_t i=0;i<9;i++)if(!strcmp(env->values[i].key,key)){
            char *copy=strdup(value);if(!copy){rc=-1;break;}free(env->values[i].value);env->values[i].value=copy;break;
        }
    }
    if(ferror(f))rc=-1;
    fclose(f);return rc;
}
static int launch_builtins(const char *game,const char *priv,unsigned *active) {
    LaunchEnv env={.values={{"TOTK_ROMFS_PATCHES",NULL},{"TOTK_ROMFS_PATCHES_OUT",NULL},{"TOTK_OUTPUT_RES",NULL},
        {"TOTK_RENDER_RES",NULL},{"TOTK_NATIVE_UI",NULL},{"TOTK_OPERATION_MODE",NULL},{"TOTK_SCENE_SCALE",NULL},
        {"TOTK_SCENE_AA",NULL},{"TOTK_DRS_MIN",NULL}}};
    int rc=0;char path[8192];
    for(size_t i=0;i<9;i++){const char *value=getenv(env.values[i].key);if(value&&!(env.values[i].value=strdup(value)))rc=-1;}
    if(!rc&&priv&&mods_launch_path(path,sizeof path,priv,".","settings.env"))rc=launch_file(&env,path,1);
    if(!rc&&mods_launch_path(path,sizeof path,game,".","totk.env"))rc=launch_file(&env,path,0);
    if(!rc)*active=mods_romfs_active(game,launch_get,&env);
    for(size_t i=0;i<9;i++)free(env.values[i].value);
    return rc;
}
static char *finish(Buf *b) {if(b->oom){buf_free(b);return NULL;}return b->p;}
static int range_hash(SetupCtx *c,const RomfsImage *img,uint64_t off,uint64_t n,const char *want) {
    uint8_t block[65536],digest[32];Sha256 sha;sha256_init(&sha);
    for(uint64_t done=0;done<n;) {
        size_t z=n-done>sizeof block?sizeof block:(size_t)(n-done);
        if(setup_cancelled(c)||romfs_image_pread(img,block,z,off+done))return -1;
        sha256_update(&sha,block,z);done+=z;
    }
    char hex[65];sha256_final(&sha,digest);sha256_hex(digest,hex);return strcmp(hex,want)?-1:0;
}
typedef struct {uint64_t offset,size;uint32_t name,len;} BaseEntry;
typedef struct {uint8_t *bytes;size_t size;uint64_t count,strings;RomfsImage image;int opened;} ModBase;
static BaseEntry base_entry(const ModBase *base,size_t i){BaseEntry e;memcpy(&e,base->bytes+24+24*i,24);return e;}
static const char *base_name(const ModBase *b,size_t i){return (char *)b->bytes+b->strings+base_entry(b,i).name;}
static size_t base_lower(const ModBase *b,const char *s){size_t lo=0,hi=(size_t)b->count;while(lo<hi){size_t m=lo+(hi-lo)/2;if(strcmp(base_name(b,m),s)<0)lo=m+1;else hi=m;}return lo;}
static int base_open(SetupCtx *c,const char *game,ModBase *base) {
    char path[SETUP_PATH],dir[SETUP_PATH];if(st_path(dir,sizeof dir,"%s/" SETUP_ROMFS_DIR,game)||st_path(path,sizeof path,"%s/runtime-index.bin",dir))return -1;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);if(fd<0)return -1;
    int rc=mods_read_fd(fd,128u<<20,&base->bytes,&base->size);close(fd);if(rc)return -1;
    char hex[65];sha256_buf_hex(base->bytes,base->size,hex);
    if(strcmp(hex,c->pins.index_sha256)||base->size<24||memcmp(base->bytes,"TOTKRFS1",8))return -1;
    base->count=mods_le(base->bytes+8,8);base->strings=mods_le(base->bytes+16,8);
    if(base->count>=1000000||base->strings!=24+24*base->count||base->strings>=base->size)return -1;
    const char *prev=NULL;
    for(size_t i=0;i<base->count;i++){
        BaseEntry e=base_entry(base,i);
        if(e.offset>c->pins.romfs_size||e.size>c->pins.romfs_size-e.offset||e.name>=base->size-base->strings||e.len<2||e.len>base->size-base->strings-e.name)return -1;
        const char *name=base_name(base,i);if(name[e.len-1]||strlen(name)!=e.len-1||!mods_path_ok(name)||(prev&&strcmp(prev,name)>=0))return -1;prev=name;
    }
    if(romfs_image_open(&base->image,dir))return -1;
    base->opened=1;return base->image.size==c->pins.romfs_size?0:-1;
}
static void base_close(ModBase *b){if(b->opened)romfs_image_close(&b->image);free(b->bytes);}
/* Byte-identical to runtime's overlay_identity_begin/overlay_walk identity.
 * These proofs live in private storage. Preflight may READ one, never publish it. */
static int root_identity_begin(SetupCtx *c,const ModBase *base,Sha256 *sha) {
    unsigned parts=(unsigned)base->image.nparts;sha256_init(sha);
    sha256_update(sha,c->pins.index_sha256,65);sha256_update(sha,&parts,sizeof parts);
    for(unsigned i=0;i<(parts?parts:1);i++){
        struct stat st;if(romfs_image_stat(&base->image,(int)i,&st)||!S_ISREG(st.st_mode))return -1;
        RomfsProof proof=romfs_proof_for(&st,c->pins.romfs_sha256);sha256_update(sha,&proof,sizeof proof);
    }
    return 0;
}
static int root_reuse(SetupCtx *c,const ModBase *base,const ModPlanItem *it,const char *root,const char *priv,uint8_t saved[32]) {
    if(!priv||priv[0]!='/'||strlen(priv)>=SETUP_PATH)return 0;
    const char *force=getenv("TOTK_ROMFS_VERIFY");if(force&&!strcmp(force,"full"))return 0;
    char key[65],path[SETUP_PATH+128];sha256_buf_hex(root,strlen(root),key);
    if(st_path(path,sizeof path,"%s/state/.overlay-verified-v1-%s",priv,key))return 0;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);struct stat st;
    int ok=fd>=0&&!fstat(fd,&st)&&S_ISREG(st.st_mode)&&st.st_size==32&&read(fd,saved,32)==32;if(fd>=0)close(fd);if(!ok)return 0;
    fd=mods_openat(it->fd,"manifest.tsv",0);FILE *f=fd<0?NULL:fdopen(fd,"r");if(!f){if(fd>=0)close(fd);return 0;}
    Sha256 identity;if(root_identity_begin(c,base,&identity)){fclose(f);return 0;}
    char line[8192];size_t rows=0;
    while(ok&&fgets(line,sizeof line,f)){
        if(line[0]=='#'||line[0]=='\n')continue;
        sha256_update(&identity,line,strlen(line)+1);
        ModRomfsRow row;if(++rows>MOD_PLAN_FILES||mods_romfs_row(line,&row)){ok=0;break;}
        fd=mods_openat(it->fd,row.path,0);
        if(fd<0||fstat(fd,&st)||!S_ISREG(st.st_mode)||(uint64_t)st.st_size!=row.size)ok=0;
        if(ok){RomfsProof proof=romfs_proof_for(&st,row.sha);sha256_update(&identity,&proof,sizeof proof);}
        if(fd>=0)close(fd);
    }
    if(ferror(f))ok=0;
    fclose(f);
    uint8_t digest[32];sha256_final(&identity,digest);return ok&&!memcmp(saved,digest,32);
}
static const char *roots_check(SetupCtx *c,ModPlan *p,ModBase *base,const char *plan_path,const char *priv,unsigned active,ModFileChoice **choices,size_t *count,size_t *reused,ModError *e) {
    size_t cap=0;*choices=NULL;*count=0;
    for(size_t k=0;k<p->count;k++) {
        ModPlanItem *it=&p->items[k];if(it->patch)continue;
        char root[8200];const char *slash=strrchr(plan_path,'/');
        if(!slash||snprintf(root,sizeof root,"%.*s/%s",(int)(slash-plan_path),plan_path,it->path)>=(int)sizeof root)return mods_error(e,"plan_path",it,"root path too long");
        uint8_t saved[32];int reuse=root_reuse(c,base,it,root,priv,saved);if(reuse)(*reused)++;
        Sha256 base_identity;if(root_identity_begin(c,base,&base_identity))return mods_error(e,"base_integrity",it,"base image changed during preflight");
        Sha256 identity=base_identity;
        int fd=mods_openat(it->fd,"manifest.tsv",0);FILE *f=fd<0?NULL:fdopen(fd,"r");if(!f){if(fd>=0)close(fd);return mods_error(e,"manifest_io",it,"cannot open selected manifest");}
        struct stat manifest_before;
        if(!mods_hash_fd(fileno(f),it->digest,1u<<30,sha256_fd_hex)||fstat(fileno(f),&manifest_before)){fclose(f);return mods_error(e,"manifest_digest",it,"selected manifest changed before verification");}
        char line[8192];const char *why=NULL,*current=NULL;
        while(fgets(line,sizeof line,f)) {
            if(line[0]=='#'||line[0]=='\n')continue;
            sha256_update(&identity,line,strlen(line)+1);
            ModRomfsRow row;if((why=mods_romfs_row(line,&row)))break;
            if(*count==MOD_PLAN_FILES){why="aggregate RomFS inventory exceeds 200000 files";break;}
            if(*count==cap){size_t nc=cap?cap*2:256;if(nc>MOD_PLAN_FILES)nc=MOD_PLAN_FILES;void *v=realloc(*choices,nc*sizeof **choices);if(!v){why="out of memory";break;}*choices=v;cap=nc;}
            char *path=strdup(row.path);if(!path){why="out of memory";break;}
            (*choices)[*count]=(ModFileChoice){path,it->id,k,*count};(*count)++;
            current=path;
            if(mods_romfs_conflict(path,active,it->id,e)){e->source=it->path;why=e->message;break;}
            size_t i=base_lower(base,row.path);int known=i<base->count&&!strcmp(base_name(base,i),row.path),add=!strcmp(row.original,"-");
            if(known==add){why=known?"manifest adds an existing original":"manifest replacement has no original";break;}
            char parent[4096];strcpy(parent,row.path);
            for(char *s=parent;(s=strchr(s,'/'))!=NULL;s++){*s=0;size_t j=base_lower(base,parent);int conflict=j<base->count&&!strcmp(base_name(base,j),parent);*s='/';if(conflict){why="RomFS parent is an original file";break;}}
            if(why)break;
            size_t nn=strlen(row.path);if(nn+1<sizeof parent){memcpy(parent,row.path,nn);strcpy(parent+nn,"/");size_t j=base_lower(base,parent);if(j<base->count&&!strncmp(base_name(base,j),parent,nn+1)){why="RomFS file replaces an original directory";break;}}
            int payload=mods_openat(it->fd,row.path,0);struct stat st;
            int valid=payload>=0&&!fstat(payload,&st)&&S_ISREG(st.st_mode)&&(uint64_t)st.st_size==row.size;
            if(valid&&!reuse){uint8_t digest[32];char hex[65];valid=!st_sha256_fd(c,payload,0,row.size,digest,"mods",0,0);if(valid){sha256_hex(digest,hex);valid=!strcmp(hex,row.sha);}}
            if(valid){struct stat after;valid=!fstat(payload,&after)&&mods_stat_equal(&st,&after);}
            if(valid){RomfsProof proof=romfs_proof_for(&st,row.sha);sha256_update(&identity,&proof,sizeof proof);}
            if(payload>=0)close(payload);
            if(!valid){why="selected RomFS payload missing, unsafe, changed or digest mismatch";break;}
            if(known&&!reuse){BaseEntry original=base_entry(base,i);if(range_hash(c,&base->image,original.offset,original.size,row.original)){why="original RomFS bytes do not match manifest";break;}}
        }
        if(ferror(f)&&!why)why="cannot read complete manifest";
        if(!why){struct stat after;if(fstat(fileno(f),&after)||!mods_stat_equal(&manifest_before,&after)||!mods_hash_fd(fileno(f),it->digest,1u<<30,sha256_fd_hex))why="selected manifest changed during verification";}
        if(!why){
            uint8_t digest[32],before[32],after[32];sha256_final(&identity,digest);sha256_final(&base_identity,before);
            Sha256 fresh;if(root_identity_begin(c,base,&fresh))why="base image changed during preflight";
            else {
                sha256_final(&fresh,after);
                if(memcmp(before,after,32)||(reuse&&memcmp(saved,digest,32)))why="RomFS content changed during preflight";
            }
        }
        fclose(f);
        if(why){if(!e->code){mods_error(e,"romfs_integrity",it,why);if(current)e->file=current;}return why;}
    }
    return mods_choices_sort(*choices,*count,p,e);
}
char *setup_mods_preflight_json(const char *text,size_t len,const SetupPins *pins) {
    ModError e={0};const char *game=NULL;Json *j=request_json(text,len,&e,&game);ModPlan plan={.rootfd=-1};ModSafety safety={0};ModBase base={0};
    SetupCtx c;setup_ctx_init(&c,game?game:"",NULL,NULL,NULL);if(pins)c.pins=*pins;
    ModFileChoice *choices=NULL;size_t nchoices=0,reused=0;ModIpsRecord *records=NULL;unsigned nrecords=0;const char *state="missing";
    unsigned active=0;
    if(j){
        const char *path=json_str(j,"plan");
        if(!path||path[0]!='/')mods_error(&e,"request",NULL,"request needs an absolute candidate plan");
        else if(!mods_plan_read(path,0,sha256_fd_hex,&plan,&e)){
            char sp[SETUP_PATH];st_path(sp,sizeof sp,"%s/rewritten/v143/" MOD_SAFETY_NAME,game);
            const char *why=mods_load_safety(sp,TOTK_PIN_ANDROID_MOD_SAFETY_SHA256,c.pins.rewritten[0],sha256_buf_hex,&safety);state=why?why:"ok";
            if(plan.npatch&&why)mods_error(&e,!strcmp(why,"missing")?"safety_missing":"safety_stale",NULL,"prepare exact main safety metadata before enabling code patches");
            else if(plan.npatch)mods_patch_set(&plan,sha256_buf_hex,&safety,mods_builtin_owner,UINT64_MAX,&records,&nrecords,&e);
            if(!e.code&&plan.nroot){
                if(launch_builtins(game,json_str(j,"privateDir"),&active))mods_error(&e,"launch_settings",NULL,"cannot read the effective launch settings");
                else if(base_open(&c,game,&base))mods_error(&e,"base_integrity",NULL,"verified base RomFS index/image is missing or differs from the game pin");
                else roots_check(&c,&plan,&base,path,json_str(j,"privateDir"),active,&choices,&nchoices,&reused,&e);
            }
        }
    }
    Buf out={0};buf_printf(&out,"{\"ok\":%s,\"errors\":[",e.code?"false":"true");if(e.code)error_json(&out,&e);buf_puts(&out,"],\"warnings\":[");
    /* Cap serialized diagnostics, not validation. Escaped paths and overlapping roots can make
     * even 500 rows much larger than installed metadata. Leave space for the complete counts. */
    const size_t response_limit=2u<<20;
    size_t winner_count=0,shown=0,warnings=0,shown_warnings=0;int warnings_full=0,winners_full=0;Buf row={0};
    if(!e.code)for(size_t i=0;i<nchoices;i++){
        const ModRomfsBuiltin *b=mods_romfs_builtin(choices[i].path);
        if(!b||(b->flag&active))continue;
        warnings++;
        if(shown_warnings<500&&!warnings_full){
            char message[512];snprintf(message,sizeof message,"Allowed: built-in inactive for this launch. Enabling %s will conflict.",b->setting);
            row.n=0;ModError note={.code="romfs_builtin_inactive",.mod_id=choices[i].owner,.file=choices[i].path,.source=plan.items[choices[i].root].path,.owner=b->owner,.message=message};error_json(&row,&note);
            if(out.n+row.n+256<=response_limit/4){if(shown_warnings++)buf_puts(&out,",");buf_add(&out,row.p,row.n);}else warnings_full=1;
        }
    }
    if(!e.code)for(size_t i=0;i<nchoices;){
        size_t end=i+1;while(end<nchoices&&!strcmp(choices[i].path,choices[end].path))end++;
        if(end>i+1){
            warnings++;
            if(shown_warnings<500&&!warnings_full){
                row.n=0;ModError w={.code="romfs_shadowed",.mod_id=choices[i].owner,.file=choices[i].path,.source=plan.items[choices[i].root].path,.owner=plan.items[choices[i].root].path,.message="first selected root wins this whole-file replacement"};error_json(&row,&w);
                if(out.n+row.n+256<=response_limit/4){if(shown_warnings++)buf_puts(&out,",");buf_add(&out,row.p,row.n);}
                else warnings_full=1;
            }
        }
        i=end;
    }
    buf_puts(&out,"],\"romfsWinners\":[");
    if(!e.code)for(size_t i=0;i<nchoices;){
        size_t end=i+1;while(end<nchoices&&!strcmp(choices[i].path,choices[end].path))end++;winner_count++;
        if(shown<500&&!winners_full){
            row.n=0;buf_puts(&row,"{\"path\":");buf_jstr(&row,choices[i].path);buf_puts(&row,",\"winner\":");buf_jstr(&row,plan.items[choices[i].root].path);buf_puts(&row,",\"shadowed\":[");
            for(size_t k=i+1;k<end;k++){if(k>i+1)buf_puts(&row,",");buf_jstr(&row,plan.items[choices[k].root].path);}buf_puts(&row,"]}");
            if(out.n+row.n+256<=response_limit){if(shown++)buf_puts(&out,",");buf_add(&out,row.p,row.n);}
            else winners_full=1;
        }
        i=end;
    }
    if(row.oom)out.oom=1;
    buf_free(&row);
    buf_printf(&out,"],\"romfsWinnerCount\":%zu,\"romfsWarningCount\":%zu,\"romfsReusedRoots\":%zu,\"safety\":",winner_count,warnings,reused);buf_jstr(&out,state);buf_puts(&out,"}");
    for(size_t i=0;i<nchoices;i++)free((char *)choices[i].path);
    free(choices);free(records);mods_safety_free(&safety);mods_plan_free(&plan);base_close(&base);if(j){json_free(j);free(j);}return finish(&out);
}
static int preparation_poll(void *ud,uint64_t done,uint64_t total) {SetupCtx *c=ud;setup_progress(c,"mods",done,total,"preparing exact main safety metadata");return setup_cancelled(c);}
static int cleanup_preparations(const char *parent,const char *prefix) {
    DIR *d=opendir(parent);if(!d)return errno==ENOENT?0:-1;
    struct dirent *entry;int rc=0;size_t n=strlen(prefix);
    for(;;){
        errno=0;entry=readdir(d);if(!entry){if(errno)rc=-1;break;}
        if(strncmp(entry->d_name,prefix,n)||strlen(entry->d_name+n)!=6)continue;
        char path[SETUP_PATH];if(st_path(path,sizeof path,"%s/%s",parent,entry->d_name)||st_rmtree(path)){rc=-1;break;}
    }
    closedir(d);return rc;
}
char *setup_mods_prepare_json(const char *text,size_t len,SetupProgressFn progress,void *user,atomic_int *cancel) {
    ModError e={0};SetupRequest request={0};SetupCtx c;SetupContainers containers={0};
    char err[512]="",parent[SETUP_PATH]="",exefs[SETUP_PATH],source[SETUP_PATH],target[SETUP_PATH]="",hex[65];
    int stage_made=0,keys_made=0,rc=-1;
    int parsed=len<=(1u<<20)&&!setup_request_parse(&request,text,len,err,sizeof err);
    setup_ctx_init(&c,request.game,request.lib,request.nobackup,cancel);c.progress=progress;c.progress_user=user;c.req=&request;
    if(!parsed){mods_error(&e,"missing_input",NULL,*err?err:"Select the setup game files again to prepare code patches");goto done;}
    st_path(target,sizeof target,"%s/rewritten/v143/" MOD_SAFETY_NAME,request.game);
    if(!request.nexefs&&(!request.update.present||!request.keys.present)){
        mods_error(&e,"missing_input",NULL,"Select the same game/update/key inputs used by setup; no game files will be replaced");goto done;
    }
    st_path(parent,sizeof parent,"%s/mods",request.game);
    if(st_mkdirs(parent)||st_mkdirs(request.nobackup)||
       cleanup_preparations(parent,".safety-prep-")||cleanup_preparations(request.nobackup,".mod-safety-keys-")){
        mods_error(&e,"safety_io",NULL,"cannot recover main safety preparation staging");goto done;
    }
    st_path(c.staging,sizeof c.staging,"%s/.safety-prep-XXXXXX",parent);
    if(!mkdtemp(c.staging)){mods_error(&e,"safety_io",NULL,"cannot create main safety preparation staging");goto done;}stage_made=1;
    st_path(c.keydir,sizeof c.keydir,"%s/.mod-safety-keys-XXXXXX",request.nobackup);
    if(!mkdtemp(c.keydir)){mods_error(&e,"safety_io",NULL,"cannot create private temporary key directory");goto done;}keys_made=1;
    st_path(exefs,sizeof exefs,"%s/exefs",c.staging);
    if(request.nexefs)rc=setup_exefs_from_files(&c,&request,exefs);
    else {rc=containers_prepare(&c,&request,&containers,0);if(!rc)rc=containers_exefs(&c,&containers,exefs);}
    if(rc){mods_error(&e,setup_cancelled(&c)?"cancelled":c.failed?c.fail_code:"safety_extract",NULL,c.failed?c.fail_msg:"main safety extraction failed");goto done;}
    st_path(source,sizeof source,"%s/main",exefs);
    if(st_sha256_file(&c,source,hex,NULL)||strcmp(hex,TOTK_PIN_EXEFS_SHA256_MAIN)){
        mods_error(&e,setup_cancelled(&c)?"cancelled":"source_identity",NULL,"the extracted main is not the pinned v143 source");goto done;
    }
    rc=rw_prepare_main_safety(source,c.staging,TOTK_PIN_ANDROID_REWRITTEN_SHA256_MAIN,preparation_poll,&c,err,sizeof err);
    if(rc){mods_error(&e,rc==RW_CANCELLED?"cancelled":"safety_prepare",NULL,err);goto done;}
    st_path(source,sizeof source,"%s/" MOD_SAFETY_NAME,c.staging);
    if(st_sha256_file(&c,source,hex,NULL)||strcmp(hex,TOTK_PIN_ANDROID_MOD_SAFETY_SHA256)){
        mods_error(&e,setup_cancelled(&c)?"cancelled":"safety_identity",NULL,"generated safety metadata does not match its pin");goto done;
    }
    char rewritten[SETUP_PATH];st_path(rewritten,sizeof rewritten,"%s/rewritten/v143",request.game);
    if(rename(source,target)||st_fsync_dir(rewritten))mods_error(&e,"safety_io",NULL,"cannot durably publish main safety metadata");
done:
    containers_free(&containers);setup_request_close(&request);
    if(keys_made&&st_rmtree(c.keydir)&&!e.code)mods_error(&e,"cleanup_io",NULL,"cannot remove private temporary preparation keys");
    if(stage_made&&st_rmtree(c.staging)&&!e.code)mods_error(&e,"cleanup_io",NULL,"cannot remove temporary main preparation files");
    Buf out={0};buf_printf(&out,"{\"ok\":%s,\"errors\":[",e.code?"false":"true");if(e.code)error_json(&out,&e);
    buf_puts(&out,"],\"safety\":");buf_jstr(&out,e.code?"missing":"ok");buf_puts(&out,",\"path\":");buf_jstr(&out,target);buf_puts(&out,"}");return finish(&out);
}
char *setup_mods_inspect_json(const char *text,size_t len) {
    ModError e={0};const char *game=NULL;Json *j=request_json(text,len,&e,&game);(void)game;
    uint8_t *bytes=NULL,id[32]={0},expected[32];size_t size=0;unsigned n=0;ModIpsRecord *r=NULL;const char *format="unknown";int matches=0;
    if(j){const char *file=json_str(j,"file");int fd=file&&file[0]=='/'?open(file,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK):-1;
        if(fd<0||mods_read_fd(fd,MOD_IPS_FILE_MAX,&bytes,&size))mods_error(&e,"patch_io",NULL,"patch is missing, unsafe or exceeds 1 MiB");
        if(fd>=0)close(fd);
        if(!e.code){r=calloc(MOD_IPS_RECORDS,sizeof *r);if(!r)mods_error(&e,"memory",NULL,"out of memory");else {
            const char *why=NULL;
            if(size>=5&&(!memcmp(bytes,"PATCH",5)||!memcmp(bytes,"IPS32",5))){format=!memcmp(bytes,"IPS32",5)?"ips32":"ips";const char *name=strrchr(file,'/');name=name?name+1:file;const char *dot=strrchr(name,'.');if(!dot||dot-name<40||!mods_unhex(name,(size_t)(dot-name),id,32))why="IPS filename must provide the complete build ID";if(!why)why=mod_ips_parse(bytes,size,r,MOD_IPS_RECORDS,&n);}
            else {format="pchtxt";why=mod_pchtxt_parse(bytes,size,r,MOD_IPS_RECORDS,&n,id);}
            if(why)mods_error(&e,"patch_syntax",NULL,why);
            mods_unhex(MOD_MAIN_BUILD_ID,64,expected,32);matches=!e.code&&!memcmp(id,expected,32);
        }}
    }
    Buf out={0};buf_puts(&out,"{\"format\":");buf_jstr(&out,format);char build[65];sha256_hex(id,build);buf_puts(&out,",\"buildId\":");buf_jstr(&out,build);buf_printf(&out,",\"matchesGame\":%s,\"records\":%u,\"intervals\":[",matches?"true":"false",n);
    for(unsigned i=0;i<n&&i<500;i++)buf_printf(&out,"%s[%llu,%u]",i?",":"",(unsigned long long)r[i].addr,r[i].len);
    buf_puts(&out,"],\"errors\":[");if(e.code)error_json(&out,&e);buf_puts(&out,"]}");free(bytes);free(r);if(j){json_free(j);free(j);}return finish(&out);
}
