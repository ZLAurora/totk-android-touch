/* Android launch file syntax and menu allowlist, shared with mod preflight. */
#pragma once
#include <stdio.h>
#include <string.h>
static inline int settings_key(const char *name) {
    static const char *const keys[] = {
        "TOTK_FPS60", "TOTK_GPU_TIME", "TOTK_FRAMEGEN", "TOTK_RENDER_RES", "TOTK_ACQUIRE_SLACK", "TOTK_POST_SCALE", "TOTK_POST_SHARPNESS",
        "TOTK_POST_SGSR_SHARPNESS", "TOTK_FXAA", "TOTK_POST_AA", "TOTK_SHADOW_RES", "TOTK_OPERATION_MODE", "TOTK_NATIVE_UI",
        "TOTK_OVERLAY", "TOTK_OVERLAY_POS", "TOTK_COMPANION", "TOTK_FACE_BUTTONS", "TOTK_AUDIO_PREFILL_MS", "TOTK_LOCALE",
        "TOTK_LANG", "TOTK_RUMBLE", "TOTK_RUMBLE_GAIN", "TOTK_GYRO", "TOTK_AUTOLOAD", "TOTK_VK_SPLIT_PASS_DRAWS", "TOTK_ADPF_GPU",
        "TOTK_FPS60_HYSTERESIS", "TOTK_REALTIME", "TOTK_FRAME_LAG", "TOTK_FPS_AUTO", "DM_PRESENT_HZ", "DM_PRESENT_INTERVAL", "TOTK_PRESENT_SLOTS",
        "TOTK_VK_PRESENT", "TOTK_ACQUIRE_CLOCK", "TOTK_PACE", "TOTK_ASYNC_REPLAY", "TOTK_UNCAPPED", "TOTK_UNCAPPED_HZ", "TOTK_UNCAPPED_INTERVAL",
        "TOTK_UNCAPPED_DISPLAY_LOCK", "TOTK_FRAME_RATE_HINT", "TOTK_FRAME_RATE_HINT_HZ", "TOTK_DATA_DIR"
    };
    for (size_t i = 0; i < sizeof keys / sizeof *keys; i++) if (!strcmp(name, keys[i])) return 1;
    return 0;
}
/* 1: assignment, 0: blank/comment, -1: invalid; exactly the frontend's file grammar. */
static inline int env_line(char *line, char **name, char **value) {
    char *s = line; while (*s == ' ' || *s == '\t') s++;
    size_t n = strlen(s); while (n && (s[n - 1] == '\n' || s[n - 1] == '\r' || s[n - 1] == ' ')) s[--n] = 0;
    *name = s;
    if (!*s || *s == '#') return 0;
    if (!strncmp(s, "export ", 7)) s += 7;
    char *eq = strchr(s, '='); if (!eq || eq == s) return -1;
    *eq = 0; char *v = eq + 1;
    size_t vn = strlen(v); if (vn >= 2 && (v[0] == '"' || v[0] == '\'') && v[vn - 1] == v[0]) { v[vn - 1] = 0; v++; }
    *name = s; *value = v;
    return 1;
}
/* Process-only guest-output policy; the frontend also updates APP_WIDTH and logs it. */
static inline int android_scene_composition(const char *scale, const char *aa) {
    return (scale && (!strcmp(scale, "sgsr") || !strcmp(scale, "fsr"))) || (aa && !strcmp(aa, "smaa"));
}
static inline const char *android_guest_output(const char *output, int native_ui, int handheld, int scene) {
    if (scene || (native_ui && !handheld && (!output || !*output || !strcmp(output, "auto")))) return "0";
    return output;
}
