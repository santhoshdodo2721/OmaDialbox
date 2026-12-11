"""Original built-in palettes and a shared native SDDM greeter layout."""

PALETTES = {
    "omadialbox-midnight": ("Midnight", "#11182a", "#242f47", "#edf3ff", "#a8c6ff"),
    "omadialbox-forest": ("Forest", "#0e211b", "#203b30", "#f0faed", "#a9dfb3"),
    "omadialbox-ember": ("Ember", "#2a1718", "#452725", "#fff1e5", "#ffc19e"),
    "omadialbox-paper": ("Paper", "#e8dfcf", "#fff8ed", "#312922", "#795138"),
    "omadialbox-arctic": ("Arctic", "#dce7ef", "#f7fafc", "#203349", "#215a94"),
    "omadialbox-slate": ("Slate", "#202734", "#303c4d", "#f0f5ff", "#93bcff"),
    "omadialbox-plum": ("Plum", "#271d30", "#3b2d48", "#fcf2ff", "#d7b2ef"),
    "omadialbox-high-contrast": ("High contrast", "#000000", "#101010", "#ffffff", "#ffe568"),
}
LOCK_PRESETS = {
    "Midnight": ("#242f47", "#edf3ff", 88),
    "Forest": ("#203b30", "#f0faed", 88),
    "Ember": ("#452725", "#fff1e5", 88),
    "Paper": ("#fff8ed", "#312922", 96),
    "Obsidian": ("#101113", "#ffffff", 75),
    "Arctic": ("#f7fafc", "#203349", 98),
    "Slate": ("#303c4d", "#f0f5ff", 94),
    "Plum": ("#3b2d48", "#fcf2ff", 94),
    "High contrast": ("#000000", "#ffffff", 100),
}

MAIN_QML = """
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    width: 1280
    height: 720
    color: "@BACKGROUND@"
    function signIn() {
        if (user.text.trim().length && session.currentIndex >= 0) {
            message.text = ""
            sddm.login(user.text, secret.text, session.currentIndex)
        }
    }
    Connections {
        target: sddm
        function onLoginFailed() {
            secret.clear()
            message.text = qsTr("Sign-in failed. Try again.")
            secret.forceActiveFocus()
        }
    }
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(430, parent.width - 32)
        height: form.implicitHeight + 56
        color: "@PANEL@"
        radius: 12
        border.color: "@ACCENT@"
        ColumnLayout {
            id: form
            anchors.fill: parent
            anchors.margins: 28
            spacing: 12
            Text {
                text: qsTr("Sign in")
                color: "@INK@"
                font.pixelSize: 26
                font.bold: true
            }
            TextField {
                id: user
                Layout.fillWidth: true
                text: userModel.lastUser
                placeholderText: qsTr("Username")
                onAccepted: secret.forceActiveFocus()
            }
            TextField {
                id: secret
                Layout.fillWidth: true
                echoMode: TextInput.Password
                placeholderText: qsTr("Password")
                onAccepted: root.signIn()
                Component.onCompleted: (user.text.length ? secret : user).forceActiveFocus()
            }
            ComboBox {
                id: session
                Layout.fillWidth: true
                model: sessionModel
                textRole: "name"
                currentIndex: Math.max(0, sessionModel.lastIndex)
            }
            Text {
                id: message
                color: "@INK@"
                visible: text.length > 0
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            Button {
                Layout.fillWidth: true
                text: qsTr("Sign in")
                enabled: user.text.trim().length > 0 && session.currentIndex >= 0
                onClicked: root.signIn()
            }
        }
    }
}
"""


def bundled_themes():
    result = {}
    for ident, (name, background, panel, ink, accent) in PALETTES.items():
        qml = MAIN_QML
        for key, value in zip(("BACKGROUND", "PANEL", "INK", "ACCENT"), (background, panel, ink, accent)):
            qml = qml.replace(f"@{key}@", value)
        result[ident] = {
            "Main.qml": qml,
            "metadata.desktop": (
                "[SddmGreeterTheme]\n"
                f"Name=OmaDialbox {name}\nType=sddm-theme\nVersion=1.0\nTheme-Id={ident}\n"
                "MainScript=Main.qml\nTheme-API=2.0\nQtVersion=6\n"
            ),
        }
    return result
