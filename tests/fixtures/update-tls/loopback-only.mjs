// Test preload: a child process started with `--import` may connect only to
// loopback. Any other address is refused before name resolution, so a test
// that exercises the direct route never sends traffic off this machine.
import net from 'node:net';

const loopback = new Set(['127.0.0.1', '::1', 'localhost']);
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const options = typeof first === 'object' && first !== null ? first : {port: first, host: args[1]};
  const host = String(options.host || 'localhost').replace(/^\[|\]$/g, '');
  if (options.path || loopback.has(host)) return connect.apply(this, args);
  process.stderr.write(`loopback-only: refused ${host}:${options.port}\n`);
  process.nextTick(() => this.destroy(Object.assign(Error(`connect ECONNREFUSED ${host}`), {code: 'ECONNREFUSED'})));
  return this;
};
