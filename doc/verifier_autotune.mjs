// Node 24. Exécuter uniquement sur des sources Betaflight de confiance.
// Deux imports adaptés en mémoire pour éviter de charger toute l'application.
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { stripTypeScriptTypes } from 'node:module';

const [, , src, series] = process.argv;
function asModule(ts) {
    const js = stripTypeScriptTypes(ts, { mode: 'transform' });
    return 'data:text/javascript;base64,' + Buffer.from(js).toString('base64');
}
const fft = asModule(readFileSync(join(src, 'fft.ts'), 'utf8'));
const source = readFileSync(join(src, 'spectral_analysis.ts'), 'utf8')
    .replace('"./fft"', JSON.stringify(fft))
    .replace('import { clamp } from "../utils/common";',
        'const clamp = (x, lo, hi) => Math.min(hi, Math.max(x, lo));');
const bf = await import(asModule(source));
console.log('Cas | cohérence | croisement Hz | marge ° | facteur PI | dépassement % | montée ms | stabilisation ms');
for (const file of readdirSync(series).filter(name => name.endsWith('.bin')).sort()) {
    const bytes = readFileSync(join(series, file));
    const a = new Float64Array(bytes.buffer, bytes.byteOffset, bytes.length / 8);
    const x = a.filter((_, i) => i % 2 === 0);
    const y = a.filter((_, i) => i % 2 === 1);
    const tf = bf.welchTransferFunction(x, y, 1000, 512, 0.5);
    const m = bf.recommendGains(tf, {}).analysis;
    const s = bf.computeStepResponse(tf, 1000, 512);
    console.log(file, ...[m.meanCoherence, m.openLoopCrossoverHz, m.phaseMarginDeg, m.piScale,
        s.overshootPct, s.riseTimeMs, s.settlingTimeMs].map(v => v.toFixed(3)));
}
