#include "DesktopELink.hpp"
#include <chrono>
#include <csignal>
#include <iostream>
#include <thread>

volatile std::sig_atomic_t playing=1;
void interrupt(int){playing=0;}
int main(int argc,char** argv){
    if(argc<2||argc>6){
        std::cerr<<"Usage: elink_cpp_demo ID [wanted-ID or -] [TCP-port] [UDP-port] [broadcast-IP]\n";
        return 1;
    }
    elink::Config config;config.id=argv[1];
    try {
        if(argc>3){auto p=std::stoul(argv[3]);if(!p||p>65535)throw std::out_of_range("TCP port");config.connect_port=static_cast<std::uint16_t>(p);}
        if(argc>4){auto p=std::stoul(argv[4]);if(!p||p>65535)throw std::out_of_range("UDP port");config.search_port=static_cast<std::uint16_t>(p);}
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
    if(argc>5)config.broadcast_ip=argv[5];

    elink::DesktopELink link(config);
    if(argc>2&&std::string(argv[2])!="-"&&!link.add_connection(argv[2])){
        std::cerr<<"Invalid wanted ID\n";return 1;
    }
    if(!link.start()){std::cerr<<link.last_error()<<'\n';return 1;}
    std::signal(SIGINT,interrupt);
    std::cout<<"Started E-Link: "<<config.id<<'\n'<<std::flush;
    auto next=std::chrono::steady_clock::now();
    std::vector<std::string> previous;
    while(playing&&link.running()){
        while(auto msg=link.receive()) std::cout<<"From "<<msg->sender<<": "<<msg->json<<'\n'<<std::flush;
        auto peers=link.get_connections();
        if(peers!=previous){
            std::cout<<"Connected:";for(auto& id:peers)std::cout<<" "<<id;std::cout<<'\n'<<std::flush;
            previous=peers;
        }
        if(std::chrono::steady_clock::now()>=next){
            for(auto& id:peers)link.send(id,"{\"text\":\"Hello from C++\"}");
            next=std::chrono::steady_clock::now()+std::chrono::seconds(5);
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
    link.stop();
    return 0;
}
