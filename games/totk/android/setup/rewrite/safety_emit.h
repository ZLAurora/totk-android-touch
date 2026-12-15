/* Included after TabModule's definition: no second runtime-table serialization. */
static int safety_add(ModSafetyRange **v,size_t *n,size_t *cap,uint64_t a,uint64_t len,uint64_t head,uint64_t limit) {
    if(!len)return 0;
    if(a>limit||len>limit-a)return -1;
    if(*n==*cap){size_t c=*cap?*cap*2:256;void *p=realloc(*v,c*sizeof **v);if(!p)return -1;*v=p;*cap=c;}
    (*v)[(*n)++]=(ModSafetyRange){a,a+len,head};return 0;
}
int rw_write_safety(const RwModule *m,const uint8_t hdr[0x100],const TabModule *t,const char *dir,char *err,size_t errlen) {
    ModSafetyRange *v=NULL;size_t n=0,cap=0;uint8_t *b=NULL;int rc=RW_FAIL;char path[4096],tmp[4120];
    uint64_t end=(uint64_t)rd32(hdr+0x34)+rd32(hdr+0x38),roend=(uint64_t)rd32(hdr+0x24)+rd32(hdr+0x28);
    uint8_t expected[32];mods_unhex(MOD_MAIN_BUILD_ID,64,expected,32);
    if(strcmp(m->l.name,"main")||memcmp(expected,hdr+0x40,32)||end>m->image_size||roend>m->l.data_off)E("main safety source identity/layout");
#define ADD(a,len,head) do{if(safety_add(&v,&n,&cap,(a),(len),(head),end))E("invalid safety range/out of memory");}while(0)
    for(size_t i=0;i<m->nsafety;i++)ADD(m->safety[i].start,m->safety[i].end-m->safety[i].start,m->safety[i].head);
    for(size_t i=0;i<t->nrel;i++)ADD(t->rel[i].where,8,UINT64_MAX);
    const uint8_t *img=m->image;uint64_t mod0=rd32(img+4);
    if(mod0>m->image_size-28)E("main safety MOD0 bounds");
    ADD(0,8,UINT64_MAX);ADD(mod0,28,UINT64_MAX);
    uint64_t dyn=mod0+(uint64_t)(int64_t)(int32_t)rd32(img+mod0+4),dtend=dyn;RwTags tags={0};
    RwTag tagbuf[4096];tags.v=tagbuf;
    for(unsigned i=0;i<4096;i++) {
        if(dtend>m->image_size||16>m->image_size-dtend)E("main safety dynamic bounds");
        int64_t tag=(int64_t)rd64(img+dtend);uint64_t val=rd64(img+dtend+8);dtend+=16;
        if(!tag)break;
        tags.v[tags.n++]=(RwTag){tag,val};if(i==4095)E("main safety unterminated dynamic table");
    }
    ADD(dyn,dtend-dyn,UINT64_MAX);
    /* Exact tables consumed by the loader/table builder and its constructor state. */
    static const int pairs[][2]={{5,10},{7,8},{23,2},{36,35},{25,27},{26,28},{32,33}};
    for(size_t i=0;i<sizeof pairs/sizeof *pairs;i++){uint64_t a,z;if(rw_tag(&tags,pairs[i][0],&a)&&rw_tag(&tags,pairs[i][1],&z))ADD(a,z,UINT64_MAX);}
    uint64_t sym=0,hash=0;rw_tag(&tags,6,&sym);ADD(sym,t->nsym*24,UINT64_MAX);
    if(rw_tag(&tags,4,&hash)){
        if(hash>m->image_size||8>m->image_size-hash)E("main safety hash bounds");
        ADD(hash,8+4*((uint64_t)rd32(img+hash)+rd32(img+hash+4)),UINT64_MAX);
    }
    /* NSO-provided API-info/dynstr/dynsym extents are original authenticated source metadata. */
    for(unsigned i=0;i<3;i++)ADD(m->l.ro_off+rd32(hdr+0x88+8*i),rd32(hdr+0x8c+8*i),UINT64_MAX);
    ADD(t->init,24,UINT64_MAX);ADD(t->ctor_flag,4,UINT64_MAX);
    unsigned notes=0;
    for(uint64_t a=(m->l.ro_off+3)&~3ULL;a+16<=roend;a+=4) {
        if(rd32(img+a)!=4||rd32(img+a+8)!=3||memcmp(img+a+12,"GNU\0",4))continue;
        uint32_t z=rd32(img+a+4);if(z<20||z>32||z>roend-a-16)continue;
        uint8_t id[32]={0};memcpy(id,img+a+16,z);
        if(memcmp(id,expected,32))E("main safety GNU build identity mismatch");
        ADD(a,16+((z+3)&~3u),UINT64_MAX);notes++;
    }
    if(notes!=1)E("main safety requires exactly one full GNU build ID");
    qsort(v,n,sizeof *v,mods_range_order);
    size_t count=0;
    for(size_t i=0;i<n;i++) {
        if(count&&v[i].start<v[count-1].end) {
            /* Metadata may overlap other metadata, never an executable rewrite head. */
            if(v[i].head!=UINT64_MAX||v[count-1].head!=UINT64_MAX)E("overlapping emitted rewrite spans");
            if(v[i].end>v[count-1].end)v[count-1].end=v[i].end;
        } else v[count++]=v[i];
    }
    if(count>(MOD_SAFETY_MAX-MOD_SAFETY_HEADER-32)/24)E("too many safety ranges");
    size_t size=MOD_SAFETY_HEADER+count*24+32;b=calloc(1,size);if(!b)E("out of memory");
    memcpy(b,"TOTKMSF1",8);mods_putle(b+8,1,4);mods_putle(b+12,count,4);memcpy(b+16,"main",4);memcpy(b+24,"v143",4);
    memcpy(b+32,expected,32);memcpy(b+64,t->sha,64);
    uint64_t layout[]={m->l.text_end,m->l.ro_off,roend,m->l.data_off,end};
    for(unsigned i=0;i<5;i++)mods_putle(b+128+8*i,layout[i],8);
    for(size_t i=0;i<count;i++){uint8_t *p=b+MOD_SAFETY_HEADER+24*i;mods_putle(p,v[i].start,8);mods_putle(p+8,v[i].end,8);mods_putle(p+16,v[i].head,8);}
    RwSha256 sha;char hex[65];rw_sha256_init(&sha);rw_sha256_update(&sha,b,size-32);rw_sha256_hex(&sha,hex);mods_unhex(hex,64,b+size-32,32);
    if(snprintf(path,sizeof path,"%s/" MOD_SAFETY_NAME,dir)>=(int)sizeof path)E("safety output path too long");
    snprintf(tmp,sizeof tmp,"%s.partial",path);
    if(write_file(tmp,b,size,NULL,err,errlen))goto fail;
    if(rename(tmp,path)){unlink(tmp);E("cannot publish safety metadata: %s",strerror(errno));}
    {int fd=open(dir,O_RDONLY|O_DIRECTORY|O_CLOEXEC);if(fd<0)E("cannot open safety directory");int e=fsync(fd);close(fd);if(e)E("cannot sync safety directory");}
    rc=RW_OK;
fail:
    free(v);free(b);return rc;
#undef ADD
}
