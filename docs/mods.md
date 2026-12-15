# Mods on Android

The **Mods** manager supports **Tears of the Kingdom 1.4.3** only. Open **Mods** from Home or
**Game data**, with the game closed. Changes apply at the **next start**, not to a running game.
Back up your saves in **Saves** before trying a mod.

## What works

- Complete game files under `romfs/` or `romfslite/`: additions and whole-file replacements.
- Selected `.ips`, `.ips32` and `.pchtxt` code-patch files under `exefs/`, targeting the verified
  1.4.3 **main** build and passing the port's safety checks.
- Common/base files plus selectable full-file options, including source-folder `info.json`
  declarations and folder variants. Not every package provides options.
- Multiple installed mods, individual enable switches, replacement, deletion and priority ordering.

**Format support is not a promise that a particular mod works.** A mod made for another game version
or an emulator can be incompatible with this native port. Integrity checks cannot prove that a mod
is trustworthy or that its game logic is correct. Code patches run with the app's privileges:
only import mods you trust.

Not supported: cheat codes, extra executable modules, replacing `main`/`sdk`/`subsdk*` or
`main.npdm`, bundled installers/plugins, deletion mods, or automatic merging of game resources.
The app does not download mods.

**Native `.tkcl` changelog packages are not supported.** Export plain, complete game files instead,
or obtain a full-file folder/ZIP release. Renaming `.tkcl` to `.zip`, or extracting only its internal
payload, does not turn changelogs into usable game files. Options that require dependencies or
changelog/resource merging are refused rather than shown as working.

## Folder and ZIP layouts

The simplest package looks like this; either content directory may be absent:

```text
My mod/
  romfs/
    Pack/...
  exefs/
    <complete-main-build-id>.ips
    my-patch.pchtxt
```

Choose `My mod` or its `romfs` folder with **Folder**, or import a ZIP containing the same layout.
Ordinary wrapper folders are accepted. Recognized export wrappers include:

```text
contents/0100F2C0115B6000/{romfs,exefs}/...
atmosphere/contents/0100F2C0115B6000/{romfs,exefs}/...
load/0100F2C0115B6000/<mod>/{romfs,exefs}/...
mods/contents/0100F2C0115B6000/<mod>/{romfs,exefs}/...
atmosphere/exefs_patches/<patch-set>/<complete-main-build-id>.ips
```

`romfslite` uses the same full-file paths and replacement behavior as `romfs` (the lightweight
layout introduced in Atmosphère 1.9.5); it is not a changelog or binary-delta format.
Files in `romfs` and `romfslite` that map to the same destination are refused; neither silently wins.
`romfs_ext` is detected but **refused**: it describes game-file IPS edits and `.stub` deletions,
not extra full files. Export complete files into `romfs` or `romfslite` instead. The importer
does not silently treat those edit/deletion instructions as game files.

The title ID must be `0100F2C0115B6000`. Game-file paths remain case-sensitive. For source options:

```text
My mod/
  romfs/...                              # common files
  options/<group>/info.json              # optional group declaration
  options/<group>/<choice>/info.json     # optional choice declaration
  options/<group>/<choice>/romfs/...
  options/<group>/<choice>/exefs/...
```

Sibling folders containing `romfs`/`exefs` can instead be variants of one mod. If their meaning is
ambiguous, the preview asks for **Import as separate mods** or **These are variants of one mod**.
Named mods inside title/load wrappers remain separate candidates. Check the preview; the app never
combines arbitrary folders into one effective mod without review.

## Import and manage

1. Close the game. Open **Mods → Add mod → Folder** or **ZIP file** and choose the source using
   Android's file picker. Other archive formats and encrypted ZIPs are not supported.
2. Review the detected candidates, names, layout, unsupported content and storage use.
   **Review files and options** checks the staged content and original game-file hashes.
   This can take time for large packages; keep enough free storage for staging and replacement.
3. Select any required options and compatible patch files, then review the warnings.
   A single matching patch is selected by default; multiple matching patches need explicit choices.
   Files for other builds remain inactive alternatives, not selectable performance presets.
4. Choose **Install**. If replacing an installed mod, explicitly select **Replace** in preview;
   importing again otherwise creates a separate entry. Cancel before commit keeps the old catalog.
5. Use the mod's separate enable switch, or open its details for **Options**, **Files**, **Patches**,
   **Conflicts** and **Delete mod**. Start the game after making your choices.

