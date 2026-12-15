/* Launch-time ownership only. Code-patch reservations remain unconditional. */
#pragma once
#include "mod_romfs.h"
#include "android_launch_env.h"
typedef const char *(*ModEnvGet)(void *, const char *);
static inline const char *mods_process_env(void *unused, const char *key) { (void)unused; return getenv(key); }
static inline int mods_launch_path(char *out, size_t cap, const char *game, const char *dir, const char *suffix) {
    int n = !*dir || dir[0] == '/' ? snprintf(out, cap, "%s/%s", dir, suffix) : snprintf(out, cap, "%s/%s/%s", game, dir, suffix);
    return n >= 0 && (size_t)n < cap;
}
static inline int mods_manifest_exists(const char *path) {
    FILE *f = fopen(path, "r"); if (!f) return 0; fclose(f); return 1;
}
static inline unsigned mods_manifest_builtins(const char *path) {
    FILE *f = fopen(path, "r"); if (!f) return 0;
    char line[8192]; unsigned active = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        char *tab = strchr(line, '\t'); if (!tab) continue; *tab = 0;
        const ModRomfsBuiltin *builtin = mods_romfs_builtin(line); if (builtin) active |= builtin->flag;
    }
    fclose(f); return active;
}
/* Resolve precisely the optional base manifest and required output/scene manifest
 * selected by overlay_init. Android's process-only output policy is idempotent. */
static inline unsigned mods_romfs_active(const char *game, ModEnvGet get, void *ctx) {
    const char *base = get(ctx, "TOTK_ROMFS_PATCHES"), *out = get(ctx, "TOTK_ROMFS_PATCHES_OUT");
    char path[8192]; unsigned active = 0;
    if ((!base || strcmp(base, "0")) && mods_launch_path(path, sizeof path, game, base ? base : "extracted/v143/romfs-patches", "manifest.tsv")) active |= mods_manifest_builtins(path);
    const char *output = get(ctx, "TOTK_OUTPUT_RES"), *ui = get(ctx, "TOTK_NATIVE_UI"), *mode = get(ctx, "TOTK_OPERATION_MODE");
    int native_ui = ui && !strcmp(ui, "1"), handheld = !mode || !strcmp(mode, "handheld");
    int scene_ui = android_scene_composition(get(ctx, "TOTK_SCENE_SCALE"), get(ctx, "TOTK_SCENE_AA"));
    output = android_guest_output(output, native_ui, handheld, scene_ui);
    native_ui = scene_ui || (native_ui && handheld);
    unsigned w = 1920, h = 1080, sw = 0, sh = 0; char tail;
    int output_on = 0;
    if (!native_ui && (!output || !*output || !strcmp(output, "auto"))) {
        if (mods_launch_path(path, sizeof path, game, out ? out : "extracted/v143/romfs-patches-out", "2560x1440/manifest.tsv") && mods_manifest_exists(path)) { w = 2560; h = 1440; output_on = 1; }
    } else if (!native_ui && output && strcmp(output, "0")) output_on = sscanf(output, "%ux%u%c", &w, &h, &tail) == 2 && w >= 640 && h >= 360 && w <= 7680 && h <= 4320;
    const char *render = get(ctx, "TOTK_RENDER_RES");
    int scene = render && *render && strcmp(render, "0") && sscanf(render, "%ux%u%c", &sw, &sh, &tail) == 2 && sw >= 64 && sh >= 64 && sw <= 4096 && sh <= 4096 && (double)sw * sh > 1600.0 * 900.0;
    if ((output_on && (double)w * h > 1920.0 * 1080.0) || scene) {
        active |= MOD_ROMFS_HEAP;
        char suffix[128]; if (!output_on) { w = 1920; h = 1080; }
        if (scene) snprintf(suffix, sizeof suffix, "%ux%u-scene-%ux%u/manifest.tsv", w, h, sw, sh);
        else snprintf(suffix, sizeof suffix, "%ux%u/manifest.tsv", w, h);
        if (mods_launch_path(path, sizeof path, game, out ? out : "extracted/v143/romfs-patches-out", suffix)) active |= mods_manifest_builtins(path);
    }
    if (get(ctx, "TOTK_DRS_MIN")) active |= MOD_ROMFS_DRS;
    return active;
}
