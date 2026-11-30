import QtQuick

Item {
  width: 10; height: 10
  Component.onCompleted: {
    var x = new XMLHttpRequest()
    x.open("GET", "file:///path/to/globefy/assets/dem025.bin", false)
    x.responseType = "arraybuffer"
    x.onload = function() { console.log("PROBE load status=" + x.status + " bytes=" + (x.response ? x.response.byteLength : -1)) ; Qt.quit() }
    x.onerror = function() { console.log("PROBE error") ; Qt.quit() }
    x.send()
    console.log("PROBE after send status=" + x.status + " bytes=" + (x.response ? x.response.byteLength : -1))
    Qt.quit()
  }
}
