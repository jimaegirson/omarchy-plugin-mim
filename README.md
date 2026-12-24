# MIM — Make It Mine

An Omarchy shell bar plugin that turns a name or short phrase into an
Omarchy-style block-letter wordmark and makes it yours. Optional bonus text can
sit in the four corners around the wordmark, and Norwegian, Danish, Swedish and
Icelandic letters (`Æ Ø Å Ä Þ Ð Á É Í Ó Ú Ý Ö`) are drawn in the same style.

Use the wordmark as:

- your **screensaver** wordmark (`~/.config/omarchy/branding/screensaver.txt`),
- a **transparent PNG** (plus ASCII source) saved in `~/Pictures/mim/`,
- with the optional root-owned helper: your **login/startup-cover and boot
  splash logo** (`/usr/share/omarchy/default/splash/ui/Logo.qml`, with boot
  images rebuilt for the boot splash), and your **terminal logo**
  (`/usr/share/omarchy/logo.txt`, shown by `omarchy-show-logo`, e.g.
  `omarchy update`).

## Screenshots

![MIM — Make It Mine popup with live wordmark preview](preview.png)

`preview.gif` cycles through five showcase setups — each with its screensaver
actually running and the MIM window that produced it. Full-resolution PNGs are
in [`screenshots/`](screenshots/).

| # | Setup | Screensaver running | MIM window |
| --- | --- | --- | --- |
| 01 | **ÆGIRSON** — true Æ ligature, compact three-corner captions | ![ÆGIRSON screensaver](screenshots/aegirson-screensaver.png) | ![ÆGIRSON MIM window](screenshots/aegirson-window.png) |
| 02 | **MAKE IT MINE** — wide one-line wordmark, all four corners | ![MAKE IT MINE screensaver](screenshots/make-it-mine-screensaver.png) | ![MAKE IT MINE MIM window](screenshots/make-it-mine-window.png) |
| 03 | **OMARCHY** — short wordmark framed by four captions | ![OMARCHY screensaver](screenshots/omarchy-screensaver.png) | ![OMARCHY MIM window](screenshots/omarchy-window.png) |
| 04 | **JIM ÆGIRSON** — two-word name with Æ in the middle | ![JIM ÆGIRSON screensaver](screenshots/jim-aegirson-screensaver.png) | ![JIM ÆGIRSON MIM window](screenshots/jim-aegirson-window.png) |
| 05 | **PRIMORDIAL SAGE TWINS** — long phrase, automatic two-line wrap | ![PRIMORDIAL SAGE TWINS screensaver](screenshots/primordial-sage-twins-screensaver.png) | ![PRIMORDIAL SAGE TWINS MIM window](screenshots/primordial-sage-twins-window.png) |

## Install

```bash
omarchy plugin add https://github.com/jimaegirson/omarchy-plugin-mim.git
omarchy plugin enable jimaegirson.mim --section right
```

`omarchy plugin add --enable` also works, and lets you pick the bar section
interactively (the default is `right`). Then click **MIM** in the bar.

Manual/local install: copy this plugin folder to
`~/.config/omarchy/plugins/jimaegirson.mim/`, then run
`omarchy-shell shell rescanPlugins` and
`omarchy plugin enable jimaegirson.mim --section right`.

## Remove

```bash
omarchy plugin disable jimaegirson.mim
omarchy plugin remove jimaegirson.mim
```

Removing the plugin does not touch what MIM already changed on your system:

- To put Omarchy's stock **screensaver** wordmark back, run
  `omarchy branding screensaver reset` before or after removing the plugin.
- To restore the stock **splash** and **terminal** logos, click **Stock logo**
  (or run `sudo /usr/local/libexec/mim-helper --scope reset`) before removing
  the plugin and helper. The installed splash/terminal logos stay in place even
  if you remove the plugin or helper.
- Saved PNGs and ASCII sources in `~/Pictures/mim/` are left alone; delete that
  folder yourself if you no longer want them.
- To remove the optional root-owned helper itself, run
  `sudo rm -f /usr/local/libexec/mim-helper`. The helper is not deleted by
  `omarchy plugin remove`.

## What it does

Click **MIM** in the bar, type a phrase, and watch the live preview. Add any
optional **Bonus text** — Top left, Top right, Bottom left, Bottom right — then
press **Enter** or click **Make it mine**. MIM:

