#include "Json.hpp"
#include <iostream>
using namespace elink;
int main(){
    int errors=0;
    auto test=[&](bool value,const char* name){if(!value){std::cerr<<"FAIL: "<<name<<'\n';++errors;}};
    json::Fields fields;
    test(json::object(R"({"id":"Bø 🐱","p":{"test":[true,false,null,-1.5e+2]}})",&fields),"nested and Unicode");
    std::string id;
    test(json::string(json::field(fields,"id"),id)&&id=="Bø 🐱","UTF-8 decode");
    test(json::string(R"("\uD83D\uDC31")",id)&&id=="🐱","surrogate pair");
    test(!json::object(R"({"p": [1,]})"),"reject trailing array comma");
    test(!json::object(R"({"p": 01})"),"reject invalid number");
    test(!json::object(R"({"p": 1e})"),"reject truncated exponent");
    test(!json::object(R"({"p": "\uD800"})"),"reject unpaired surrogate");
    test(!json::object(std::string("{\"x\":\"")+char(0xC0)+char(0xAF)+"\"}"),"reject overlong UTF-8");
    fields.clear();
    test(!json::object(R"({"id":"a","id":"b"})",&fields),"reject duplicate protocol fields");
    std::uint64_t value=0;
    test(json::uint("18446744073709551615",value),"uint64 max");
    test(!json::uint("18446744073709551616",value),"uint64 overflow");
    test(json::string(json::quote("x\n\r\"\\"),id)&&id=="x\n\r\"\\","quote roundtrip");
    return errors?1:0;
}
