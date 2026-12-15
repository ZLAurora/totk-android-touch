#pragma once
#include "runtime.h"
#include "mod_plan.h"
/* Startup only, first call after frontend config is live; never an ELF constructor. */
ModPlan *runtime_mods_plan(void);
int runtime_mods_user_active(void);
void runtime_mods_apply(Module *main,const char *rewritten_dir);
static inline void mods_log_string(const char *s) {
    fputc('"',stderr);for(const unsigned char *p=(const unsigned char *)(s?s:"");*p;p++){
        if(*p=='"'||*p=='\\')fputc('\\',stderr);
        if(*p<32)fprintf(stderr,"\\u%04x",*p);else fputc(*p,stderr);
    }fputc('"',stderr);
}
static inline _Noreturn void runtime_mods_fail(const ModError *e) {
    fputs("[mods] {\"ok\":false,\"code\":",stderr);mods_log_string(e->code);
    fputs(",\"modId\":",stderr);mods_log_string(e->mod_id);fputs(",\"file\":",stderr);mods_log_string(e->file);
    fputs(",\"source\":",stderr);mods_log_string(e->source);
    fprintf(stderr,",\"offset\":%llu,\"length\":%llu,\"owner\":",(unsigned long long)e->offset,(unsigned long long)e->length);mods_log_string(e->owner);
    fputs(",\"message\":",stderr);mods_log_string(e->message);fputs("}\n",stderr);
    runtime_fail("[mods] launch refused; open Mods for diagnostics or start without mods once");
}