1. Renders the main phrase with Omarchy's own `omarchy-ascii` tool (the Delta
   Corps Priest 1 FIGlet font the Omarchy logo is drawn in), and draws custom
   glyphs for the Norwegian, Danish, Swedish and Icelandic letters `Æ Ø Å Ä Þ Ð
   Á É Í Ó Ú Ý Ö` in the same Omarchy style (`Æ` is the font's A and E shapes fused
   into one ligature; `Ø`, `Å`, `Ä`, `Ð` and the accented letters are built from the
   font's own glyphs). Accents outside that set fold (`À` becomes `A`, `Ü`
   becomes `U`); `Café` becomes `CAFÉ` because `É` is in the regional set; unmatched digits and punctuation in the name are skipped
   with a note.
2. Places each caption in its corner. A caption shares the art's first/last
   row when that row has room (a compact lockup); otherwise MIM adds a caption
   row above or below. Captions accept printable ASCII plus the regional
   letters `Æ æ Ø ø Å å Ä ä Þ þ Ð ð Á á É é Í í Ó ó Ú ú Ý ý Ö ö`, including digits
   and punctuation, and keep their case.
3. Replaces `~/.config/omarchy/branding/screensaver.txt` with the new ASCII
   lockup.
4. Saves a transparent white PNG to `~/Pictures/mim/<phrase>.png` (plus the
   matching `<phrase>.txt` ASCII source) with the same block art and captions
   for wallpapers, splash art, or any other use. When bonus text is present, a
   short hash is added to the file name so different lockups of the same name
   do not overwrite each other.

**Preview** opens the screensaver with the current draft — including any bonus
text you have typed — without applying it. It writes a temporary draft in the
runtime directory and passes that to the screensaver, so `screensaver.txt` and
your PNGs stay untouched until you press **Make it mine**. **Reset** puts
Omarchy's stock wordmark back in `screensaver.txt` and clears the form; it
never deletes your PNGs.

Paste works with **Ctrl+V**, **Shift+Insert** (the Omarchy clipboard manager's
paste chord), and the **Paste** button beside the name field. Regional letters
keep their identity: `Ægirson` uses a true Æ ligature, `Ø`/`Å`/`Ä`/`Þ`/`Ð` and
the Icelandic accented letters get custom glyphs in the wordmark, and captions
keep their original case (`æ ø å ä þ ð á é í ó ú ý ö` included). Accents outside
that set fold to their base letter.

