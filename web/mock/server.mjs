// Mock of the AIVU Advisor API contract (README.md "API contract") for UI development and Playwright e2e.
// Triggers (put in the chat message): UNVERIFIED (final.guard.unsupported_numbers), SLOW (stream slowly, for Stop), TRIGGER_429, TRIGGER_409, TRIGGER_413, TRIGGER_422, TRIGGER_ERROR (SSE error event), XSS (hostile markdown).
// Upload filenames: scan.pdf -> 422 no_text, locked.pdf -> 400 encrypted, huge -> 413.
import http from 'node:http';

const PORT = Number(process.env.MOCK_PORT || 8787);
const threads = new Map(); // thread_id -> turns
const active = new Set(); // students with a chat turn in flight (DELETE -> 409 busy, like the real API)
const students = new Map(); // student_id -> Set(thread_id)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

const card = (order, id, name, level, hours, weeks, prerequisite = false) => ({
  order, program_id: id, name, level, hours, estimated_weeks: weeks.map((w) => Math.ceil((w * 4) / 6)), portal_weeks: weeks, prerequisite,
  why: ['Part of the portal\'s curated path for ML Engineer', 'Teaches Python (a skill that is not in your profile yet)'],
  evidence: [{ kind: 'role_path', text: "Part of the portal's curated path for ML Engineer" }, { kind: 'skill_gap', text: 'Teaches Python (a skill that is not in your profile yet)' }],
  link: 'https://example.org/AIWorld/', breadcrumb: `Programs → ${name}`,
  courses: [{ id: `${id}:c1`, name: 'Getting started', number: 1 }, { id: `${id}:c2`, name: 'Working with data', number: 2 }],
  guides: [{ id: 'guide:python', name: 'Python', url: 'https://example.org/guides/python/' }],
  books: order === 1 ? [{ id: 'book:ai', name: 'AI Simplified', url: 'https://example.org/books/ai.pdf' }] : [], kind: 'program',
});

const profile = (over = {}) => ({
  background_id: 'bg:dev', background: 'Software developer', current_role: null, years_experience: null, education: null, goal_role_id: null, goal: null, goal_text: null,
  skills: [], known_programs: [], hours_per_week: null, preferred_tier: null, linkedin_url: null, consent_stored: false, missing: ['goal', 'hours_per_week'], ...over,
});

const intakeFinal = () => ({
  message: 'Thanks! What role would you like to grow into, and how many hours a week can you study?',
  intent: 'intake', phase: 'intake', recommendations: [], prerequisites: [], path: null, profile: profile(),
  quick_replies: [{ label: 'ML Engineer', value: 'I want to become an ML Engineer' }, { label: 'GenAI developer', value: 'I want to become a GenAI developer' }],
  guard: {}, returning: false, latency_ms: 42,
});

const recFinal = (message) => ({
  message, intent: 'recommend', phase: 'recommended',
  recommendations: [card(1, 'program:python', 'Python for AI', 'Foundation', 36, [8, 12]), card(2, 'program:ml', 'Machine Learning Essentials', 'Intermediate', 60, [16, 22]), card(3, 'program:nn', 'Neural Networks & Deep Learning', 'Advanced', 72, [12, 16])],
  prerequisites: [card(1, 'program:math', 'AI & Mathematics Foundations', 'Foundation', 30, [8, 12], true)],
  path: { role_id: 'role:mle', role_name: 'ML Engineer', background_id: 'bg:dev', kind: 'curated', reason: 'Curated path for ML Engineer, skipping what you already know.',
    total_hours: 168, estimated_weeks: [24, 34], portal_weeks: [36, 50],
    steps: [{ order: 1, program_id: 'program:python', name: 'Python for AI', hours: 36 }, { order: 2, program_id: 'program:ml', name: 'Machine Learning Essentials', hours: 60 }, { order: 3, program_id: 'program:nn', name: 'Neural Networks & Deep Learning', hours: 72 }],
    prerequisites: [{ program_id: 'program:math', name: 'AI & Mathematics Foundations', hours: 30 }], skipped: [{ id: 'program:sql', reason: 'assumed for your background' }],
    warnings: ['The portal rates this background as a low fit for this role; expect extra study.'], order_notes: [], tier_suggestion: { key: 'm6', name: '6-Month Track', weeks: [24, 34] } },
  profile: profile({ goal_role_id: 'role:mle', goal: 'ML Engineer', hours_per_week: 6, missing: [], skills: ['java'] }),
  quick_replies: [{ label: 'Why this order?', value: 'Why this order?' }, { label: 'Is there a faster option?', value: 'Is there a faster option?' }],
  guard: { removed_urls: [], unknown_names: [], unsupported_numbers: [], regenerated: false, fallback: false }, returning: false, latency_ms: 1234,
});

