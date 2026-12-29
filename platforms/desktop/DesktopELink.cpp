#include "DesktopELink.hpp"
#include <chrono>
#include <exception>
#include <utility>

namespace elink {
DesktopELink::DesktopELink(Config config):engine_(std::move(config)){}
DesktopELink::~DesktopELink(){stop();}
bool DesktopELink::start(){
    std::lock_guard<std::mutex> life(lifecycle_);
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if(engine_.running())return false;
    }
    if(thread_.joinable())thread_.join();
    std::lock_guard<std::mutex> lock(mutex_);
    worker_error_.clear();
    if(!engine_.start())return false;
    try { thread_=std::thread(&DesktopELink::run,this); }
    catch(...) {engine_.stop();throw;}
    return true;
}
void DesktopELink::stop(){
    std::lock_guard<std::mutex> life(lifecycle_);
    {std::lock_guard<std::mutex> lock(mutex_);engine_.stop();}
    if(thread_.joinable())thread_.join();
}
void DesktopELink::run() noexcept{
    try {
        while(true){
            {
                std::lock_guard<std::mutex> lock(mutex_);
                if(!engine_.running())break;
                engine_.poll();
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    } catch(...) {
        std::lock_guard<std::mutex> lock(mutex_);
        engine_.stop();
        try { worker_error_="E-Link worker stopped due to an unexpected C++ exception"; } catch(...) {}
    }
}
bool DesktopELink::running()const{std::lock_guard<std::mutex> l(mutex_);return engine_.running();}
std::string DesktopELink::last_error()const{std::lock_guard<std::mutex> l(mutex_);return worker_error_.empty()?engine_.last_error():worker_error_;}
bool DesktopELink::add_connection(const std::string& id){std::lock_guard<std::mutex> l(mutex_);return engine_.add_connection(id);}
bool DesktopELink::disconnect(const std::string& id){std::lock_guard<std::mutex> l(mutex_);return engine_.disconnect(id);}
bool DesktopELink::is_connected(const std::string& id)const{std::lock_guard<std::mutex> l(mutex_);return engine_.is_connected(id);}
std::vector<std::string> DesktopELink::get_connections()const{std::lock_guard<std::mutex> l(mutex_);return engine_.get_connections();}
std::vector<std::string> DesktopELink::get_wanted_connections()const{std::lock_guard<std::mutex> l(mutex_);return engine_.get_wanted_connections();}
std::optional<std::uint64_t> DesktopELink::get_session(const std::string& id)const{std::lock_guard<std::mutex> l(mutex_);return engine_.get_session(id);}
bool DesktopELink::send(const std::string& id,std::string_view data,std::uint64_t session){std::lock_guard<std::mutex> l(mutex_);return engine_.send(id,data,session);}
std::optional<Message> DesktopELink::receive(){std::lock_guard<std::mutex> l(mutex_);return engine_.receive();}
std::optional<Event> DesktopELink::receive_event(){std::lock_guard<std::mutex> l(mutex_);return engine_.receive_event();}
}
