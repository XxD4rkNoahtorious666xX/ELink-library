#pragma once
#include "ELink.hpp"
#include <mutex>
#include <thread>

namespace elink {
// Desktop thread adapter: core logic and networking are still in src/.
class DesktopELink {
public:
    explicit DesktopELink(Config config);
    ~DesktopELink();
    DesktopELink(const DesktopELink&)=delete;
    DesktopELink& operator=(const DesktopELink&)=delete;
    bool start();
    void stop();
    bool running() const;
    std::string last_error() const;
    bool add_connection(const std::string& id);
    bool disconnect(const std::string& id);
    bool is_connected(const std::string& id) const;
    std::vector<std::string> get_connections() const;
    std::vector<std::string> get_wanted_connections() const;
    bool send(const std::string& id,const std::string& json);
    std::optional<Message> receive();
    std::size_t dropped_messages() const;
private:
    ELink engine_;
    mutable std::mutex mutex_;
    std::mutex lifecycle_;
    std::thread thread_;
    std::string worker_error_;
    void run() noexcept;
};
}