Unsupported required components block normal installation. **Import game files only** is an explicit
partial-import choice: it omits **all code patches and unsupported components**, and the original mod
may not function. It is not a way to make an executable-module mod compatible.

Imports are installed copies: later edits to the downloaded source do not update them. Use Replace
to update an installed mod; do not edit its managed files, manifests or `active.txt` by hand.
Mods live under the selected game folder's `mods/v143/` and move with game data. Deleting imported
game data also removes its mods; deleting one mod does not delete saves.
An interrupted cleanup may leave a non-active **cleanup pending** row; close the game and retry it.
Older manually installed content appears as **Existing manually installed mods** for review/migration;
unrelated legacy attachments are retained separately and never activated.

### Hand-placed folders

The Mods screen shows **Add mods here** and **Copy path**. Its app-owned shared inbox is normally:

```text
/sdcard/Android/data/com.aure.totk/files/mods-inbox/
```

Use the displayed path if Android reports a different spelling. Copy each mod as its own folder,
for example `mods-inbox/My mod/romfslite/Pack/...`. No root or All-files permission is needed by the
app. You can copy there over USB from a computer; Android 11+ may hide `Android/data` from on-device
file managers. In that case use **Add mod → Folder** with Android's file picker instead.
The inbox is independent of private game storage and is removed when the app is uninstalled.
If game data is already on accessible shared storage or an SD card, you can also put individual mod
folders directly under that game's `mods/v143/`. Do not use a managed ID or a dot-prefixed marker name.

Opening Mods performs a bounded, directory-only scan; **Scan for new folders** repeats it.
It shows the first 256 folders in path order, with a warning when more folders are not shown.
Review those folders, then scan again. The list shows reasons for unrecognized/refused folders.
Select a found folder and confirm **Review files and options** to enter the same import preview as Folder import, including
wrapper detection, validation, manifests and option choices. Scanning alone never installs anything.
Code patches start unselected for hand-placed folders; select trusted compatible files explicitly.
Choose **Install** only after reviewing the preview.

Adoption always copies into staging. The app never writes into or deletes from a hand-placed source
folder, including its notes and patches omitted by **Import game files only**. Cancel, validation
failure and interrupted installation leave the originals intact. After importing, the screen says
**Imported. The original folder is still in &lt;path&gt;; you can delete it with a file manager.**
Use the adjacent **Copy path** to locate it. Keep enough free space for both copies until you remove
the original yourself.

The app privately remembers imported source paths, directory device/inode identities, and a
size/modification-time summary of their top-level entries. It retains at most **512 records** in a
file of at most **1 MiB**, pruning vanished sources first and then the oldest records. A source whose
record was pruned is offered again as new; if an installed mod still names that path, the found-folder
row says **Imported before**. Retained unchanged sources are not offered again, even after restarting,
legacy migration, or deleting/replacing the installed mod. A changed identity or top-level summary
offers the folder as new with a note; it does not update the installed copy automatically.
Scanning does not hash payloads or inspect nested file changes: use **Add mod → Folder** and **Replace**
for edits confined to deeper files. No marker is written into the source.
Failed imports stay in place with their reason; fix the package and scan again. An existing legacy
`manifest.tsv` belongs to the separate one-time migration; its files are never adopted twice.

## Options, order and conflicts

**Options** explains whether a group needs one choice, allows none, or allows several.
Use **Save** to keep a draft, **Cancel** to discard it, or **Restore mod defaults** to reset only that
mod's choices. Common/base content stays included; selected option roots take priority over base
content, with higher declared priorities first. Dependency-based options are not supported.
**Patches** lists file-level selections; sections inside a pchtxt file are not separate UI options.

In **Change order**, the **first mod has highest priority**. Select a mod, use **Move up / Move down**,
then **Save**. An option of a lower mod never outranks a higher mod.

- **Same game-file path:** the first selected root wins the **entire file**. Conflicts show each
  owner's mod name and option/choice (or Common files); select an owner to open its mod's details.
  Internal IDs remain in **Copy diagnostics**, not the owner labels. The app does not combine
  changes inside that asset; a lower mod can lose part of its intended behavior. Use one externally
  merged full-file export when resource merging is needed.
- **Code writes overlap:** launch is blocked, even for identical bytes or two patches in the same mod.
  Reordering cannot fix this; deselect one conflicting patch/mod.
- **Active built-in game files or file/directory collisions:** launch is blocked with the path,
  owner and conflicting setting. Inactive built-ins do not block game-file mods; their conflict
  notes explain which setting or built-in overlay would block a later launch.

