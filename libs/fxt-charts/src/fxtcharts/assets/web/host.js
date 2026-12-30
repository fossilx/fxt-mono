// The connection to Python. The rest of the page only uses the object this resolves to, so a
// browser version could swap the QWebChannel for a websocket here.
//
//     request(method, params) -> Promise     answers come from ChartService (service.py)
//     on(name, handler)                      "bars" | "reload" | "theme" | "marks" | "shortcuts" | "range" | "latest" | "restart" |
//                                            "offer" | "supply"
//     call(name, ...args)                    one-way calls to ChartModel
window.connectHost = () => new Promise(resolve => {
    "use strict";
    new QWebChannel(qt.webChannelTransport, channel => {
        const bridge = channel.objects.host;
        const pending = new Map();
        const handlers = {};
        let nextId = 1;
        bridge.reply.connect((id, json) => {
            const p = pending.get(id);
            if (!p) return;
            pending.delete(id);
            const answer = JSON.parse(json);
            if (answer.ok) p.resolve(answer.data);
            else p.reject(new Error(answer.error));
        });
        bridge.event.connect((name, json) => handlers[name] && handlers[name](JSON.parse(json)));
        const host = {
            request: (method, params = {}) => new Promise((resolve, reject) => {
                const id = nextId++;
                pending.set(id, { resolve, reject });
                bridge.request(id, method, JSON.stringify(params));
            }),
            on: (name, handler) => { handlers[name] = handler; },
            call: (name, ...args) => bridge[name](...args),
        };
        bridge.setup(json => { Object.assign(host, JSON.parse(json)); resolve(host); });    // theme, shortcuts
    });
});
