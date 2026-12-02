import { mkdtemp, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { parseArgs } from 'node:util';

const classes = ['intent drift', 'schema too narrow', 'standard part hijack', 'generator limitation', 'build failure', 'check failure', 'preview mismatch', 'export failure', 'provider failure'];
const { positionals, values } = parseArgs({ allowPositionals: true, options: { class: { type: 'string' }, expected: { type: 'string' } } });
if (positionals.length !== 1 || !/^[\w-]+$/.test(positionals[0]) || (values.class !== undefined && !classes.includes(values.class))) {
  throw new Error(`usage: node eval/capture.mjs <sessionId> [--class <class>] [--expected <outcome>]\nclasses: ${classes.join(', ')}`);
}

function redact(text) {
  return text.replace(/\b(?:https?:\/\/|file:\/\/)[^\s<>]+/gi, '[url]')
    .replace(/\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b/gi, '[email]')
    .replace(/(?:\b[A-Z]:\\|\/(?:home|root|Users|tmp|var)\/)[^\s<>]+/gi, '[path]')
    .replace(/\b(?:sk-|gh[pousr]_|github_pat_)[\w-]+/gi, '[secret]')
    .replace(/\bBearer\s+[^\s,;]+/gi, 'Bearer [secret]')
    .replace(/\b(?:[\w-]*(?:key|password|token|secret))\s*[:=]\s*["']?[^\s,;"']+["']?/gi, '[credential]');
}

const response = await fetch(new URL(`/api/sessions/${positionals[0]}`, process.env.HARNESS ?? 'http://127.0.0.1:8787'), { redirect: 'error' });
if (!response.ok) throw new Error(`session lookup returned HTTP ${response.status}`);
const state = await response.json();
if (state.running) throw new Error('Wait for the session to settle before capturing it.');
// SessionState exposes the summaries written by DesignSession.answer, not historical question IDs.
const answers = state.transcript.filter(entry => entry.role === 'user' && entry.text !== state.prompt)
  .flatMap(entry => entry.text.split('\n').filter(line => line.includes(' -> ') || line.includes('-> 用户回答：')).map(redact));
// Partial clarification rounds can save user parameters without writing a transcript summary.
const userParams = (state.design?.parts ?? []).flatMap(part => part.params.filter(p => p.source === 'user')
  .map(p => redact(`${part.id}.${p.name} = ${p.value}`)));
const draft = {
  id: null, prompt: redact(state.prompt), answers: [...answers, ...userParams], model: redact(state.model),
  failureClass: values.class ?? (state.build?.checks.some(check => check.status === 'fail') ? 'check failure' : null),
  expected: values.expected ? redact(values.expected) : null, fixture: null, opposite: null,
};
const directory = await mkdtemp(join(tmpdir(), 'forgespec-review-'));
const path = join(directory, 'draft.json');
await writeFile(path, JSON.stringify(draft, null, 2) + '\n', { mode: 0o600, flag: 'wx' });
console.log(`Private review draft: ${path}`);
