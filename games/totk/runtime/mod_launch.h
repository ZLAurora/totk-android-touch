/* Android first-live-config policy; Java supplies and consumes the one-shot bit. */
#pragma once
#include <stdio.h>
#include <stdlib.h>
static inline int mods_launch_env(const char *game,const char *version,int vanilla) {
    char plan[4096];int n=snprintf(plan,sizeof plan,"%s/mods/%s/active.txt",game,version);
    if(n<0||(size_t)n>=sizeof plan)return 0;
    if(setenv("TOTK_MODS_PLAN",plan,1))return 0;
    if(vanilla)return setenv("TOTK_MODS_VANILLA_ONCE","1",1)==0;
    return unsetenv("TOTK_MODS_VANILLA_ONCE")==0;
}
