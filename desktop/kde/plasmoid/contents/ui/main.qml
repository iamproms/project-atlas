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
            if (data.command !== "view" || result.error || root.warning === "Atlas helper unavailable. Start it and sync.") root.warning = result.error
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
        onTriggered: root.send({command: root.expanded && !root.view.busy && !root.view.needsLogin ? "sync" : "view"})
    }
    compactRepresentation: Controls.ToolButton {
        icon.name: "view-calendar-tasks"
        Accessible.name: "Open Atlas"
        onClicked: root.expanded = !root.expanded
    }
    component IconAction: Controls.ToolButton {
        display: Controls.AbstractButton.IconOnly
        Controls.ToolTip.text: text
        Controls.ToolTip.visible: hovered
        Controls.ToolTip.delay: 450
        icon.width: 18
        icon.height: 18
    }

    fullRepresentation: Item {
        id: panel
        Layout.minimumWidth: Kirigami.Units.gridUnit * 17
        Layout.minimumHeight: Kirigami.Units.gridUnit * 15
        Layout.preferredWidth: Kirigami.Units.gridUnit * 22
        Layout.preferredHeight: Kirigami.Units.gridUnit * 28
        readonly property int inset: width < 350 ? 12 : 18
        readonly property color accent: Kirigami.Theme.highlightColor
        readonly property bool compact: height < 420
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: panel.inset
            anchors.bottomMargin: 6
            spacing: panel.compact ? 4 : 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Controls.Label {
                        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.38
                        font.weight: Font.DemiBold
                        text: root.expense ? "New transaction" : "Today"
                    }
                    Controls.Label {
                        visible: !root.expense
                        opacity: 0.72
                        text: root.view.day ? Qt.formatDate(new Date(root.view.day + "T12:00:00"),
                              panel.width < 360 ? "ddd, d MMM" : "dddd, d MMMM") : ""
                    }
                }
                Item { Layout.fillWidth: true }
                IconAction {
                    icon.name: root.privateMode ? "view-visible" : "view-hidden"
                    text: root.privateMode ? "Show details" : "Hide details"
                    visible: !root.expense
                    onClicked: root.privateMode = !root.privateMode
                }
                Controls.Button {
                    icon.name: root.expense ? "dialog-cancel" : "list-add"
                    text: root.expense ? "Cancel" : "Add"
                    enabled: !root.waiting && !root.privateMode
                    onClicked: { root.expense = !root.expense; root.warning = "" }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: panel.compact ? 2 : 8
                visible: !root.expense && !root.privateMode
                Controls.Label {
                    Layout.fillWidth: true
                    text: root.view.cached ? (root.view.completed + " of " + root.view.items.length + " done") : "Routine"
                    font.weight: Font.DemiBold
                }
                Controls.Label {
                    text: (root.view.spending || "—") + " spent"
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    Layout.maximumWidth: panel.width * 0.55
                    Controls.ToolTip.visible: hover.hovered
                    Controls.ToolTip.text: root.view.spending + " · " + root.view.count + " purchases"
                    HoverHandler { id: hover }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 3
                visible: !root.expense && !root.privateMode && root.view.items.length > 0
                Repeater {
                    model: root.view.items.length
                    Rectangle {
                        required property int index
                        Layout.fillWidth: true
                        implicitHeight: 5
                        radius: 2
                        color: index < root.view.completed ? panel.accent : Kirigami.Theme.textColor
                        opacity: index < root.view.completed ? 1 : 0.16
                    }
                }
            }
            Controls.ScrollView {
                id: scroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: scroll.availableWidth
                    spacing: 0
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
                            spacing: 0
                            Controls.Label {
                                Layout.topMargin: panel.compact ? 6 : 12
                                Layout.bottomMargin: 2
                                visible: index === 0 || root.view.items[index-1]?.schedule.section !== modelData.schedule.section
                                text: modelData.schedule.section
                                font.capitalization: Font.Capitalize
                                font.weight: Font.DemiBold
                                opacity: 0.8
                            }
                            Controls.CheckBox {
                                id: task
                                Layout.fillWidth: true
                                Layout.minimumHeight: panel.compact ? 30 : 36
                                text: modelData.schedule.name
                                hoverEnabled: true
                                background: Rectangle {
                                    radius: 6
                                    color: task.visualFocus ? panel.accent : Kirigami.Theme.textColor
                                    opacity: task.visualFocus ? 0.22 : task.hovered ? 0.08 : 0
                                }
                                indicator: Rectangle {
                                    x: 3
                                    y: Math.round((task.height - height) / 2)
                                    implicitWidth: 18
                                    implicitHeight: 18
                                    radius: 5
                                    color: task.checked ? panel.accent : "transparent"
                                    border.color: task.checked ? panel.accent : Kirigami.Theme.textColor
                                    opacity: task.checked || task.hovered ? 1 : 0.55
                                    Kirigami.Icon {
                                        anchors.centerIn: parent
                                        width: 14
                                        height: 14
                                        visible: task.checked
                                        source: "checkmark"
                                        isMask: true
                                        color: Kirigami.Theme.highlightedTextColor
                                    }
                                }
                                contentItem: RowLayout {
                                    spacing: 8
                                    Item { implicitWidth: 21 }
                                    Controls.Label {
                                        Layout.fillWidth: true
                                        text: task.text
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        opacity: task.checked ? 0.74 : 1
                                    }
                                    Controls.Label {
                                        Layout.rightMargin: 6
                                        text: modelData.state === "missed" ? "Missed" : (modelData.schedule.due || "")
                                        opacity: 0.72
                                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                                    }
                                }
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
                            spacing: 8
                            id: form
                            readonly property string kind: ["expense", "income", "transfer"][typePicker.currentIndex] || "expense"
                            readonly property bool transfer: kind === "transfer"
                            readonly property var preferred: (transfer ? root.view.transferDefaults :
                                kind === "income" ? root.view.incomeDefaults : root.view.defaults) || ["", ""]
                            Controls.ComboBox {
                                id: typePicker
                                Layout.fillWidth: true
                                visible: !!root.view.incomeCategories?.length
                                model: ["Expense", "Income", "Transfer"]
                                onActivated: {
                                    category.selected = form.preferred[0] || category.model[0]
                                    customCategory.text = ""
                                    account.chosen = form.preferred[1]
                                }
                            }
                            Controls.Label { text: "Amount in naira" }
                            Controls.TextField {
                                id: amount
                                font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.4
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
                            Controls.Label { visible: !form.transfer; text: "Category" }
                            Controls.ComboBox {
                                id: category
                                visible: !form.transfer
                                Layout.fillWidth: true
                                property string selected: root.view.defaults[0]
                                readonly property string value: selected || customCategory.text.trim()
                                model: (form.kind === "income" ? root.view.incomeCategories : (root.view.categories || ["Food"])).concat(["+ Add category"])
                                currentIndex: selected ? Math.max(0, model.indexOf(selected)) : count - 1
                                onActivated: index => {
                                    selected = index === count - 1 ? "" : model[index]
                                    if (!selected) customCategory.forceActiveFocus()
                                }
                            }
                            Controls.TextField {
                                id: customCategory
                                visible: !form.transfer && !category.selected
                                Layout.fillWidth: true
                                maximumLength: 50
                                placeholderText: "New category"
                            }
                            Controls.Label { text: form.transfer ? "From" : form.kind === "income" ? "Receive in" : "Pay with" }
                            Controls.ComboBox {
                                id: account
                                Layout.fillWidth: true
                                textRole: "name"
                                valueRole: "id"
                                model: root.view.accounts
                                property string chosen: form.preferred[1]
                                currentIndex: Math.max(0, model.findIndex(a => a.id === chosen))
                                onActivated: chosen = currentValue
                            }
                            Controls.Label { visible: form.transfer; text: "To" }
                            Controls.ComboBox {
                                id: destination
                                visible: form.transfer
                                Layout.fillWidth: true
                                textRole: "name"
                                valueRole: "id"
                                property string chosen: root.view.transferDefaults?.[0] || ""
                                model: root.view.accounts.filter(a => a.id !== account.currentValue)
                                currentIndex: model.findIndex(a => a.id === chosen)
                                displayText: currentIndex >= 0 ? currentText : count ? "Choose destination" : "Add another account in Finance"
                                onActivated: chosen = currentValue
                            }
                            Controls.TextField {
                                id: fee
                                visible: form.transfer
                                Layout.fillWidth: true
                                maximumLength: 20
                                placeholderText: "Transfer fee (₦, optional)"
                            }
                            Controls.Label {
                                visible: !account.count
                                text: "Add an account in Finance, then sync."
                                wrapMode: Text.Wrap
                                Layout.fillWidth: true
                            }
                            Controls.Button {
                                Layout.fillWidth: true
                                Layout.topMargin: 6
                                highlighted: true
                                text: "Save " + form.kind
                                enabled: !root.waiting && !!account.currentValue && !!amount.text && (form.transfer ? !!destination.currentValue : !!category.value)
                                onClicked: root.send({command:"expense", amount:amount.text, category:category.value,
                                    kind:form.kind, destination:destination.currentValue, fee:fee.text,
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
            Kirigami.Separator { Layout.fillWidth: true }
            RowLayout {
                spacing: 7
                Rectangle {
                    implicitWidth: 7
                    implicitHeight: 7
                    radius: 4
                    color: root.view.pending || root.warning ? Kirigami.Theme.neutralTextColor
                           : root.view.status === "Up to date" ? Kirigami.Theme.positiveTextColor : panel.accent
                }
                Controls.Label {
                    Layout.fillWidth: true
                    opacity: 0.8
                    wrapMode: Text.Wrap
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    text: (root.view.pending ? root.view.pending + " pending · " : "") + (root.view.status || "Connecting")
                }
                Controls.Button {
                    visible: !!root.view.needsLogin
                    text: "Sign in"
                    icon.name: "internet-web-browser"
                    enabled: !root.waiting && !root.view.busy
                    onClicked: root.send({command:"login"})
                }
                IconAction {
                    text: "Sync now"
                    icon.name: "view-refresh"
                    enabled: !root.waiting && !root.view.busy
                    onClicked: root.send({command:"sync"})
                }
            }
        }
    }
}