Long names wrap at word boundaries into up to three centered lines (128
columns per line, matching the screensaver's usual canvas). The main wordmark
draws **A–Z, Æ, Ø, Å, Ä, Þ, Ð, Á, É, Í, Ó, Ú, Ý, Ö, and spaces**; digits and
punctuation in the name are skipped with a note in the popup. Captions keep
their own case and punctuation.

Example: name `Ægirson` with Top left `Primordial Sage Twins`, Bottom left
`Psychadelic Wizards`, and Bottom right `Trademark` produces the same kind of
lockup as a hand-made wordmark: the title on the left, the giant name in the
middle, and the two footer captions tucked into the bottom corners.

## What MIM changes on your system

Everything below happens only when you click the named button; nothing runs in
the background and MIM makes no network requests.

| Path / action | Changed by | When |
| --- | --- | --- |
| `~/.config/omarchy/branding/screensaver.txt` | MIM as your user | **Make it mine** writes your wordmark; **Reset** restores Omarchy's stock wordmark |
| `~/Pictures/mim/<slug>.png` and `<slug>.txt` | MIM as your user | **Make it mine** saves the transparent PNG and ASCII source |
| `$XDG_RUNTIME_DIR/mim/` | MIM as your user | Live preview PNG and temporary **Preview** draft only |
| `/usr/share/omarchy/default/splash/ui/Logo.qml` | Root-owned helper (`sudo`) | **Login logo** / **Login + Boot** replaces the login greeter and startup-cover logo |
| `/var/lib/omarchy/mim/Logo.stock.qml` | Root-owned helper (`sudo`) | First splash replacement saves Omarchy's stock `Logo.qml` for **Stock logo** |
| `/usr/share/omarchy/logo.txt` | Root-owned helper (`sudo`) | **Terminal logo** replaces the logo shown by `omarchy-show-logo` (e.g. `omarchy update` screens) |
| `/var/lib/omarchy/mim/logo.stock.txt` | Root-owned helper (`sudo`) | First terminal-logo replacement saves the stock `logo.txt` for **Stock logo** |
| Boot images (initramfs/boot entries) | Root-owned helper (`sudo`) via fixed `/usr/bin/omarchy-boot-sync-initcpio` | **Login + Boot**; **Stock logo** when the splash logo was restored |
| `/usr/local/libexec/mim-helper` | You, manually (`sudo install` from the pinned, checksum-verified helper commit) | One-time optional helper install via **Copy helper install** / README; MIM never runs `sudo` to install it |

The screensaver and PNG features work without the optional root helper. The
helper is a fixed root-owned executable; MIM only sends it validated data
payloads, never plugin scripts or QML.

### Login & boot logo (Omarchy 4.0+, optional root helper)

The new Omarchy splash UI draws its logo from
`/usr/share/omarchy/default/splash/ui/Logo.qml` — the login greeter, the
desktop startup cover, and (copied into the initramfs) the boot splash all use
that one component. That file is root-owned, so MIM keeps the privileged part
in a small root-owned helper that you install once yourself. Install it from a
fixed reviewed commit, and verify its SHA-256 before the privileged copy:

```bash
(
  set -euo pipefail
  MIM_COMMIT=5d9170f70e0a266f88a1467bb8edffbe0e6aafed
  MIM_SRC="$(mktemp -d)"
  trap 'rm -rf "$MIM_SRC"' EXIT
  git clone https://github.com/jimaegirson/omarchy-plugin-mim.git "$MIM_SRC"
  git -C "$MIM_SRC" checkout --detach "$MIM_COMMIT"
  echo "017f9fcd1905dc196418c50d5fd5f4f6b6cf34de79b48f51fa1c739ca345ed5c  $MIM_SRC/helper/mim_helper.py" | sha256sum -c - &&
  sudo install -d -o root -g root -m 0755 /usr/local/libexec &&
  sudo install -o root -g root -m 0755 "$MIM_SRC/helper/mim_helper.py" /usr/local/libexec/mim-helper
)
```

Run those commands once from a terminal. Do not copy the helper from your live
plugin checkout: plugin updates move that checkout. The commands run in a subshell with `set -euo pipefail` and a private `mktemp -d`
directory, check out the fixed reviewed commit (detached HEAD), verify that
`helper/mim_helper.py` matches the reviewed SHA-256 (`sha256sum -c -` must
print `OK`), and only then, conditionally on that verification, elevate to
create the root-owned directory and copy the file to the fixed path
`/usr/local/libexec/mim-helper` (mode `0755`, owned by `root:root`). MIM checks
that the installed file is a regular, root-owned, non-writable executable **and**
that its SHA-256 matches the reviewed helper hash before enabling the
login/boot buttons; without it those buttons are disabled and the rest of MIM
works normally. While the helper is missing, the login/boot section also shows
a non-privileged **Copy helper install** button that copies these pinned,
hash-verified commands to the clipboard so you can paste and run them in a
terminal; MIM itself never runs `sudo` or installs the helper. When a new
plugin release updates the helper, repeat the installation from that release's
reviewed commit. To remove the helper later, run
`sudo rm -f /usr/local/libexec/mim-helper`.

Once installed, the **Login & boot logo** row can apply the current draft
(wordmark + bonus text) using the same five-band accent shading and caption
font the initramfs already carries:

- **Login logo** — installs the current draft for the login screen and startup
  cover. An Omarchy floating terminal opens and asks for your password
  (`sudo /usr/local/libexec/mim-helper …`).
- **Login + Boot** — does the same, then runs `omarchy-boot-sync-initcpio` as
  root to rebuild the boot images so the boot splash shows your wordmark too.
  This can take a minute; progress is shown in the floating terminal.
- **Terminal logo** — installs the current draft as `/usr/share/omarchy/logo.txt`,
  the logo printed by `omarchy-show-logo` in Omarchy presentation terminals
  such as `omarchy update`. The stock file is backed up to
  `/var/lib/omarchy/mim/logo.stock.txt`.
- **Stock logo** — restores Omarchy's original `Logo.qml` (from
  `/var/lib/omarchy/mim/Logo.stock.qml`), the stock terminal logo, and rebuilds
  boot images if needed.

**How the privileged step stays contained.** The plugin only prepares a small
base64url layout payload — the composed block-character art and caption
strings, never QML or code — and asks sudo to run the fixed root-owned helper
with `--scope login|boot|reset --payload …`. Root never reads or executes a
script, interpreter argument, or QML file from the user-writable plugin
directory, and plugin changes cannot alter the root-owned helper. The helper
strictly validates the payload (allowed characters, row/column limits, caption
lengths, numeric placements, known fields) and generates `Logo.qml` itself from
a fixed template: captions are JSON-encoded and the SVG path is derived only
from the five block characters. A tampered payload can change only the wordmark
or captions, never the QML code. Backups and atomic writes use the fixed paths
above, and boot rebuilds use the fixed root-owned
`/usr/bin/omarchy-boot-sync-initcpio`. Because `Logo.qml` is package-owned, an
Omarchy update can overwrite it with the stock version; re-apply from MIM after
an update. These buttons require the new Omarchy 4.0+ splash UI and report an
error on older layouts that have no splash `Logo.qml`.

## Requirements and permissions