function cors(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET,POST,DELETE,OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  res.setHeader('Access-Control-Expose-Headers', 'Retry-After');
}
const json = (res, status, body, headers = {}) => { cors(res); res.writeHead(status, { 'Content-Type': 'application/json', ...headers }); res.end(JSON.stringify(body)); };
const err = (res, status, code, message, headers) => json(res, status, { error: { code, message } }, headers);
const readBody = (req) => new Promise((resolve) => { const c = []; req.on('data', (d) => c.push(d)); req.on('end', () => resolve(Buffer.concat(c))); });
const ev = (name, data) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

async function chat(req, res) {
  let b;
  try { b = JSON.parse((await readBody(req)).toString('utf8')); } catch { return err(res, 422, 'validation_error', 'invalid request fields: body'); }
  if (!UUID.test(b.student_id || '') || !UUID.test(b.thread_id || '') || typeof b.message !== 'string' || !b.message) return err(res, 422, 'validation_error', 'invalid request fields: message');
  const m = b.message;
  if (m.includes('TRIGGER_429')) return err(res, 429, 'rate_limited_student', 'too many requests, slow down', { 'Retry-After': '2' });
  if (m.includes('TRIGGER_409')) return err(res, 409, 'busy', 'previous message is still being answered');
  if (m.includes('TRIGGER_413')) return err(res, 413, 'message_too_long', 'message is limited to 12000 characters');
  if (m.includes('TRIGGER_422')) return err(res, 422, 'validation_error', 'invalid request fields: message');
  if (!students.has(b.student_id)) students.set(b.student_id, new Set());
  students.get(b.student_id).add(b.thread_id);
  const turn = (threads.get(b.thread_id) || 0) + 1;
  threads.set(b.thread_id, turn);

  cors(res);
  res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' });
  if (m.includes('TRIGGER_ERROR')) {
    res.write(ev('status', { node: 'router' })); res.write(ev('error', { code: 'internal_error', message: 'The advisor hit a problem. Please try again.' })); res.write(ev('done', {})); return res.end();
  }
  const fin = m.includes('UNVERIFIED') ? { ...recFinal('Roughly 99 weeks in total.'), guard: { removed_urls: [], unknown_names: [], unsupported_numbers: ['99 weeks'], regenerated: true, fallback: false } }
    : m.includes('XSS')
    ? { ...intakeFinal(), message: 'Safe? <script>window.__pwned=1</script> [click me](javascript:window.__pwned=1) [ok](https://example.org/ok) <img src=x onerror="window.__pwned=1">' }
    : turn === 1 && !/ml engineer|become|hours|profile|about/i.test(m) ? intakeFinal()
      : recFinal('Here is a path to **ML Engineer** for you. Start with Python, then Machine Learning. See [the portal](https://example.org/AIWorld/) for details.');
  const slow = m.includes('SLOW');
  active.add(b.student_id);
  res.on('close', () => active.delete(b.student_id));
  for (const node of ['router', 'profile_extract', 'retrieve', 'plan_path', 'compose']) {
    res.write(ev('status', { node })); await sleep(slow ? 150 : 15);
    // like the real API: the deterministic cards/path are sent right after plan_path, before the prose
    if (node === 'plan_path' && fin.path) res.write(ev('plan', { recommendations: fin.recommendations, prerequisites: fin.prerequisites, path: fin.path }));
  }
  // deliberately write tokens and the final event split at awkward byte boundaries
  const words = fin.message.match(/\S+\s*|\s+/g) || [];
  let aborted = false;
  res.on('close', () => { aborted = true; });
  for (let i = 0; i < words.length; i += 3) {
    if (aborted) return;
    const chunk = ev('token', { text: words.slice(i, i + 3).join('') });
    const cut = Math.floor(chunk.length / 2);
    res.write(chunk.slice(0, cut)); await sleep(slow ? 250 : 5); res.write(chunk.slice(cut));
  }
  if (aborted) return;
  const f = ev('final', fin);
  res.write(f.slice(0, 17)); await sleep(5); res.write(f.slice(17));
  res.write(ev('done', {}));
  res.end();
}

