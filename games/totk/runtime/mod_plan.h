/* Shared bounded TOTKMODS1 parser and descriptor-relative payload access.
 * Caller supplies SHA-256; neither this parser nor patch preflight touches guest memory. */
#pragma once
#include "mod_patch.h"
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#define MOD_PLAN_MAX (1u<<20)
#define MOD_PLAN_ROOTS 1024u
#define MOD_PLAN_ITEMS 16384u /* the 1 MiB text bound admits fewer valid records */
#define MOD_PLAN_FILES 200000u
typedef void (*ModDigest)(const void *,size_t,char out[65]);
typedef int (*ModFileDigest)(int,size_t,char out[65]);
typedef struct {const char *code,*mod_id,*file,*owner,*message,*source;uint64_t offset,length;} ModError;
typedef struct {
    int patch,fd;char *id,*path,*digest,*format,*build;
    uint8_t *bytes;size_t size;
} ModPlanItem;
typedef struct {char *text;char revision[65];int managed,vanilla,rootfd;ModPlanItem *items;size_t count,npatch,nroot;} ModPlan;
static inline const char *mods_error(ModError *e,const char *code,const ModPlanItem *it,const char *message) {
    *e=(ModError){.code=code,.mod_id=it?it->id:"",.file=it?it->path:"",.owner="",.message=message,.source=it?it->path:""};return message;
}
static inline int mods_path_ok(const char *s) {
    if(!s||!*s||*s=='/'||strlen(s)>4095)return 0;
    const char *start=s;
    for(const unsigned char *p=(const unsigned char *)s;;p++) {
        unsigned c=*p;
        if(!c||c=='/') {
            size_t n=(const char *)p-start;if(!n||(n==1&&*start=='.')||(n==2&&!memcmp(start,"..",2)))return 0;
            if(!c)break;
            start=(const char *)p+1;
        } else if(c<32||c==127||c=='\\'||c==':')return 0;
        else if(c>=128) { /* strict UTF-8, excluding surrogate/overlong encodings */
            unsigned k=c>=0xc2&&c<=0xdf?1:c>=0xe0&&c<=0xef?2:c>=0xf0&&c<=0xf4?3:0;
            if(!k)return 0;
            if((c==0xe0&&p[1]<0xa0)||(c==0xed&&p[1]>=0xa0)||(c==0xf0&&p[1]<0x90)||(c==0xf4&&p[1]>=0x90))return 0;
            for(unsigned j=1;j<=k;j++)if((p[j]&0xc0)!=0x80)return 0;
            p+=k;
        }
    }
    return 1;
}
static inline int mods_id_ok(const char *id) {
    size_t n=strlen(id);return n&&n<=40&&strspn(id,"abcdefghijklmnopqrstuvwxyz0123456789-")==n;
}
static inline int mods_stat_equal(const struct stat *a,const struct stat *b) {
#if defined(__APPLE__)
#define MOD_MTIM st_mtimespec
#define MOD_CTIM st_ctimespec
#else
#define MOD_MTIM st_mtim
#define MOD_CTIM st_ctim
#endif
    return a->st_dev==b->st_dev&&a->st_ino==b->st_ino&&a->st_size==b->st_size&&
        a->MOD_MTIM.tv_sec==b->MOD_MTIM.tv_sec&&a->MOD_MTIM.tv_nsec==b->MOD_MTIM.tv_nsec&&
        a->MOD_CTIM.tv_sec==b->MOD_CTIM.tv_sec&&a->MOD_CTIM.tv_nsec==b->MOD_CTIM.tv_nsec;
}
static inline int mods_openat(int root,const char *relative,int directory) {
    if(!mods_path_ok(relative)){errno=EINVAL;return -1;}
    char path[4096];strcpy(path,relative);int parent=dup(root);if(parent<0)return -1;
    char *p=path;
    for(;;) {
        char *slash=strchr(p,'/');if(slash)*slash=0;
        int fd=openat(parent,p,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK|((slash||directory)?O_DIRECTORY:0));
        int e=errno;close(parent);errno=e;if(fd<0)return -1;
        if(!slash)return fd;
        parent=fd;p=slash+1;
    }
}
static inline int mods_read_fd(int fd,size_t max,uint8_t **bytes,size_t *size) {
    struct stat before,after;if(fstat(fd,&before)||!S_ISREG(before.st_mode)||before.st_size<0||(uint64_t)before.st_size>max)return -1;
    size_t n=(size_t)before.st_size;uint8_t *b=malloc(n+1);if(!b)return -1;
    for(size_t p=0;p<n;) {ssize_t k=pread(fd,b+p,n-p,(off_t)p);if(k<0&&errno==EINTR)continue;if(k<=0){free(b);return -1;}p+=(size_t)k;}
    if(fstat(fd,&after)||!mods_stat_equal(&before,&after)){free(b);return -1;}
    b[n]=0;*bytes=b;*size=n;return 0;
}
static inline int mods_hash_fd(int fd,const char *expected,size_t max,ModFileDigest digest) {
    struct stat st,after;if(fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_size<0||(uint64_t)st.st_size>max)return 0;
    char hex[65];if(digest(fd,(size_t)st.st_size,hex))return 0;
    return !strcmp(hex,expected)&&!fstat(fd,&after)&&mods_stat_equal(&st,&after);
}
static inline void mods_plan_free(ModPlan *p) {
    for(size_t i=0;i<p->count;i++){if(p->items[i].fd>=0)close(p->items[i].fd);free(p->items[i].bytes);}
    free(p->items);free(p->text);if(p->rootfd>=0)close(p->rootfd);memset(p,0,sizeof *p);p->rootfd=-1;
}
static inline unsigned mods_fields(char *s,char **fields,unsigned cap) {
    unsigned n=0;for(;;){if(n==cap)return cap+1;fields[n++]=s;char *p=strchr(s,'\t');if(!p)return n;*p=0;s=p+1;}
}
static inline const char *mods_plan_read(const char *path,int missing_ok,ModFileDigest hash,ModPlan *p,ModError *e) {
    memset(p,0,sizeof *p);p->rootfd=-1;
    if(!path||!*path)return NULL;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) {if(errno==ENOENT&&missing_ok)return NULL;return mods_error(e,"plan_io",NULL,"selected launch plan is missing or unreadable");}
    size_t size=0;uint8_t *text=NULL;int rc=mods_read_fd(fd,MOD_PLAN_MAX,&text,&size);close(fd);
    if(rc||!size||text[size-1]!='\n'||memchr(text,0,size)||memchr(text,'\r',size)){free(text);return mods_error(e,"plan_format",NULL,"invalid launch plan encoding/size/LF");}
    p->text=(char *)text;p->managed=1;
    char parent[4096];if(strlen(path)>=sizeof parent)return mods_error(e,"plan_path",NULL,"launch plan path is too long");
    strcpy(parent,path);char *slash=strrchr(parent,'/');if(slash){if(slash==parent)slash[1]=0;else *slash=0;}else strcpy(parent,".");
    p->rootfd=open(parent,O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);if(p->rootfd<0)return mods_error(e,"plan_io",NULL,"cannot open launch plan directory");
    char *line=p->text,*end=strchr(line,'\n');*end=0;char *f[7];uint8_t dummy[32];
    if(mods_fields(line,f,7)!=4||strcmp(f[0],"TOTKMODS1")||strcmp(f[1],"0100F2C0115B6000")||strcmp(f[2],"1.4.3")||strlen(f[3])!=64||!mods_unhex(f[3],64,dummy,32))return mods_error(e,"plan_header",NULL,"invalid launch plan title/version/revision");
    strcpy(p->revision,f[3]);size_t itemcap=0;for(char *s=end+1;*s;s++)itemcap+=*s=='\n';
    if(itemcap>MOD_PLAN_ITEMS)return mods_error(e,"plan_limit",NULL,"too many launch records");
    if(!itemcap)return NULL;
    p->items=calloc(itemcap,sizeof *p->items);if(!p->items)return mods_error(e,"memory",NULL,"out of memory");
    unsigned mods=0;const char *ids[256];
    for(line=end+1;*line;line=end+1) {
        end=strchr(line,'\n');*end=0;if((size_t)(end-line)>8192||p->count==itemcap)return mods_error(e,"plan_limit",NULL,"too many or oversized launch records");
        unsigned nf=mods_fields(line,f,7);int patch=!strcmp(f[0],"patch");
        if((patch?nf!=6:nf!=4)||(!patch&&strcmp(f[0],"romfs")))return mods_error(e,"plan_record",NULL,"unknown/malformed launch record");
        ModPlanItem *it=&p->items[p->count++];*it=(ModPlanItem){.fd=-1,.patch=patch,.id=f[1],.path=f[2],.digest=f[3],.format=patch?f[4]:NULL,.build=patch?f[5]:NULL};
        if(!mods_id_ok(it->id)||!mods_path_ok(it->path)||strncmp(it->path,it->id,strlen(it->id))||it->path[strlen(it->id)]!='/')return mods_error(e,"plan_path",it,"payload path escapes its mod ID");
        if(strlen(it->digest)!=64||!mods_unhex(it->digest,64,dummy,32))return mods_error(e,"plan_digest",it,"invalid payload digest");
        if(patch&&((strcmp(it->format,"ips")&&strcmp(it->format,"ips32")&&strcmp(it->format,"pchtxt"))||!mods_build_id(it->build,dummy)))return mods_error(e,"patch_identity",it,"unsupported patch format or incomplete build ID");
        unsigned at=0;while(at<mods&&strcmp(ids[at],it->id))at++;
        if(at==mods){if(mods==256)return mods_error(e,"plan_limit",it,"more than 256 mods");ids[mods++]=it->id;}
        it->fd=mods_openat(p->rootfd,it->path,!patch);if(it->fd<0)return mods_error(e,"payload_io",it,"selected payload missing or unsafe symlink/component");
        if(!patch){int mf=mods_openat(it->fd,"manifest.tsv",0);int ok=mf>=0&&mods_hash_fd(mf,it->digest,1u<<30,hash);if(mf>=0)close(mf);if(!ok)return mods_error(e,"manifest_digest",it,"selected manifest missing or changed");if(++p->nroot>MOD_PLAN_ROOTS)return mods_error(e,"plan_limit",it,"more than 1024 content roots");}
        else p->npatch++;
    }
    return NULL;
}
static inline const char *mods_patch_set(ModPlan *p,ModDigest hash,const ModSafety *s,ModReservation reserved,uint64_t file_size,
                                         ModIpsRecord **records,unsigned *count,ModError *e) {
    *records=NULL;*count=0;if(!p->npatch)return NULL;
    ModIpsRecord *r=calloc(MOD_PATCH_RECORDS,sizeof *r);if(!r)return mods_error(e,"memory",NULL,"out of memory");*records=r;
    size_t total=0;
    for(size_t k=0;k<p->count;k++) {
        ModPlanItem *it=&p->items[k];if(!it->patch)continue;
        if(mods_read_fd(it->fd,MOD_IPS_FILE_MAX,&it->bytes,&it->size))return mods_error(e,"patch_io",it,"patch missing/changed or exceeds 1 MiB");
        if(it->size>MOD_PATCH_BYTES-total)return mods_error(e,"patch_limit",it,"patch set exceeds 64 MiB");
        total+=it->size;
        char hex[65];hash(it->bytes,it->size,hex);if(strcmp(hex,it->digest))return mods_error(e,"patch_digest",it,"selected patch changed");
        unsigned n=0,cap=MOD_PATCH_RECORDS-*count;if(cap>MOD_IPS_RECORDS)cap=MOD_IPS_RECORDS;
        uint8_t id[32],declared[32];mods_build_id(it->build,declared);const char *why;
        if(!strcmp(it->format,"pchtxt"))why=mod_pchtxt_parse(it->bytes,it->size,r+*count,cap,&n,id);
        else {
            const char *name=strrchr(it->path,'/');name=name?name+1:it->path;const char *dot=strrchr(name,'.');
            if(!dot||dot-name<40||!mods_unhex(name,(size_t)(dot-name),id,32))return mods_error(e,"patch_identity",it,"IPS filename must give the complete build ID");
            why=mod_ips_parse(it->bytes,it->size,r+*count,cap,&n);
            if(!why&&((!strcmp(it->format,"ips32"))!=(!memcmp(it->bytes,"IPS32",5))))why="patch header does not match declared format";
        }
        if(why)return mods_error(e,"patch_syntax",it,why);
        if(memcmp(id,declared,32)||memcmp(id,s->build_id,32))return mods_error(e,"patch_identity",it,"patch targets another build/module");
        for(unsigned j=0;j<n;j++){r[*count+j].mod_id=it->id;r[*count+j].file=it->path;}*count+=n;
    }
    unsigned bad=0,other=0;const char *why=mod_patch_check(s,r,*count,reserved,file_size,&bad,&other);
    if(why){*e=(ModError){.code=bad!=other?"patch_overlap":"patch_safety",.mod_id=r[bad].mod_id,.file=r[bad].file,.offset=r[bad].addr,.length=r[bad].len,.owner=bad!=other?r[other].file:why,.message=why,.source=r[bad].file};return why;}
    return NULL;
}

static inline const char *mods_load_safety(const char *path,const char *pin,const char *image,ModDigest hash,ModSafety *s) {
    int fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);if(fd<0)return errno==ENOENT?"missing":"stale";
    uint8_t *b=NULL;size_t n=0;int rc=mods_read_fd(fd,MOD_SAFETY_MAX,&b,&n);close(fd);if(rc)return "stale";
    char hex[65];hash(b,n,hex);
    if(strcmp(hex,pin)){free(b);return "stale";}
    if(n<MOD_SAFETY_HEADER+32){free(b);return "stale";}
    uint8_t digest[32];hash(b,n-32,hex);mods_unhex(hex,64,digest,32);
    const char *why=memcmp(digest,b+n-32,32)?"stale":mods_safety_decode(b,n,image,s);
    free(b);return why?"stale":NULL;
}
