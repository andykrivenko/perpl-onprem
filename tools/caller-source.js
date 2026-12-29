'use strict';
// Two journal fields for a call: the source port and whether the request
// arrived through the public tunnel. Without them a local health probe and a
// remote client look identical (both come from 127.0.0.1 with no session), and
// the question "who repeats every five minutes" cannot be answered by reading.

const PROXY_HEADERS = ['x-forwarded-for', 'x-real-ip', 'forwarded', 'ngrok-agent-ip'];

function callerSource(req) {
  const socket = req && req.socket ? req.socket : null;
  const port = socket && typeof socket.remotePort === 'number' ? socket.remotePort : null;
  const headers = req && req.headers && typeof req.headers === 'object' ? req.headers : {};
  let viaProxy = false;
  for (let i = 0; i < PROXY_HEADERS.length; i += 1) {
    const value = headers[PROXY_HEADERS[i]];
    if (typeof value === 'string' && value.length > 0) { viaProxy = true; }
    if (Array.isArray(value) && value.length > 0) { viaProxy = true; }
  }
  return { src_port: port, via_proxy: viaProxy };
}

module.exports = { callerSource: callerSource, PROXY_HEADERS: PROXY_HEADERS };
