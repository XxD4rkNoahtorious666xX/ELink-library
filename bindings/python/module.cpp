// CPython C API: native extension with no generated or third-party wrapper.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "DesktopELink.hpp"
#include "Wire.hpp"
#include <exception>
#include <memory>
using elink::DesktopELink;
namespace {
constexpr const char* capsule_name="elink.DesktopELink";
DesktopELink* link(PyObject* object){
    return static_cast<DesktopELink*>(PyCapsule_GetPointer(object,capsule_name));
}
void destroy(PyObject* object){
    auto* instance=link(object);
    // Destruction stops and joins the native worker; it never calls Python.
    if(instance)delete instance;
    else PyErr_Clear();
}
template<class F> PyObject* safe(F&& function){
    try{return function();}
    catch(const std::bad_alloc&){return PyErr_NoMemory();}
    catch(const std::exception& e){PyErr_SetString(PyExc_RuntimeError,e.what());return nullptr;}
    catch(...){PyErr_SetString(PyExc_RuntimeError,"Native E-Link error");return nullptr;}
}
PyObject* create(PyObject*,PyObject* args){
    return safe([&]()->PyObject*{
        const char *id,*ip; unsigned int tcp,udp,discovery,connect,handshake,idle,interval,count,connections;
        unsigned long long send_bytes,receive_bytes,events;
        if(!PyArg_ParseTuple(args,"ssIIIIIIIIIKKK",&id,&ip,&tcp,&udp,&discovery,&connect,&handshake,&idle,&interval,&count,&connections,&send_bytes,&receive_bytes,&events))return nullptr;
        if(!tcp||tcp>65535||!udp||udp>65535||!discovery||!connect||!handshake||!idle||idle>3600||!interval||interval>3600||!count||count>100||!connections||!send_bytes||!receive_bytes||events<3||send_bytes>SIZE_MAX||receive_bytes>SIZE_MAX||events>SIZE_MAX){
            PyErr_SetString(PyExc_ValueError,"Invalid port or interval");return nullptr;
        }
        elink::Config c; c.id=id;c.broadcast_ip=ip;c.connect_port=static_cast<std::uint16_t>(tcp);
        c.search_port=static_cast<std::uint16_t>(udp);c.broadcast_ms=discovery;
        c.connect_timeout_ms=connect;c.handshake_timeout_ms=handshake;
        c.keepalive_idle=idle;c.keepalive_interval=interval;c.keepalive_count=count;
        c.max_connections=connections;c.max_send_bytes=static_cast<std::size_t>(send_bytes);
        c.max_receive_bytes=static_cast<std::size_t>(receive_bytes);c.max_receive_events=static_cast<std::size_t>(events);
        auto instance=std::make_unique<DesktopELink>(std::move(c));
        auto* capsule=PyCapsule_New(instance.get(),capsule_name,destroy);
        if(capsule)instance.release();
        return capsule;
    });
}
PyObject* start(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);if(!p)return nullptr;
    if(p->running())Py_RETURN_FALSE;
    if(!p->start()){auto error=p->last_error();PyErr_SetString(PyExc_OSError,error.c_str());return nullptr;}
    Py_RETURN_TRUE;
});}
PyObject* stop(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);if(!p)return nullptr;p->stop();Py_RETURN_NONE;
});}
PyObject* running(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);return p?PyBool_FromLong(p->running()):nullptr;
});}
PyObject* last_error(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);if(!p)return nullptr;auto s=p->last_error();return PyUnicode_FromStringAndSize(s.data(),s.size());
});}
PyObject* add_connection(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    PyObject* object;const char* id;if(!PyArg_ParseTuple(args,"Os",&object,&id))return nullptr;
    auto* p=link(object);if(!p)return nullptr;
    if(!p->add_connection(id)){PyErr_SetString(PyExc_ValueError,"Invalid remote E-Link ID");return nullptr;}Py_RETURN_NONE;
});}
PyObject* disconnect(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    PyObject* object;const char* id;if(!PyArg_ParseTuple(args,"Os",&object,&id))return nullptr;
    auto* p=link(object);return p?PyBool_FromLong(p->disconnect(id)):nullptr;
});}
PyObject* is_connected(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    PyObject* object;const char* id;if(!PyArg_ParseTuple(args,"Os",&object,&id))return nullptr;
    auto* p=link(object);return p?PyBool_FromLong(p->is_connected(id)):nullptr;
});}
PyObject* pylist(const std::vector<std::string>& values){
    PyObject* result=PyList_New(static_cast<Py_ssize_t>(values.size()));if(!result)return nullptr;
    for(std::size_t i=0;i<values.size();++i){
        auto* value=PyUnicode_FromStringAndSize(values[i].data(),static_cast<Py_ssize_t>(values[i].size()));
        if(!value){Py_DECREF(result);return nullptr;}PyList_SET_ITEM(result,static_cast<Py_ssize_t>(i),value);
    }return result;
}
PyObject* connections(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);return p?pylist(p->get_connections()):nullptr;
});}
PyObject* wanted_connections(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);return p?pylist(p->get_wanted_connections()):nullptr;
});}
PyObject* session(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    PyObject* object;const char* id;
    if(!PyArg_ParseTuple(args,"Os",&object,&id))return nullptr;
    auto* p=link(object);if(!p)return nullptr;auto value=p->get_session(id);
    if(!value)Py_RETURN_NONE;
    return PyLong_FromUnsignedLongLong(*value);
});}
PyObject* send(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    PyObject* object;const char *id,*data;Py_ssize_t size;unsigned long long session_id;
    if(!PyArg_ParseTuple(args,"Osy#K",&object,&id,&data,&size,&session_id))return nullptr;
    auto* p=link(object);if(!p)return nullptr;
    return PyBool_FromLong(p->send(id,std::string_view(data,static_cast<std::size_t>(size)),session_id));
});}
PyObject* receive(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);if(!p)return nullptr;auto message=p->receive();if(!message)Py_RETURN_NONE;
    return Py_BuildValue("(sy#)",message->sender.c_str(),message->data.data(),static_cast<Py_ssize_t>(message->data.size()));
});}
PyObject* receive_event(PyObject*,PyObject* object){return safe([&]()->PyObject*{
    auto* p=link(object);if(!p)return nullptr;auto event=p->receive_event();if(!event)Py_RETURN_NONE;
    const char* kind=event->kind==elink::EventKind::Connected?"connected":event->kind==elink::EventKind::Disconnected?"disconnected":"data";
    return Py_BuildValue("(ssKy#)",kind,event->sender.c_str(),static_cast<unsigned long long>(event->session),
                         event->data.data(),static_cast<Py_ssize_t>(event->data.size()));
});}
// Reuse the same wire parser as the active C++ E-Link receiver.
PyObject* parse_advertisement(PyObject*,PyObject* args){return safe([&]()->PyObject*{
    const char* bytes; Py_ssize_t size;
    if(!PyArg_ParseTuple(args,"y#",&bytes,&size))return nullptr;
    std::string id;std::uint16_t port=0;
    if(!elink::wire::parse_advertisement(
            std::string_view(bytes,static_cast<std::size_t>(size)),id,port))Py_RETURN_NONE;
    return Py_BuildValue("(s#I)",id.data(),static_cast<Py_ssize_t>(id.size()),static_cast<unsigned int>(port));
});}
PyMethodDef methods[]={
    {"parse_advertisement",parse_advertisement,METH_VARARGS,nullptr},
    {"create",create,METH_VARARGS,nullptr},{"start",start,METH_O,nullptr},
    {"stop",stop,METH_O,nullptr},{"running",running,METH_O,nullptr},
    {"last_error",last_error,METH_O,nullptr},{"add_connection",add_connection,METH_VARARGS,nullptr},
    {"disconnect",disconnect,METH_VARARGS,nullptr},{"is_connected",is_connected,METH_VARARGS,nullptr},
    {"connections",connections,METH_O,nullptr},{"wanted_connections",wanted_connections,METH_O,nullptr},
    {"send",send,METH_VARARGS,nullptr},{"receive",receive,METH_O,nullptr},
    {"session",session,METH_VARARGS,nullptr},{"receive_event",receive_event,METH_O,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_native","E-Link C++ engine",-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__native(){return PyModule_Create(&module);}
