var old_msg = self.onmessage;

self.onmessage = function(e) {
    if (e.data.cmd == "py") {
        var code = allocateUTF8(e.data.payload);
        _PyRun_SimpleString(code);
        _free(code);   // a picture is megabytes
    } else {
        old_msg(e);
    }
}

function vialgluejs_write_device(data) {
    var buf = [];
    for (var i = 0; i < 32; ++i) {
        buf.push(getValue(data + i, "i8"));
    }
    postMessage({cmd: "write_device", data: buf});
}

function vialgluejs_unlock_start(data, size, width, height) {
    var buf = []
    for (var i = 0; i < size; ++i) {
        buf.push(getValue(data + i, "i8"));
    }
    postMessage({cmd: "unlock_start", data: buf, width: width, height: height});
}

var window = {};

// Qt implements QDesktopServices.openUrl() as window.open() in the calling thread, which is this
// worker; forward it to the page, which opens the URL in a new tab.
window.open = function(url) {
    postMessage({cmd: "open_url", url: url});
};
