package com.aure.totk.setup;

import java.io.File;
import java.io.IOException;
import java.util.Map;

/** Injectable boundary: host tests pass ModStore.Native doubles and never load the Android library. */
final class ModNative implements ModStore.Native {
    private final android.content.Context context;
    ModNative(android.content.Context context) { this.context = context.getApplicationContext(); }
    private static Map<String, Object> response(String json) throws IOException { return ModFiles.object(ModFiles.parse(json, 2 << 20)); }
    @Override public Map<String, Object> preflight(File game, File plan) throws IOException {
        try { return response(NativeSetup.modsPreflight(ModFiles.json(ModFiles.map("gameDir", game.getPath(), "plan", plan.getPath(), "privateDir", context.getFilesDir().getAbsolutePath())))); }
        catch (LinkageError unavailable) { throw new IOException("Mod validation library is unavailable", unavailable); }
    }
    @Override public Map<String, Object> inspect(File game, File patch) throws IOException {
        try { return response(NativeSetup.modsInspectPatch(ModFiles.json(ModFiles.map("gameDir", game.getPath(), "file", patch.getPath())))); }
        catch (LinkageError unavailable) { throw new IOException("Patch inspection library is unavailable", unavailable); }
    }
    @Override public void prepare(File game, ModFiles.Cancel cancel, ModFiles.Progress progress) throws IOException {
        cancel.check();
        try (Inputs.Opened opened = Inputs.load(context).openSafety(context)) {
            if (!opened.lostRoles.isEmpty()) throw new ModFiles.Invalid("safety_inputs", Strings.MODS_SAFETY_INPUTS_HINT + "\n" + String.join(", ", opened.unreadable));
            opened.request.put("gameDir", game.getPath());
            cancel.check(); cancel.signal(NativeSetup::cancel);
            Map<String, Object> result = response(NativeSetup.modsPrepareSafety(opened.request.toString(),
                    (stage, done, total, detail) -> progress.update(Strings.MODS_SAFETY_PREPARING, done, 0, detail)));
            cancel.check();
            if (!Boolean.TRUE.equals(result.get("ok"))) {
                boolean missingInput = false;
                for (Object error : ModFiles.list(result.get("errors")))
                    missingInput |= "missing_input".equals(ModFiles.string(ModFiles.object(error), "code"));
                throw new ModFiles.Invalid(missingInput ? "safety_inputs" : "safety",
                        Strings.MODS_SAFETY_INPUTS_HINT + "\n" + ModFiles.json(result));
            }
        } catch (org.json.JSONException malformed) { throw new IOException("Could not open the original setup inputs", malformed); }
        catch (LinkageError unavailable) { throw new IOException("Code-patch preparation library is unavailable", unavailable); }
        finally { cancel.signal(null); }
    }
}
