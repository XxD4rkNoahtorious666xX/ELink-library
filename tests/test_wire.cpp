#include "Wire.hpp"
#include <iostream>
using namespace elink;
int main() {
    int errors=0;
    auto check=[&](bool v,const char* name){if(!v){std::cerr<<"FAIL: "<<name<<'\n';++errors;}};
    std::string id;std::uint16_t port=0;
    auto d=wire::advertise("ESP-Bø",15000);
    check(wire::parse_advertisement(d,id,port)&&id=="ESP-Bø"&&port==15000,"discovery");
    check(!wire::parse_advertisement(d.substr(0,d.size()-1),id,port),"truncated discovery");
    check(!wire::parse_advertisement(d+"x",id,port),"extra bytes");
    check(!wire::parse_advertisement("{\"protocol\":\"ELink\"}",id,port),"old JSON rejected");
    d[4]=1;
    check(!wire::parse_advertisement(d,id,port),"old version");
    check(wire::valid_id("A🐱"),"valid UTF-8");
    check(!wire::valid_id(std::string("A\0B",3)),"NUL ID");
    check(!wire::valid_id(std::string("\xc0\x80",2)),"invalid UTF-8");
    check(!wire::valid_id(std::string(129,'X')),"long ID");
    auto h=wire::handshake("ECS");
    std::size_t n=0;
    check(wire::parse_header(h,wire::hello,n)&&n==3&&h.substr(8)=="ECS","handshake");
    check(!wire::parse_header(h,wire::discovery,n),"wrong type");
    return errors?1:0;
}