async function upload(req, res) {
  const raw = await readBody(req);
  const text = raw.toString('latin1');
  const name = /filename="([^"]*)"/.exec(text)?.[1] ?? '';
  const sid = /name="student_id"\r\n\r\n([^\r]*)/.exec(text)?.[1] ?? '';
  const tid = /name="thread_id"\r\n\r\n([^\r]*)/.exec(text)?.[1] ?? '';
  if (!UUID.test(sid) || !UUID.test(tid)) return err(res, 422, 'validation_error', 'student_id and thread_id must be UUIDs');
  if (name.startsWith('scan')) return err(res, 422, 'no_text', 'no extractable text');
  if (name.startsWith('locked')) return err(res, 400, 'encrypted', 'encrypted pdf');
  if (!/\.(pdf|txt|md)$/i.test(name)) return err(res, 415, 'unsupported_type', 'unsupported');
  if (!students.has(sid)) students.set(sid, new Set());
  students.get(sid).add(tid);
  await sleep(100);
  json(res, 200, recFinal('I read your resume and put together this path for **ML Engineer**.'));
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || '/', 'http://x');
  if (req.method === 'OPTIONS') { cors(res); res.writeHead(204); return res.end(); }
  if (url.pathname === '/healthz') return json(res, 200, { status: 'ok', kb_loaded: true, llm_reachable: true, kb: { programs: 18, courses: 74, chunks: 1 }, llm: 'mock' });
  if (url.pathname === '/chat' && req.method === 'POST') return chat(req, res);
  if (url.pathname === '/profile/upload' && req.method === 'POST') return upload(req, res);
  let mm = /^\/student\/([^/]+)\/graph$/.exec(url.pathname);
  if (mm && req.method === 'GET') {
    const sid = mm[1];
    const turns = [...(students.get(sid) || [])].reduce((n, t) => Math.max(n, threads.get(t) || 0), 0);
    const nodes = [{ id: `student:${sid}`, type: 'Student', label: 'You' }, { id: 'bg:dev', type: 'Background', label: 'Software developer' }];
    const edges = [{ source: `student:${sid}`, target: 'bg:dev', type: 'HAS_BACKGROUND' }];
    if (turns > 1) {
      nodes.push({ id: 'role:mle', type: 'Role', label: 'ML Engineer' }, { id: 'program:python', type: 'Program', label: 'Python for AI' }, { id: 'program:ml', type: 'Program', label: 'Machine Learning Essentials' });
      edges.push({ source: `student:${sid}`, target: 'role:mle', type: 'WANTS_ROLE' }, { source: `student:${sid}`, target: 'program:python', type: 'RECOMMENDED', order: 1 }, { source: `student:${sid}`, target: 'program:ml', type: 'RECOMMENDED', order: 2 });
    }
    return json(res, 200, { student_id: sid, nodes, edges });
  }
  mm = /^\/student\/([^/]+)$/.exec(url.pathname);
  if (mm && req.method === 'DELETE') {
    if (active.has(mm[1])) return err(res, 409, 'busy', 'a message of this student is still being answered');
    const set = students.get(mm[1]) || new Set();
    for (const t of set) threads.delete(t);
    students.delete(mm[1]);
    globalThis.__deleted = [...(globalThis.__deleted || []), mm[1]];
    return json(res, 200, { deleted: true, threads_deleted: set.size, profile_deleted: true });
  }
  if (url.pathname === '/__deleted') return json(res, 200, { ids: globalThis.__deleted || [] });
  const known = ['/chat', '/profile/upload', '/healthz'].includes(url.pathname) || /^\/student\//.test(url.pathname);
  if (known) return err(res, 405, 'method_not_allowed', 'Method Not Allowed');
  err(res, 404, 'not_found', 'Not Found');
});
server.listen(PORT, '127.0.0.1', () => console.log(`mock advisor API on http://127.0.0.1:${PORT}`));
