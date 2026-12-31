import org.kde.plasma.core as PlasmaCore
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.plasma.plasmoid
import org.kde.kirigami as Kirigami
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root
    preferredRepresentation: Plasmoid.formFactor === PlasmaCore.Types.Horizontal || Plasmoid.formFactor === PlasmaCore.Types.Vertical
                             ? compactRepresentation : fullRepresentation
    property var view: ({items: [], accounts: [], defaults: ["Food", ""], problems: []})
    property string warning: ""
    property var reply: null
    readonly property bool waiting: reply !== null
    property bool expense: false
    property bool privateMode: false

    property DBus.dbusMessage request: ({
        service: "org.atlas.Capture", path: "/Capture",
        iface: "org.atlas.Capture", member: "Capture"
    })

    function send(data) {
        if (waiting) return
        request.arguments = [JSON.stringify(data)]
        reply = DBus.SessionBus.asyncCall(request)
        function finish() {
            const response = root.reply
            root.reply = null
            if (!response || response.isError) {
                root.warning = "Atlas helper unavailable. Start it and sync."
                return
            }
            const result = JSON.parse(response.value)
            root.view = result
            if (data.command !== "view" || result.error) root.warning = result.error
            if (data.command === "expense" && !root.warning) root.expense = false
        }
        if (reply.isFinished) finish()
        else reply.finished.connect(finish)
    }

    Component.onCompleted: send({command: "sync"})
    onExpandedChanged: if (root.expanded) send({command: "sync"})
    Timer {
        running: root.visible
        repeat: true
        interval: root.view.busy ? 1000 : 60000
        onTriggered: root.send({command: "view"})
    }
    compactRepresentation: Controls.ToolButton {
        icon.name: "view-calendar-tasks"
        Accessible.name: "Open Atlas"
        onClicked: root.expanded = !root.expanded
    }
    fullRepresentation: ColumnLayout {
        id: panel
        Layout.minimumWidth: Kirigami.Units.gridUnit * 16
        Layout.minimumHeight: Kirigami.Units.gridUnit * 14
        Layout.preferredWidth: Kirigami.Units.gridUnit * 21
        Layout.preferredHeight: Kirigami.Units.gridUnit * 25
        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true
            Kirigami.Heading {
                level: 3
                text: root.expense ? "New expense" : "Atlas"
                Layout.fillWidth: true
            }
            Controls.ToolButton {
                text: root.privateMode ? "Show" : "Hide"
                onClicked: { root.privateMode = !root.privateMode; root.expense = false }
            }
            Controls.Button {
                text: root.expense ? "Cancel" : "+ Expense"
                enabled: !root.waiting && !root.privateMode
                onClicked: { root.expense = !root.expense; root.warning = "" }
            }
        }
        Controls.Label {
            visible: !root.expense
            text: (root.view.day || "") + "   ·   " + (root.view.completed || 0) + "/" + root.view.items.length + " done"
        }
        Controls.Label {
            visible: !root.expense && !root.privateMode
            text: (root.view.spending || "—") + "   ·   " + (root.view.count || 0) + " purchases today"
        }
        Kirigami.Separator { Layout.fillWidth: true }
        Controls.ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: parent.width
                Controls.Label {
                    visible: root.privateMode || (!root.expense && !root.view.items.length)
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: root.privateMode ? "Details hidden" : root.view.cached
                          ? "Nothing scheduled today." : "Today's schedule is not cached. Sync when connected."
                }
                Repeater {
                    model: root.expense || root.privateMode ? [] : root.view.items
                    delegate: ColumnLayout {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        Controls.Label {
                            visible: index === 0 || root.view.items[index-1]?.schedule.section !== modelData.schedule.section
                            text: modelData.schedule.section
                            font.capitalization: Font.Capitalize
                            font.bold: true
                        }
                        Controls.CheckBox {
                            Layout.fillWidth: true
                            text: (modelData.schedule.due ? modelData.schedule.due + "   " : "")
                                  + modelData.schedule.name + (modelData.state === "missed" ? " (missed)" : "")
                            checked: modelData.state === "completed"
                            enabled: !root.waiting
                            onClicked: root.send({command: "change", id: modelData.schedule.item_id,
                                day: root.view.day, revision: modelData.revision,
                                state: checked ? "completed" : "unrecorded"})
                        }
                    }
                }
                Loader {
                    active: root.expense
                    Layout.fillWidth: true
                    sourceComponent: ColumnLayout {
                        Controls.TextField {
                            id: amount
                            placeholderText: "Amount (₦)"
                            Layout.fillWidth: true
                            maximumLength: 20
                            Component.onCompleted: forceActiveFocus()
                        }
                        Controls.TextField {
                            id: description
                            Layout.fillWidth: true
                            maximumLength: 255
                            placeholderText: "Description (optional)"
                        }
                        Controls.TextField {
                            id: category
                            Layout.fillWidth: true
                            maximumLength: 50
                            text: root.view.defaults[0]
                            placeholderText: "Category"
                        }
                        Controls.ComboBox {
                            id: account
                            Layout.fillWidth: true
                            textRole: "name"
                            valueRole: "id"
                            model: root.view.accounts
                            Component.onCompleted: currentIndex = Math.max(0, indexOfValue(root.view.defaults[1]))
                        }
                        Controls.Label {
                            visible: !account.count
                            text: "Add an account in Finance, then sync."
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Controls.Button {
                            text: "Save expense"
                            enabled: !root.waiting && !!account.currentValue && !!amount.text && !!category.text
                            onClicked: root.send({command:"expense", amount:amount.text, category:category.text,
                                description:description.text, account:account.currentValue})
                        }
                    }
                }
                Repeater {
                    model: root.privateMode ? [] : root.view.problems
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Controls.Label {
                            text: modelData.label
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                        }
                        RowLayout {
                            Controls.Button {
                                text: modelData.conflict ? "Keep server" : "Retry"
                                onClicked: root.send({command:modelData.conflict ? "server" : "retry", operation:modelData.id})
                            }
                            Controls.Button {
                                visible: modelData.conflict
                                text: "Use device"
                                onClicked: root.send({command:"device", operation:modelData.id})
                            }
                        }
                    }
                }
            }
        }
        Controls.Label {
            visible: !!root.warning
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: root.warning
        }
        RowLayout {
            Controls.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: (root.view.pending ? root.view.pending + " pending · " : "") + (root.view.status || "Connecting")
            }
            Controls.Button {
                text: "Sync"
                enabled: !root.waiting && !root.view.busy
                onClicked: root.send({command:"sync"})
            }
        }
    }
}
