#include <Arduino.h>
#include <WiFi.h>
#include <ELink.hpp>

// Fill in your own network details before uploading. No hardcoded secrets shipped.
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
elink::Config makeConfig(){
    elink::Config cfg;
    cfg.id="ESP32-01";
    // Use the same UDP port as the Python/Desktop devices.
    cfg.search_port=25001;
    cfg.connect_port=15000;
    return cfg;
}
elink::ELink link(makeConfig());
unsigned long nextRetry=0;
unsigned long nextMessage=0;
std::vector<std::string> lastPeers;

void setup(){
    Serial.begin(115200);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
    link.add_connection("Noah");
}
void loop(){
    const auto now=millis();
    if(WiFi.status()!=WL_CONNECTED){
        if(link.running()){link.stop();lastPeers.clear();Serial.println("Wi-Fi disconnected");}
        if(static_cast<long>(now-nextRetry)>=0){nextRetry=now+5000;WiFi.reconnect();}
        delay(10);return;
    }
    if(!link.running()){
        if(static_cast<long>(now-nextRetry)>=0){
            nextRetry=now+5000;
            if(link.start())Serial.println("E-Link started");
            else Serial.println(link.last_error().c_str());
        }
        delay(10);return;
    }
    link.poll();  // All protocol work is shared with the desktop library.
    while(auto msg=link.receive()){
        Serial.printf("From %s: %s\n",msg->sender.c_str(),msg->json.c_str());
        link.send(msg->sender,"{\"status\":\"received\"}");
    }
    auto peers=link.get_connections();
    if(peers!=lastPeers){
        Serial.print("Connected:");
        for(const auto& id:peers)Serial.printf(" %s",id.c_str());
        Serial.println(); lastPeers=peers;
    }
    if(static_cast<long>(now-nextMessage)>=0){
        nextMessage=now+5000;
        for(const auto& id:peers)
            link.send(id,"{\"device\":\"ESP32-01\",\"status\":\"online\"}");
    }
    delay(5);
}
