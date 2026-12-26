// Run with Node 24, semver and the eight unmodified modules listed in README.
import { createRequire, registerHooks } from 'node:module';
import { readFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const [dir, ...paths] = process.argv.slice(2);
const semver = createRequire(import.meta.url).resolve("semver");
registerHooks({
  resolve(id, context, next) {
    if (id === 'semver') return next(pathToFileURL(semver).href, context);
    if (id.startsWith('.') && context.parentURL?.match(/\.(ts|mjs)$/)) {
      const file = basename(id, '.ts') + '.ts';
      return next(pathToFileURL(resolve(dir, file)).href, context);
    }
    return next(id, context);
  },
});
const { FlightLogParser } = await import('./flightlog_parser.ts');
console.log = console.error;
const output = {};
for (const path of paths) {
  const file = readFileSync(path);
  const marker = 'H Product:Blackbox flight data recorder by Nicholas Sherlock';
  const starts = [];
  for (let i = file.indexOf(marker); i >= 0; i = file.indexOf(marker, i + 1)) starts.push(i);
  starts.push(file.length);
  // Each test file has one non-empty session.
  let start = 0, end = 0;
  for (let i=1; i<starts.length; i++) {
    if (starts[i]-starts[i-1] > end-start) {
      start = starts[i-1];
      end = starts[i];
    }
  }
  const parser = new FlightLogParser(file.subarray(start, end));
  parser.parseHeader();
  const names = [...parser.frameDefs.I.name, ...(parser.frameDefs.S?.name ?? [])];
  const row = Buffer.alloc(names.length * 8);
  const digest = createHash('sha256');
  const throttle = names.indexOf('rcCommand[3]');
  let slow, frames = 0, rejected = 0, wraps = 0;
  parser.onFrameReady = (valid, data, type) => {
    if (type === 'S' && valid) slow = data.slice();
    if (type !== 'I' && type !== 'P') return;
    if (!valid) { rejected++; return; }
    for (let i=0; i<names.length; i++) {
      let value = i < data.length ? data[i] : slow?.[i-data.length] ?? NaN;
      // Legacy predictor 4 adds minthrottle to an unsigned 32-bit delta.
      if (i === throttle && parser.frameDefs.I.predictor[i] === 4 && value >= 2**32) {
        value -= 2**32;
        wraps++;
      }
      row.writeDoubleLE(value, 8*i);
    }
    digest.update(row);
    frames++;
  };
  parser.parseLogData(false);
  output[basename(path)] = {source: createHash('sha256').update(file).digest('hex'),
    frames, rejected, wraps, fields: names.join(','), sha256: digest.digest('hex')};
}
process.stdout.write(JSON.stringify(output,null,2)+'\n');
