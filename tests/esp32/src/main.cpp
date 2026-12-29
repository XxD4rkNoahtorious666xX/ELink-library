// Compile/link test only. Not for production flashing.
#include <Arduino.h>
#include <ELink.hpp>
namespace {
elink::Config makeConfig(){
    elink::Config c;c.id="CompileTest";return c;
}
elink::ELink elinkNode(makeConfig());
}
void setup(){
    elinkNode.add_connection("SmokePeer");
    if(elinkNode.start()){
        const char payload[]={0, 'A', 0, 'B'};
        elinkNode.send("SmokePeer",std::string_view(payload,sizeof(payload)));
        elinkNode.poll();
        (void)elinkNode.receive_event();
    }
    elinkNode.stop();
}
void loop(){delay(1000);}
