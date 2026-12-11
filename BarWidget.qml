import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui

Ui.BarWidget {
    id: root
    moduleName: "santhoshdodo2721.omadialbox"
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight

    Commons.Translations {
        id: strings
        directory: Qt.resolvedUrl("i18n")
    }

    Ui.WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: "⚙"
        horizontalMargin: 4
        tooltipText: strings.t("open")
        onPressed: function(mouseButton) {
            if (mouseButton !== Qt.LeftButton || !root.bar) return
            // The shell injects a capability facade whose run method is dynamic.
            // qmllint disable missing-property
            root.bar.run("OmaDialbox || omarchy-notification-send 'OmaDialbox' 'Install the desktop app with: npm install -g omadialbox'")
            // qmllint enable missing-property
        }
    }
}