- **Omarchy** with `omarchy-shell` and its bundled `omarchy-ascii` tool (the
  Delta Corps Priest 1 FIGlet font). No separate font package is needed for
  the main wordmark.
- **Python 3** (standard library only) to run `mim.py` and the root helper.
- **`rsvg-convert`** (librsvg) or **ImageMagick `magick`** to rasterize the
  PNG; MIM uses `rsvg-convert` first and falls back to `magick`.
- **JetBrains Mono Nerd Font** (Omarchy's default monospace font, with a plain
  monospace fallback) for the caption glyphs in the PNG.
- **Login/Boot/Terminal logo only:** the new Omarchy 4.0+ splash UI
  (`/usr/share/omarchy/default/splash/ui/Logo.qml`), an installed floating
  terminal (`omarchy-launch-floating-terminal-with-presentation`),
  `omarchy-boot-sync-initcpio` for boot rebuilds, the one-time root-owned
  helper install above, and your `sudo` password when you click one of those
  buttons. The privileged step runs in a visible terminal and writes only the
  fixed package path, its stock backup under `/var/lib/omarchy/mim/`, and — for
  boot — rebuilds the boot images.
- No network access. Screensaver, PNG, preview and helper-status actions run as
  your normal user.
- MIM writes only when you press **Make it mine** or **Reset**: it updates
  `~/.config/omarchy/branding/screensaver.txt`, saves PNG/TXT copies in
  `~/Pictures/mim/`, and uses `$XDG_RUNTIME_DIR/mim/` for live preview drafts.
  **Preview** does not modify `screensaver.txt`.

## Files

- `manifest.json` — plugin manifest (`jimaegirson.mim`, bar widget).
- `BarWidget.qml` — the MIM bar button, live preview, bonus text fields, and
  keyboard-focusable `KeyboardPanel` UI (so the name field takes typing as
  soon as the card opens).
- `mim.py` — standard-library user-level helper: normalizes text and captions,
  calls `omarchy-ascii`, draws the custom Æ glyph and joins it into the wordmark,
  lays out wrapped lines and caption placement, rasterizes PNG via
  `rsvg-convert` (falling back to ImageMagick), stages drafts for Preview,
  prepares the validated data-only layout payload for the login/boot logo,
  reports whether the root helper is installed, writes files atomically, and
  resets from Omarchy's stock logo.
- `helper/mim_helper.py` — the audited root-owned installer source that the
  user copies once to `/usr/local/libexec/mim-helper` (see the login/boot
  section). It validates the layout payload, generates the splash `Logo.qml`
  from a fixed template, backs up/restores the stock file, and runs the fixed
  `/usr/bin/omarchy-boot-sync-initcpio` for boot rebuilds. Root runs only this
  installed fixed path, never a file from the user-writable plugin directory.
- `i18n/en.json` — English strings (Omarchy `Commons.Translations`; other
  languages can be added as sibling JSON catalogs).
- `test_mim.py` — regression tests (`python3 test_mim.py`).
- `preview.png` — static hero preview; `preview.gif` — animated slideshow of
  all five showcase setups (used as the marketplace preview).
- `screenshots/` — 1920×1080 captures of the five screensaver designs running
  (via the real `omarchy-screensaver` colorshift effect) plus 1280×720 MIM
  window slides showing the actual popup for each setup.

## Notes

- Preview state lives in `$XDG_RUNTIME_DIR/mim/` (`preview.png` and the
  screensaver `draft.txt`, or a private `mim-<uid>` folder under `/tmp` when
  no runtime dir exists).
- Idle MIM starts no timers or processes; work only happens while the popup is
  open or an action is running.
- No network access. Text is passed as an argument to the local helper and
  then restricted to A–Z/Æ/space for the wordmark and printable ASCII plus
  Æ/æ for captions before anything is rendered or written. No shell
  interpolates user text.
- The PNG is drawn from the exact ASCII block grid at 8× with a transparent
  background and padding; caption text uses JetBrains Mono Nerd Font (the
  screensaver's own font), so the PNG mirrors the screensaver lockup.
- Reset restores `/usr/share/omarchy/logo.txt`, matching
  `omarchy branding screensaver reset`.
- The login/boot helper lives at `/usr/local/libexec/mim-helper` (root-owned,
  non-writable). The installed splash logo is
  `/usr/share/omarchy/default/splash/ui/Logo.qml` and the stock backup is
  `/var/lib/omarchy/mim/Logo.stock.qml`. Only the `Login logo`, `Login + Boot`
  and `Stock logo` buttons invoke the helper, and only after you authenticate
  in the floating terminal.
- In a vertical (left/right) bar the button collapses to **M** so it fits the
  narrow slot; click it for the same full card.

## License

MIT © 2026 Jim Ægirson. See [LICENSE](LICENSE).