Draft choices/order can show conflicts before saving. Save or explicitly discard a draft before Play.
Every new start checks the selected content and effective launch settings again; failed validation
does not start an older selection. Start/Play with a game already alive returns to that session
without preparing or changing its mod plan.
The native conflict view is bounded, so a short list is not proof that all other files are compatible.

## Code patches and built-in features

Code patches must identify the complete verified main build: IPS uses its build-ID filename;
pchtxt uses `@nsobid`. A version-like or friendly filename is not sufficient for IPS.
The loader checks addresses, instruction forms, rewritten code, relocated data and built-in ownership
before applying the selected set. Unsupported directives, unsafe instructions and writes into reserved
ranges are refused, not silently skipped. Verified game images on disk are not modified.

Many public performance/visual patches replace behavior the port already owns. Use the built-in
controls instead:

| Mod feature | Built-in control |
|---|---|
| 60 fps | **Graphics → Performance → Frame rate → 60**; performance depends on the device. |
| Resolution | **Graphics → Performance → Render resolution**; **Screen → Console mode** also selects the game's handheld/docked behavior. |
| Shadows | **Graphics → Picture → Shadows**. |
| FXAA | **Graphics → Picture → Anti-aliasing → Game (FXAA)**, **SMAA** or **Off**. |
| Camera/aspect patches | The port reserves its own camera/aspect implementation. There is no separate aspect-ratio selector in Settings; **Native HUD** and **Upscaler** are not replacements for an aspect-ratio mod. |

Built-in **code ranges** remain reserved **even when their setting is off**. Turning off a setting
does not make an overlapping code patch safe.

RomFS game-file ownership instead follows the launch being planned. HeapDef is protected when a
larger output or render resolution needs expanded heaps; Bootup is protected when dynamic
resolution (`TOTK_DRS_MIN`) is enabled. The UI layout and game-over flow are protected only if
the selected built-in overlays actually contain those files. Standard Android installs do not
activate the optional UI/game-over overlays. A UI overlay can include the capture fix as well as
ultrawide layouts, so its actual contents, not just the aspect setting, determine ownership.
The menu settings, developer `totk.env` overrides and Android defaults are considered together.
Enabling a conflicting setting later blocks Play and names the mod; disabling a user mod does
not disable the built-in. **Copy diagnostics** retains the raw details for troubleshooting.

### One-time preparation on existing installs

An older install may need **Prepare code-patch safety** before its first selected code patch.
The app tries the saved original setup picks. If they are missing or access was revoked, use
**Original setup files for code-patch safety** to select the same Base, Update and Keys inputs
(or the decrypted ExeFS folder) again, then retry preparation.

This cancellable step regenerates verified main safety metadata only. It does not replace installed
game images, rewrite tables, saves or mods, and it does not run the other setup stages.
New code setup prepares this metadata automatically. **RomFS-only mods and vanilla starts never
require it.** Preparation does not bypass a patch refusal.

## Recovery and saves

**Start without mods once** starts without every user mod for that launch, including developer
user-mod overrides. Built-in port features remain enabled. Your enable switches, options and order
are unchanged; the next ordinary start uses them again.

If an interrupted mod change cannot be finished, Play keeps its recovery record and starts
**without mods once**, with a notice. Open **Mods** for the failed step and **Retry** after fixing the
storage/folder problem. **Discard unfinished change** requires confirmation: it preserves the
unfinished record and staged/backup files in the game folder's `mods/discarded-<uuid>/`, and keeps
affected mods out of the plan. Discard is resumable: reopening Mods finishes preserving these files
before any orphan cleanup.
Use **Details → Revalidate installed files** to check their metadata, game files and patches before
they can run again. A failed check leaves the mod quarantined; replace or delete damaged content.

An interrupted-start warning means the previous modded launch did not reach its first successfully
presented frame; it does **not** prove a mod caused the interruption. Try the one-time vanilla start,
then review **Conflicts / Copy diagnostics**, disable suspect mods and test them one at a time.

**Saves are shared with unmodded play, not isolated per mod.** Mods can change them permanently.
Disabling/deleting a mod or using the one-time vanilla start does not undo saved changes or restore
a backup. Export a backup in **Saves** first; a save made with added content may need that mod later.
Companion art remains vanilla, so modded maps/UI may disagree with it; use **Second screen** to turn
the companion off if needed.
