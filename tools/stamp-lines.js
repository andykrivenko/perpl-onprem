'use strict';
// Prefixes every line of a stream with a millisecond timestamp.
// Used by bin\start-opencode-inner.cmd: the engine writes console output with
// no time in it, so a failure cannot be placed on a timeline. NSSM 2.24 on the
// node has no AppTimestampLog parameter, so the prefix is added here.

function pad(value, width) {
  let s = String(value);
  while (s.length < width) { s = '0' + s; }
  return s;
}

function formatStamp(date) {
  const d = date || new Date();
  return pad(d.getFullYear(), 4) + '-' + pad(d.getMonth() + 1, 2) + '-' + pad(d.getDate(), 2) +
    ' ' + pad(d.getHours(), 2) + ':' + pad(d.getMinutes(), 2) + ':' + pad(d.getSeconds(), 2) +
    '.' + pad(d.getMilliseconds(), 3);
}

function stampLine(stamp, line) {
  return line.length > 0 ? stamp + ' ' + line : stamp;
}

class LineStamper {
  constructor(emit, now) {
    this.emit = emit;
    this.now = now || function () { return new Date(); };
    this.buf = '';
  }

  write(chunk) {
    this.buf += String(chunk);
    let at = this.buf.indexOf('\n');
    while (at >= 0) {
      let line = this.buf.slice(0, at);
      this.buf = this.buf.slice(at + 1);
      if (line.charAt(line.length - 1) === '\r') { line = line.slice(0, -1); }
      this.emit(stampLine(formatStamp(this.now()), line) + '\n');
      at = this.buf.indexOf('\n');
    }
  }

  end() {
    if (this.buf.length === 0) { return; }
    let line = this.buf;
    this.buf = '';
    if (line.charAt(line.length - 1) === '\r') { line = line.slice(0, -1); }
    this.emit(stampLine(formatStamp(this.now()), line) + '\n');
  }
}

function pipe(input, output, now) {
  const stamper = new LineStamper(function (text) { output.write(text); }, now);
  input.setEncoding('utf8');
  input.on('data', function (chunk) { stamper.write(chunk); });
  input.on('end', function () { stamper.end(); });
  return stamper;
}

module.exports = { formatStamp: formatStamp, stampLine: stampLine, LineStamper: LineStamper, pipe: pipe };

if (require.main === module) {
  pipe(process.stdin, process.stdout);
}
