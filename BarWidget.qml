import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// MIM — Make It Mine.
// Click MIM, type a phrase, and get an Omarchy-style block-letter wordmark
// rendered with Omarchy's own omarchy-ascii font. Optional bonus text goes in
// the four corners around the wordmark. Enter applies the composed lockup to
// the screensaver and saves a transparent white PNG under ~/Pictures/mim/.
BarWidget {
  id: root
  moduleName: "jimaegirson.mim"

  readonly property string pluginDir: decodeURIComponent(String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "")).replace(/\/$/, "")
  readonly property string helperPath: pluginDir + "/mim.py"
  readonly property string homeDir: Quickshell.env("HOME") || ""

  property bool popupOpen: false
  property string inputText: ""
  property string topLeftText: ""
  property string topRightText: ""
  property string bottomLeftText: ""
  property string bottomRightText: ""

  // Live preview state. The helper renders a transparent preview PNG in the
  // runtime directory, in the popup's text color, so the preview matches what
  // will be applied and reads well on any theme.
  property string previewPng: ""
  property int previewRevision: 0
  property string previewErrorCode: ""
  property int previewErrorLimit: 32
  property string previewInFlight: ""
  property string previewPending: ""
  property bool previewHasPending: false
  property bool previewBusy: false
  property string previewStdout: ""
  property string previewStderr: ""

  // Apply / preview / reset state.
  property bool applying: false
  property bool previewing: false
  property bool systemPreparing: false
  property bool resetting: false
  readonly property bool busy: applying || previewing || systemPreparing || resetting
  property string skippedText: ""
  property string statusKind: ""
  property string statusCode: ""
  property string statusArg: ""
  property string applyStdout: ""
  property string applyStderr: ""
  property string stageStdout: ""
  property string stageStderr: ""
  property string logoPrepareStdout: ""
  property string logoPrepareStderr: ""
  property string pendingLogoScope: ""
  property bool helperInstalled: false
  property string helperStdout: ""
  property string helperStderr: ""
  readonly property string helperCommit: "386fad3db8c65f379a72fd2ba6a76d5760ae5e0e"
  readonly property string helperSha256: "017f9fcd1905dc196418c50d5fd5f4f6b6cf34de79b48f51fa1c739ca345ed5c"
  property string resetStdout: ""
  property string resetStderr: ""

  readonly property bool hasPreview: previewPng !== "" && previewErrorCode === ""
  readonly property string previewErrorText: previewErrorCode === "" ? "" : errorLabel(previewErrorCode, previewErrorLimit)
  readonly property string statusText: {
    if (statusKind === "applied") return strings.t("panel.status.applied").arg(statusArg)
    if (statusKind === "reset") return strings.t("panel.status.reset")
    if (statusKind === "helperCopied") return strings.t("panel.status.helperCopied")
    if (statusKind === "error") return errorLabel(statusCode, Number(statusArg) || 32)
    return ""
  }
  readonly property color statusColor: statusKind === "error" ? Commons.Color.urgent : Commons.Color.popups.text
  readonly property color dimText: Qt.darker(Commons.Color.popups.text, 1.35)

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  component CaptionField: Column {
    id: fieldRoot
    property string label: ""
    property string placeholder: ""
    property string value: ""
    signal edited(string text)

    spacing: Style.space(2)

    Text {
      textFormat: Text.PlainText
      width: parent.width
      text: fieldRoot.label
      color: root.dimText
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
      elide: Text.ElideRight
    }

    TextField {
      id: captionInput
      width: parent.width
      enabled: !root.busy
      text: fieldRoot.value
      placeholderText: fieldRoot.placeholder
      maximumLength: 36
      selectByMouse: true
      activeFocusOnTab: true
      foreground: Commons.Color.popups.text
      accent: Commons.Color.accent
      font.pixelSize: Style.font.bodySmall
      onTextEdited: fieldRoot.edited(text)
      Keys.onPressed: function(event) {
        if (root.isPasteShortcut(event)) {
          captionInput.paste()
          event.accepted = true
        }
      }
      Keys.onEscapePressed: function(event) {
        root.close()
        event.accepted = true
      }
    }
  }

  function close() {
    popupOpen = false
  }

  function parseJson(raw) {
    try {
      var data = JSON.parse(String(raw || ""))
      return data && typeof data === "object" ? data : null
    } catch (e) {
      return null
    }
  }

  function errorLabel(code, limit) {
    if (code === "empty") return strings.t("panel.error.empty")
    if (code === "no_letters") return strings.t("panel.error.noLetters")
    if (code === "too_long") return strings.t("panel.error.tooLong").arg(Commons.I18n.formatNumber(limit))
    if (code === "caption_too_long") return strings.t("panel.error.captionTooLong").arg(Commons.I18n.formatNumber(limit))
    if (code === "font_missing") return strings.t("panel.error.fontMissing")
    if (code === "render_failed") return strings.t("panel.error.renderFailed")
    if (code === "write_failed") return strings.t("panel.error.writeFailed")
    if (code === "helper_missing") return strings.t("panel.error.helperMissing")
    return strings.t("panel.error.generic")
  }

  function shortPath(path) {
    var value = String(path || "")
    if (root.homeDir !== "" && value.indexOf(root.homeDir + "/") === 0)
      return "~" + value.slice(root.homeDir.length)
    return value
  }

  function hexColor(color) {
    function byte(value) {
      var n = Math.round(Math.max(0, Math.min(1, Number(value))) * 255)
      var s = n.toString(16)
      return s.length < 2 ? "0" + s : s
    }
    return "#" + byte(color.r) + byte(color.g) + byte(color.b)
  }

  // Ctrl+V and Shift+Insert both paste into our fields explicitly. The
  // fallback matters for the Omarchy clipboard manager, which pastes with
  // Shift+Insert, and for clipboard providers whose non-ASCII text the
  // default shortcut path drops.
  function isPasteShortcut(event) {
    if (event.key === Qt.Key_V
        && (event.modifiers & Qt.ControlModifier)
        && !(event.modifiers & Qt.ShiftModifier)
        && !(event.modifiers & Qt.AltModifier))
      return true
    if (event.key === Qt.Key_Insert && (event.modifiers & Qt.ShiftModifier))
      return true
    return false
  }

  function appendCaptionArgs(args) {
    var captions = [
      ["--top-left", root.topLeftText],
      ["--top-right", root.topRightText],
      ["--bottom-left", root.bottomLeftText],
      ["--bottom-right", root.bottomRightText],
    ]
    for (var i = 0; i < captions.length; i++) {
      var value = String(captions[i][1] || "").trim()
      if (value !== "") args.push(captions[i][0], value)
    }
  }

  function markEdited() {
    if (!root.popupOpen || root.busy) return
    root.statusKind = ""
    root.statusCode = ""
    root.statusArg = ""
    previewDebounce.restart()
  }

  // ---- Live preview ------------------------------------------------------

  function runPreview(raw) {
    var args = [root.helperPath, "preview", "--color", root.hexColor(Commons.Color.popups.text)]
    root.appendCaptionArgs(args)
    args.push("--", raw)
    root.previewInFlight = raw
    root.previewBusy = true
    root.previewStdout = ""
    root.previewStderr = ""
    previewProc.command = args
    previewProc.running = true
  }

  function requestPreview() {
    if (!root.popupOpen) return
    var raw = String(root.inputText || "").trim()
    if (raw === "") {
      root.previewInFlight = ""
      root.previewPending = ""
      root.previewHasPending = false
      root.previewPng = ""
      root.previewErrorCode = ""
      root.previewErrorLimit = 32
      root.skippedText = ""
      root.previewBusy = false
      if (previewProc.running) previewProc.running = false
      return
    }
    if (previewProc.running) {
      root.previewPending = raw
      root.previewHasPending = true
      return
    }
    root.runPreview(raw)
  }

  function applyPreviewResult(parsed) {
    if (!parsed) {
      root.previewErrorCode = "generic"
      root.previewErrorLimit = 32
      root.previewPng = ""
      root.skippedText = ""
      return
    }
    if (parsed.ok !== true) {
      root.previewErrorCode = String(parsed.error || "generic")
      root.previewErrorLimit = Number(parsed.limit || 32)
      root.previewPng = ""
      root.skippedText = ""
      return
    }
    root.previewErrorCode = ""
    root.previewErrorLimit = 32
    root.skippedText = Array.isArray(parsed.skipped) ? parsed.skipped.join(" ") : ""
    root.previewPng = String(parsed.preview || "")
    root.previewRevision += 1
  }

  function finishPreview(exitCode) {
    var parsed = root.parseJson(root.previewStdout)
    var requested = root.previewInFlight
    root.previewInFlight = ""
    if (root.previewStderr !== "")
      console.warn("mim preview:", root.previewStderr.trim())
    if (!root.popupOpen) {
      root.previewBusy = false
      root.previewHasPending = false
      root.previewPending = ""
      return
    }
    root.applyPreviewResult(parsed)
    if (root.previewHasPending) {
      var next = root.previewPending
      root.previewHasPending = false
      root.previewPending = ""
      if (next !== requested && next !== "") root.runPreview(next)
      else root.previewBusy = false
    } else {
      root.previewBusy = false
    }
  }

  // ---- Apply / reset / preview the screensaver ---------------------------

  function apply() {
    if (root.busy) return
    var raw = String(root.inputText || "").trim()
    if (raw === "") {
      root.statusKind = "error"
      root.statusCode = "empty"
      root.statusArg = ""
      return
    }
    previewDebounce.stop()
    root.applying = true
    root.statusKind = ""
    root.statusCode = ""
    root.statusArg = ""
    root.applyStdout = ""
    root.applyStderr = ""
    var args = [root.helperPath, "apply"]
    root.appendCaptionArgs(args)
    args.push("--", raw)
    applyProc.command = args
    applyProc.running = true
  }

  function finishApply(exitCode) {
    root.applying = false
    var parsed = root.parseJson(root.applyStdout)
    if (root.applyStderr !== "")
      console.warn("mim apply:", root.applyStderr.trim())
    if (!parsed) {
      root.statusKind = "error"
      root.statusCode = "generic"
      root.statusArg = ""
      return
    }
    if (parsed.ok !== true) {
      root.statusKind = "error"
      root.statusCode = String(parsed.error || "generic")
      root.statusArg = String(parsed.limit || 32)
      return
    }
    root.statusKind = "applied"
    root.statusCode = ""
    root.statusArg = root.shortPath(String(parsed.png || ""))
    root.skippedText = Array.isArray(parsed.skipped) ? parsed.skipped.join(" ") : ""
  }

  function resetBranding() {
    if (root.busy) return
    previewDebounce.stop()
    root.resetting = true
    root.statusKind = ""
    root.statusCode = ""
    root.statusArg = ""
    root.resetStdout = ""
    root.resetStderr = ""
    resetProc.command = [root.helperPath, "reset"]
    resetProc.running = true
  }

  function finishReset(exitCode) {
    var parsed = root.parseJson(root.resetStdout)
    if (root.resetStderr !== "")
      console.warn("mim reset:", root.resetStderr.trim())
    if (!parsed || parsed.ok !== true) {
      root.resetting = false
      root.statusKind = "error"
      root.statusCode = parsed && parsed.error ? String(parsed.error) : "generic"
      root.statusArg = ""
      return
    }
    // Keep resetting=true while the fields clear, so their change handlers do
    // not schedule a preview or wipe the reset status we set below.
    previewDebounce.stop()
    root.inputText = ""
    root.topLeftText = ""
    root.topRightText = ""
    root.bottomLeftText = ""
    root.bottomRightText = ""
    root.previewInFlight = ""
    root.previewPending = ""
    root.previewHasPending = false
    root.previewPng = ""
    root.previewErrorCode = ""
    root.skippedText = ""
    root.previewBusy = false
    if (previewProc.running) previewProc.running = false
    root.resetting = false
    root.statusKind = "reset"
    root.statusCode = ""
    root.statusArg = ""
    Qt.callLater(function() { if (root.popupOpen) input.forceActiveFocus() })
  }

  // Preview the current draft without applying it. The helper stages the
  // composed ASCII in the runtime dir, then the screensaver reads that file
  // through --input, so the saved screensaver.txt stays untouched.
  function previewScreensaver() {
    if (root.busy || !root.bar) return
    var raw = String(root.inputText || "").trim()
    if (raw === "") {
      root.statusKind = "error"
      root.statusCode = "empty"
      root.statusArg = ""
      return
    }
    previewDebounce.stop()
    root.previewing = true
    root.statusKind = ""
    root.statusCode = ""
    root.statusArg = ""
    root.stageStdout = ""
    root.stageStderr = ""
    var args = [root.helperPath, "stage"]
    root.appendCaptionArgs(args)
    args.push("--", raw)
    stageProc.command = args
    stageProc.running = true
  }

  function finishStage(exitCode) {
    root.previewing = false
    var parsed = root.parseJson(root.stageStdout)
    if (root.stageStderr !== "")
      console.warn("mim stage:", root.stageStderr.trim())
    if (!parsed) {
      root.statusKind = "error"
      root.statusCode = "generic"
      root.statusArg = ""
      return
    }
    if (parsed.ok !== true) {
      root.statusKind = "error"
      root.statusCode = String(parsed.error || "generic")
      root.statusArg = String(parsed.limit || 32)
      return
    }
    var draft = String(parsed.draft || "")
    if (draft === "" || !root.bar) {
      root.statusKind = "error"
      root.statusCode = "generic"
      root.statusArg = ""
      return
    }
    root.close()
    root.bar.run("omarchy-launch-screensaver force --input " + Util.shellQuote(draft))
  }

  // ---- Login / boot logo (Omarchy 4.0+ splash UI) -----------------------
  // The splash UI draws /usr/share/omarchy/default/splash/ui/Logo.qml, which
  // is root-owned. Root executes only the fixed, root-owned helper installed
  // once at /usr/local/libexec/mim-helper (see README). The plugin prepares
  // strictly data-only layout payloads and never sends its own scripts, QML
  // or paths to sudo.
  function requestHelperStatus() {
    root.helperStdout = ""
    root.helperStderr = ""
    helperProc.command = [root.helperPath, "helper-status"]
    helperProc.running = true
  }

  function finishHelperStatus(exitCode) {
    var parsed = root.parseJson(root.helperStdout)
    if (root.helperStderr !== "")
      console.warn("mim helper-status:", root.helperStderr.trim())
    root.helperInstalled = !!(parsed && parsed.ok === true && parsed.installed === true)
  }

  // The install button only copies the pinned, hash-verified shell commands
  // to the clipboard; MIM itself never runs sudo or installs the helper.
  function helperInstallCommand() {
    return [
      "(",
      "  set -euo pipefail",
      "  MIM_COMMIT=" + root.helperCommit,
      "  MIM_SRC=\"$(mktemp -d)\"",
      "  trap 'rm -rf \"$MIM_SRC\"' EXIT",
      "  git clone https://github.com/jimaegirson/omarchy-plugin-mim.git \"$MIM_SRC\"",
      "  git -C \"$MIM_SRC\" checkout --detach \"$MIM_COMMIT\"",
      "  echo \"" + root.helperSha256 + "  $MIM_SRC/helper/mim_helper.py\" | sha256sum -c - &&",
      "  sudo install -d -o root -g root -m 0755 /usr/local/libexec &&",
      "  sudo install -o root -g root -m 0755 \"$MIM_SRC/helper/mim_helper.py\" /usr/local/libexec/mim-helper",
      ")"
    ].join("\n")
  }

  function copyHelperInstall() {
    if (!root.bar) return
    root.statusKind = "helperCopied"
    root.statusCode = ""
    root.statusArg = ""
    root.bar.run("printf %s " + Util.shellQuote(root.helperInstallCommand()) + " | wl-copy")
  }

  function prepareSystemLogo(scope) {
    if (root.busy) return
    if (!root.helperInstalled) {
      root.statusKind = "error"
      root.statusCode = "helper_missing"
      root.statusArg = ""
      return
    }
    if (scope === "reset") {
      root.launchLogoInstaller("reset", "")
      return
    }
    var raw = String(root.inputText || "").trim()
    if (raw === "") {
      root.statusKind = "error"
      root.statusCode = "empty"
      root.statusArg = ""
      return
    }
    previewDebounce.stop()
    root.systemPreparing = true
    root.pendingLogoScope = scope
    root.statusKind = ""
    root.statusCode = ""
    root.statusArg = ""
    root.logoPrepareStdout = ""
    root.logoPrepareStderr = ""
    var args = [root.helperPath, "prepare-logo"]
    root.appendCaptionArgs(args)
    args.push("--", raw)
    prepareLogoProc.command = args
    prepareLogoProc.running = true
  }

  function finishPrepareLogo(exitCode) {
    root.systemPreparing = false
    var parsed = root.parseJson(root.logoPrepareStdout)
    if (root.logoPrepareStderr !== "")
      console.warn("mim prepare-logo:", root.logoPrepareStderr.trim())
    if (!parsed) {
      root.statusKind = "error"
      root.statusCode = "generic"
      root.statusArg = ""
      return
    }
    if (parsed.ok !== true) {
      root.statusKind = "error"
      root.statusCode = String(parsed.error || "generic")
      root.statusArg = String(parsed.limit || 32)
      return
    }
    if (!root.popupOpen) return
    var payload = String(parsed.payload || "")
    var scope = root.pendingLogoScope
    root.pendingLogoScope = ""
    if (payload === "" || scope === "") {
      root.statusKind = "error"
      root.statusCode = "generic"
      root.statusArg = ""
      return
    }
    root.launchLogoInstaller(scope, payload)
  }

  function launchLogoInstaller(scope, payload) {
    if (!root.bar || !root.helperInstalled
        || (scope !== "login" && scope !== "boot" && scope !== "reset")) {
      root.statusKind = "error"
      root.statusCode = "helper_missing"
      root.statusArg = ""
      return
    }
    // Only the fixed root-owned helper is elevated; the plugin supplies data.
    var inner = "sudo /usr/local/libexec/mim-helper --scope " + scope
    if (scope !== "reset") {
      if (!/^[A-Za-z0-9_-]+$/.test(payload)) {
        root.statusKind = "error"
        root.statusCode = "generic"
        root.statusArg = ""
        return
      }
      inner += " --payload " + Util.shellQuote(payload)
    }
    root.pendingLogoScope = ""
    root.close()
    root.bar.run("omarchy-launch-floating-terminal-with-presentation " + Util.shellQuote(inner))
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onPopupOpenChanged: {
    if (popupOpen) {
      root.statusKind = ""
      root.statusCode = ""
      root.statusArg = ""
      root.requestHelperStatus()
      Qt.callLater(function() {
        if (!root.popupOpen) return
        input.forceActiveFocus()
        input.selectAll()
        root.requestPreview()
      })
      focusTimer.restart()
    } else {
      previewDebounce.stop()
      root.previewInFlight = ""
      root.previewPending = ""
      root.previewHasPending = false
      root.previewBusy = false
      if (previewProc.running) previewProc.running = false
    }
  }

  onInputTextChanged: root.markEdited()
  onTopLeftTextChanged: root.markEdited()
  onTopRightTextChanged: root.markEdited()
  onBottomLeftTextChanged: root.markEdited()
  onBottomRightTextChanged: root.markEdited()

  Timer {
    id: previewDebounce
    interval: 140
    repeat: false
    onTriggered: root.requestPreview()
  }

  Timer {
    id: focusTimer
    interval: 80
    repeat: false
    onTriggered: if (root.popupOpen && !input.activeFocus) input.forceActiveFocus()
  }

  Process {
    id: previewProc
    running: false
    onExited: function(exitCode) { root.finishPreview(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.previewStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.previewStderr = text
    }
  }

  Process {
    id: applyProc
    running: false
    onExited: function(exitCode) { root.finishApply(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.applyStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.applyStderr = text
    }
  }

  Process {
    id: stageProc
    running: false
    onExited: function(exitCode) { root.finishStage(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.stageStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.stageStderr = text
    }
  }

  Process {
    id: helperProc
    running: false
    onExited: function(exitCode) { root.finishHelperStatus(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.helperStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.helperStderr = text
    }
  }

  Process {
    id: prepareLogoProc
    running: false
    onExited: function(exitCode) { root.finishPrepareLogo(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.logoPrepareStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.logoPrepareStderr = text
    }
  }

  Process {
    id: resetProc
    running: false
    onExited: function(exitCode) { root.finishReset(exitCode) }
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.resetStdout = text
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.resetStderr = text
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    // Vertical bars are only 28px wide; the full MIM label is too wide there.
    text: root.vertical ? "M" : "MIM"
    tooltipText: strings.t("widget.tooltip")
    active: root.popupOpen
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.close()
      else root.popupOpen = !root.popupOpen
    }
  }

  // KeyboardPanel rather than PopupCard: PopupCard is an xdg-popup, which
  // does not take keyboard focus when it opens from a bar click, so a text
  // field inside it never receives typing. KeyboardPanel is Omarchy's
  // layer-shell card with the focus prime and focusTarget designed for
  // click-opened panels that accept text.
  KeyboardPanel {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    focusTarget: input
    contentWidth: popup.fittedContentWidth(Style.space(460))
    contentHeight: popup.fittedContentHeight(column.implicitHeight, Style.space(700))

    Column {
      id: column
      width: parent.width
      spacing: Style.space(8)

      Keys.onEscapePressed: function(event) {
        root.close()
        event.accepted = true
      }

      Column {
        width: parent.width
        spacing: Style.space(2)

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: strings.t("panel.title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
          elide: Text.ElideRight
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: strings.t("panel.subtitle")
          color: root.dimText
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }
      }

      Row {
        id: inputRow
        width: parent.width
        spacing: Style.space(6)

        TextField {
          id: input
          width: parent.width - pasteButton.width - inputRow.spacing
          enabled: !root.busy
          text: root.inputText
          placeholderText: strings.t("panel.placeholder")
          maximumLength: 32
          selectByMouse: true
          activeFocusOnTab: true
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          font.capitalization: Font.AllUppercase
          onTextEdited: root.inputText = text
          onAccepted: root.apply()
          Keys.onPressed: function(event) {
            if (root.isPasteShortcut(event)) {
              input.paste()
              event.accepted = true
            }
          }
          Keys.onEscapePressed: function(event) {
            root.close()
            event.accepted = true
          }
        }

        Button {
          id: pasteButton
          text: strings.t("panel.action.paste")
          tooltipText: strings.t("panel.tooltip.paste")
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          bordered: true
          focusable: true
          enabled: !root.busy
          opacity: enabled ? 1 : 0.45
          onClicked: {
            input.forceActiveFocus()
            input.paste()
          }
        }
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        text: strings.t("panel.hint")
        color: root.dimText
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }

      Column {
        width: parent.width
        spacing: Style.space(4)

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: strings.t("panel.bonus.title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        Row {
          width: parent.width
          spacing: Style.space(8)

          CaptionField {
            width: (parent.width - Style.space(8)) / 2
            label: strings.t("panel.bonus.topLeft")
            placeholder: strings.t("panel.bonus.topLeftPlaceholder")
            value: root.topLeftText
            onEdited: function(text) { root.topLeftText = text }
          }

          CaptionField {
            width: (parent.width - Style.space(8)) / 2
            label: strings.t("panel.bonus.topRight")
            placeholder: strings.t("panel.bonus.topRightPlaceholder")
            value: root.topRightText
            onEdited: function(text) { root.topRightText = text }
          }
        }

        Row {
          width: parent.width
          spacing: Style.space(8)

          CaptionField {
            width: (parent.width - Style.space(8)) / 2
            label: strings.t("panel.bonus.bottomLeft")
            placeholder: strings.t("panel.bonus.bottomLeftPlaceholder")
            value: root.bottomLeftText
            onEdited: function(text) { root.bottomLeftText = text }
          }

          CaptionField {
            width: (parent.width - Style.space(8)) / 2
            label: strings.t("panel.bonus.bottomRight")
            placeholder: strings.t("panel.bonus.bottomRightPlaceholder")
            value: root.bottomRightText
            onEdited: function(text) { root.bottomRightText = text }
          }
        }
      }

      BorderSurface {
        id: previewFrame
        width: parent.width
        height: Style.space(168)
        radius: Style.cornerRadius
        color: Style.controlFill(false, false, Commons.Color.popups.text, Commons.Color.accent)
        borderSpec: Border.controlSpec("normal", Commons.Color.popups.text, Commons.Color.accent)

        Image {
          anchors.fill: parent
          anchors.margins: Style.space(10)
          visible: root.hasPreview
          source: root.hasPreview
            ? "file://" + root.previewPng + "?v=" + root.previewRevision
            : ""
          cache: false
          asynchronous: false
          smooth: true
          mipmap: true
          fillMode: Image.PreserveAspectFit
          horizontalAlignment: Image.AlignHCenter
          verticalAlignment: Image.AlignVCenter
        }

        Text {
          textFormat: Text.PlainText
          anchors.fill: parent
          anchors.margins: Style.space(16)
          visible: !root.hasPreview && root.previewErrorText === ""
          text: strings.t("panel.previewEmpty")
          color: root.dimText
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
          wrapMode: Text.WordWrap
        }

        Text {
          textFormat: Text.PlainText
          anchors.fill: parent
          anchors.margins: Style.space(16)
          visible: !root.hasPreview && root.previewErrorText !== ""
          text: root.previewErrorText
          color: Commons.Color.urgent
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
          wrapMode: Text.WordWrap
        }
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        visible: root.skippedText !== ""
        text: strings.t("panel.status.skipped").arg(root.skippedText)
        color: Commons.Color.warning
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }

      Row {
        spacing: Style.space(8)

        Button {
          id: applyButton
          text: root.applying ? strings.t("panel.action.applying") : strings.t("panel.action.apply")
          tooltipText: strings.t("panel.tooltip.apply")
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          background: Style.normalFillFor(Commons.Color.popups.text, Commons.Color.accent)
          bordered: true
          focusable: true
          enabled: !root.busy && String(root.inputText || "").trim() !== ""
          opacity: enabled ? 1 : 0.45
          onClicked: root.apply()
        }

        Button {
          id: previewButton
          text: strings.t("panel.action.preview")
          tooltipText: strings.t("panel.tooltip.preview")
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          bordered: true
          focusable: true
          enabled: !root.busy && String(root.inputText || "").trim() !== ""
          opacity: enabled ? 1 : 0.45
          onClicked: root.previewScreensaver()
        }

        Button {
          id: resetButton
          text: strings.t("panel.action.reset")
          tooltipText: strings.t("panel.tooltip.reset")
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          bordered: true
          focusable: true
          enabled: !root.busy
          opacity: enabled ? 1 : 0.45
          onClicked: root.resetBranding()
        }
      }

      Column {
        width: parent.width
        spacing: Style.space(4)

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: strings.t("panel.system.title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        Row {
          spacing: Style.space(8)

          Button {
            id: loginLogoButton
            text: strings.t("panel.system.login")
            tooltipText: strings.t("panel.tooltip.login")
            foreground: Commons.Color.popups.text
            accent: Commons.Color.accent
            bordered: true
            focusable: true
            enabled: !root.busy && root.helperInstalled && String(root.inputText || "").trim() !== ""
            opacity: enabled ? 1 : 0.45
            onClicked: root.prepareSystemLogo("login")
          }

          Button {
            id: bootLogoButton
            text: strings.t("panel.system.boot")
            tooltipText: strings.t("panel.tooltip.boot")
            foreground: Commons.Color.popups.text
            accent: Commons.Color.accent
            bordered: true
            focusable: true
            enabled: !root.busy && root.helperInstalled && String(root.inputText || "").trim() !== ""
            opacity: enabled ? 1 : 0.45
            onClicked: root.prepareSystemLogo("boot")
          }

          Button {
            id: terminalLogoButton
            text: strings.t("panel.system.terminal")
            tooltipText: strings.t("panel.tooltip.terminal")
            foreground: Commons.Color.popups.text
            accent: Commons.Color.accent
            bordered: true
            focusable: true
            enabled: !root.busy && root.helperInstalled && String(root.inputText || "").trim() !== ""
            opacity: enabled ? 1 : 0.45
            onClicked: root.prepareSystemLogo("terminal")
          }

          Button {
            id: stockLogoButton
            text: strings.t("panel.system.reset")
            tooltipText: strings.t("panel.tooltip.stock")
            foreground: Commons.Color.popups.text
            accent: Commons.Color.accent
            bordered: true
            focusable: true
            enabled: !root.busy && root.helperInstalled
            opacity: enabled ? 1 : 0.45
            onClicked: root.prepareSystemLogo("reset")
          }
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          text: strings.t("panel.system.hint")
          color: root.dimText
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          visible: !root.helperInstalled
          text: strings.t("panel.system.helperMissing")
          color: Commons.Color.warning
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }

        Button {
          id: installHelperButton
          visible: !root.helperInstalled
          text: strings.t("panel.system.installHelper")
          tooltipText: strings.t("panel.tooltip.installHelper")
          foreground: Commons.Color.popups.text
          accent: Commons.Color.accent
          bordered: true
          focusable: true
          enabled: !root.busy
          opacity: enabled ? 1 : 0.45
          onClicked: root.copyHelperInstall()
        }
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        visible: root.statusText !== ""
        text: root.statusText
        color: root.statusColor
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
      }
    }
  }
}
