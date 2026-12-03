// Truth stays in the driver. The harness receives only the pixels, never the labels or expected values.
export function scoreImage(truth, state) {
  const parts = state.design?.parts ?? [];
  const assembly = state.design?.assembly;
  const checks = state.build?.checks ?? [];
  const views = (state.images ?? []).map(({ id, observation }) => {
    const prefix = `input:${id}:`;
    const paired = checks.filter(c => c.id.startsWith(prefix));
    const verdict = paired.some(c => c.status === 'fail') ? 'mismatch'
      : paired.some(c => c.status === 'warn') || !paired.some(c => c.id === prefix + 'review:match' && c.status === 'pass') ? 'insufficient' : 'match';
    return { id, verdict, checks: paired.map(({ id, status }) => ({ id, status })), texts: observation?.texts?.map(t => t.text) ?? [] };
  });
  const text = views.flatMap(v => v.texts).join(' ');
  const callouts = (truth.printed ?? []).map(token => ({ token, read: new RegExp(`(?<![0-9.])${token}(?![0-9.])`, 'i').test(text) }));
  const dimensions = [], features = [], standards = [];
  const found = [];
  for (const expected of truth.parts) {
    const matches = parts.filter(p => expected.standard ? p.standard?.standard === expected.standard : p.family === expected.family);
    const part = matches.length === 1 ? matches[0] : undefined;
    if (part) found.push(part.id);
    const param = key => part?.params?.find(p => p.name === key);
    for (const [key, target] of Object.entries(expected.mm ?? {})) {
      const p = param(key);
      const value = typeof p?.value === 'number' || (typeof p?.value === 'string' && p.value.trim()) ? Number(p.value) : NaN;
      dimensions.push({ key, target, actual: Number.isFinite(value) ? value : null, source: p?.source ?? null,
        samples: (p?.measurement?.samples ?? []).map(s => ({ ...s, errorMm: Math.abs(s.valueMm - target) })),
        errorMm: Number.isFinite(value) ? Math.abs(value - target) : null });
    }
    for (const [key, target] of Object.entries(expected.features ?? {})) {
      const actual = param(key)?.value ?? null;
      features.push({ key, target, actual, match: String(actual) === String(target) });
    }
    if (expected.standard) {
      const quantity = part && assembly ? assembly.instances.filter(i => i.partId === part.id).reduce((n, i) => n + i.qty, 0) : 0;
      standards.push({ target: expected.designation, actual: part?.standard?.designation ?? null, quantity,
        match: !!part && part.standard.designation === expected.designation && quantity === expected.quantity });
    }
  }
  const mate = truth.mate ? assembly?.mates.some(m => {
    const endpoints = [m.a, m.b].map(e => assembly.instances.find(i => i.id === e.instanceId)?.partId);
    return m.type === truth.mate && found.length === 2 && found.every(id => endpoints.includes(id));
  }) ?? false : null;
  return { partsFound: found.length, partsExpected: truth.parts.length, partsProposed: parts.length, dimensions, features, standards, views, callouts, mate,
    interference: checks.find(c => c.id === 'assembly:interference')?.status ?? null,
    noMeasuredScale: truth.noMeasuredScale && parts.length ? !parts.some(p => p.params?.some(v => v.source === 'measured' || v.measurement?.samples?.length)) : null };
}
