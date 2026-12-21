import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Reads the state file vitals' collector writes; runs nothing itself.
BarWidget {
  id: root
  moduleName: "zyaire.status"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property string statePath: (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/vitals/state.json"
  // The collector writes every 2 to 15 s; older than this, its state no longer describes the machine.
  readonly property int staleAfter: 60

  property var rows: []
  property string overall: "unknown"
  property real written: 0
  property real now: Date.now() / 1000
  property bool popupOpen: false
  readonly property bool stale: now - written > staleAfter
  readonly property string shownState: stale ? "unknown" : overall
  readonly property var shownRows: rows.filter(function(r) { return r.level !== "hidden" || r.state === "fail" || r.state === "warn" })
  readonly property int hiddenCount: rows.length - shownRows.length

  // The shape `omarchy-shell shell toggle zyaire.status` looks for: open, close and opened on the widget's root.
  readonly property bool opened: popupOpen
  function open() { popupOpen = true }
  function close() { popupOpen = false }

  function colorFor(s) {
    if (s === "fail") return Commons.Color.urgent
    if (s === "warn") return Commons.Color.warning
    if (s === "ok") return Commons.Color.popups.text
    return Commons.Color.muted
  }

  function valueText(r) {
    if (r.value === null || r.value === undefined) return ""
    var n = Commons.I18n.formatNumber(r.value)
    return (r.unit === "%" || r.unit === "°C") ? n + r.unit : (r.unit ? n + " " + r.unit : n)
  }

  function groupsOf(list) {
    var out = [], byName = {}
    for (var i = 0; i < list.length; i++) {
      var g = list[i].group
      if (!(g in byName)) { byName[g] = { name: g, rows: [] }; out.push(byName[g]) }
      byName[g].rows.push(list[i])
    }
    return out
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  FileView {
    id: stateFile
    path: root.statePath
    watchChanges: true
    preload: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try {
        var s = JSON.parse(text())
        // Bounded: a malformed or hostile file must not flood the card.
        root.rows = Array.isArray(s.rows) ? s.rows.slice(0, 300) : []
        root.overall = String(s.overall || "unknown")
        root.written = Number(s.written) || 0
      } catch (e) {
        root.overall = "unknown"
      }
    }
  }

  // The collector replaces the file by rename, which a watch on the old file can miss; this also ages the state.
  Timer {
    interval: root.popupOpen ? 1000 : 5000
    running: true
    repeat: true
    onTriggered: {
      root.now = Date.now() / 1000
      stateFile.reload()
      if (root.popupOpen) watching.setText(String(Math.round(root.now)))
    }
  }

  // Its fresh timestamp tells the collector the card is open, so fast checks run every 2 s instead of 15.
  FileView {
    id: watching
    path: root.statePath.replace(/state\.json$/, "watching")
    printErrors: false
  }

  onPopupOpenChanged: if (popupOpen) watching.setText(String(Math.round(Date.now() / 1000)))

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{F05F6}"
    foreground: root.shownState === "ok" ? (root.bar ? root.bar.barForeground : Commons.Color.foreground) : root.colorFor(root.shownState)
    tooltipText: strings.t("tooltip").arg(strings.t("state." + root.shownState))
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  component Plain: Text {
    textFormat: Text.PlainText
    color: Commons.Color.popups.text
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }

  // A line through the row's recent values, scaled to its own range.
  component Spark: Canvas {
    property var values: []
    property color stroke: Commons.Color.popups.text
    width: Style.space(48)
    height: Style.space(14)
    visible: values.length > 1
    onValuesChanged: requestPaint()
    onPaint: {
      var ctx = getContext("2d")
      ctx.reset()
      if (values.length < 2) return
      var lo = Math.min.apply(null, values), hi = Math.max.apply(null, values)
      var span = hi - lo || 1
      ctx.strokeStyle = stroke
      ctx.globalAlpha = 0.6
      ctx.lineWidth = 1
      ctx.beginPath()
      for (var i = 0; i < values.length; i++) {
        var x = i * (width - 1) / (values.length - 1)
        var y = height - 1 - (values[i] - lo) * (height - 2) / span
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
      }
      ctx.stroke()
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(460))
    contentHeight: popup.fittedContentHeight(column.implicitHeight, Style.space(640))

    Flickable {
      anchors.fill: parent
      contentHeight: column.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds

      Column {
        id: column
        width: parent.width
        spacing: Style.space(4)

        Row {
          spacing: Style.space(8)
          Plain {
            text: "\u{F05F6}"
            color: root.colorFor(root.shownState)
            font.pixelSize: Style.font.subtitle
          }
          Plain {
            text: strings.t("title") + ": " + strings.t("state." + root.shownState)
            font.pixelSize: Style.font.subtitle
            font.bold: true
          }
        }

        Plain {
          width: parent.width
          wrapMode: Text.Wrap
          text: root.stale ? strings.t("stale")
                : strings.t("updated").arg(new Date(root.written * 1000).toLocaleTimeString(Qt.locale(Commons.I18n.formatLocale), Locale.ShortFormat))
          color: root.stale ? Commons.Color.warning : Commons.Color.muted
          font.pixelSize: Style.font.caption
        }

        Repeater {
          model: root.groupsOf(root.shownRows)

          Column {
            required property var modelData
            width: column.width
            spacing: Style.space(2)
            topPadding: Style.space(6)

            Plain {
              text: modelData.name
              font.bold: true
              font.pixelSize: Style.font.bodySmall
              color: Commons.Color.muted
            }

            Repeater {
              model: modelData.rows

              Row {
                required property var modelData
                width: column.width
                spacing: Style.space(8)

                Plain {
                  text: "●"
                  color: root.colorFor(modelData.state)
                  font.pixelSize: Style.font.bodySmall
                  anchors.verticalCenter: parent.verticalCenter
                }
                Plain {
                  width: Style.space(150)
                  text: String(modelData.label).slice(0, 80)
                  elide: Text.ElideRight
                  anchors.verticalCenter: parent.verticalCenter
                }
                Plain {
                  width: Style.space(48)
                  horizontalAlignment: Text.AlignRight
                  text: root.valueText(modelData)
                  anchors.verticalCenter: parent.verticalCenter
                }
                Item {
                  width: Style.space(48)
                  height: Style.space(14)
                  anchors.verticalCenter: parent.verticalCenter
                  Spark {
                    values: (modelData.history || []).slice(-60)
                    stroke: root.colorFor(modelData.state)
                  }
                }
                Plain {
                  width: column.width - Style.space(150 + 48 + 48 + 16) - Style.space(8) * 4
                  text: String(modelData.detail || "").slice(0, 160)
                  elide: Text.ElideRight
                  color: Commons.Color.muted
                  font.pixelSize: Style.font.bodySmall
                  anchors.verticalCenter: parent.verticalCenter
                }
              }
            }
          }
        }

        Plain {
          topPadding: Style.space(6)
          visible: root.hiddenCount > 0
          text: strings.tn("hiddenRows", root.hiddenCount).arg(Commons.I18n.formatNumber(root.hiddenCount))
          color: Commons.Color.muted
          font.pixelSize: Style.font.caption
        }
      }
    }
  }
}
