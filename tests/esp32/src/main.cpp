// Compilation/linking smoke test only. Not production firmware.
#include <Arduino.h>
#include <ELink.hpp>

namespace {
elink::Config makeConfig() {
    elink::Config cfg;
    cfg.id = "CompileTest";
    return cfg;
}

elink::ELink elinkNode(makeConfig());
}

void setup() {
    // Exercise the public API without requiring Wi-Fi credentials.
    // If accidentally uploaded, do not keep network sockets running.
    elinkNode.add_connection("SmokePeer");
    if (elinkNode.start()) {
        elinkNode.poll();
    }
    elinkNode.stop();
}

void loop() {
    delay(1000);
}
