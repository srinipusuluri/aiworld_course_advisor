/** Small hand-written runtime validators for the wire format (no deps). Each throws ContractError with a path. */
import type {
  CourseRef, Evidence, FinalPayload, ForgetResult, GraphEdge, GraphNode, LearningPath, LinkRef, PathPrereq, PathStep,
  GuardInfo, PlanPayload, ProfileSummary, QuickReply, RecommendationCard, SkippedItem, StudentGraph, TierSuggestion,
} from './types';

export class ContractError extends Error {
  readonly path: string;
  constructor(path: string, expected: string, got: unknown) {
    super(`API contract mismatch at "${path}": expected ${expected}, got ${describe(got)}`);
    this.name = 'ContractError';
    this.path = path;
  }
}

function describe(v: unknown): string {
  if (v === null) return 'null';
  if (Array.isArray(v)) return 'array';
  return typeof v;
}

type Rec = Record<string, unknown>;

function obj(v: unknown, p: string): Rec {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) throw new ContractError(p, 'object', v);
  return v as Rec;
}
function str(v: unknown, p: string): string {
  if (typeof v !== 'string') throw new ContractError(p, 'string', v);
  return v;
}
function num(v: unknown, p: string): number {
  if (typeof v !== 'number' || !Number.isFinite(v)) throw new ContractError(p, 'number', v);
  return v;
}
function bool(v: unknown, p: string): boolean {
  if (typeof v !== 'boolean') throw new ContractError(p, 'boolean', v);
  return v;
}
function nullable<T>(v: unknown, p: string, f: (x: unknown, p: string) => T): T | null {
  return v === null || v === undefined ? null : f(v, p);
}
function arr<T>(v: unknown, p: string, f: (x: unknown, p: string) => T): T[] {
  if (!Array.isArray(v)) throw new ContractError(p, 'array', v);
  return v.map((x, i) => f(x, `${p}[${i}]`));
}
const strArr = (v: unknown, p: string) => arr(v, p, str);

function evidence(v: unknown, p: string): Evidence {
  const o = obj(v, p);
  return { kind: str(o.kind, `${p}.kind`), text: str(o.text, `${p}.text`) };
}
function course(v: unknown, p: string): CourseRef {
  const o = obj(v, p);
  return { id: str(o.id, `${p}.id`), name: str(o.name, `${p}.name`), number: num(o.number, `${p}.number`) };
}
function link(v: unknown, p: string): LinkRef {
  const o = obj(v, p);
  return { id: str(o.id, `${p}.id`), name: str(o.name, `${p}.name`), url: str(o.url, `${p}.url`) };
}
function weeksRange(v: unknown, p: string): [number, number] {
  const a = arr(v, p, num);
  if (a.length !== 2) throw new ContractError(p, 'array of 2 numbers', v);
  return [a[0] as number, a[1] as number];
}

/** [min, max] weeks; also accepts a bare number (older servers) as [n, n]. */
function weeksFlex(v: unknown, p: string): [number, number] {
  if (typeof v === 'number') return [num(v, p), v];
  return weeksRange(v, p);
}

export function parseCard(v: unknown, p = 'card'): RecommendationCard {
  const o = obj(v, p);
  const kind = str(o.kind, `${p}.kind`);
  if (kind !== 'program' && kind !== 'course') throw new ContractError(`${p}.kind`, '"program"|"course"', kind);
  const card: RecommendationCard = {
    order: num(o.order, `${p}.order`),
    program_id: str(o.program_id, `${p}.program_id`),
    name: str(o.name, `${p}.name`),
    level: str(o.level, `${p}.level`),
    hours: num(o.hours ?? 0, `${p}.hours`),
    estimated_weeks: nullable(o.estimated_weeks, `${p}.estimated_weeks`, weeksFlex),
    portal_weeks: nullable(o.portal_weeks, `${p}.portal_weeks`, weeksRange),
    prerequisite: bool(o.prerequisite, `${p}.prerequisite`),
    why: strArr(o.why, `${p}.why`),
    evidence: arr(o.evidence, `${p}.evidence`, evidence),
    link: str(o.link, `${p}.link`),
    breadcrumb: str(o.breadcrumb, `${p}.breadcrumb`),
    courses: arr(o.courses, `${p}.courses`, course),
    guides: arr(o.guides, `${p}.guides`, link),
    books: arr(o.books, `${p}.books`, link),
    kind,
  };
  if (typeof o.course_id === 'string') card.course_id = o.course_id;
  if (typeof o.course_name === 'string') card.course_name = o.course_name;
  return card;
}

function step(v: unknown, p: string): PathStep {
  const o = obj(v, p);
  return { order: num(o.order, `${p}.order`), program_id: str(o.program_id, `${p}.program_id`), name: str(o.name, `${p}.name`), hours: num(o.hours ?? 0, `${p}.hours`) };
}
function prereq(v: unknown, p: string): PathPrereq {
  const o = obj(v, p);
  return { program_id: str(o.program_id, `${p}.program_id`), name: str(o.name, `${p}.name`), hours: num(o.hours ?? 0, `${p}.hours`) };
}
function skipped(v: unknown, p: string): SkippedItem {
  const o = obj(v, p);
  return { id: str(o.id, `${p}.id`), reason: str(o.reason, `${p}.reason`) };
}
function tier(v: unknown, p: string): TierSuggestion {
  const o = obj(v, p);
  return { key: str(o.key, `${p}.key`), name: str(o.name, `${p}.name`), weeks: weeksFlex(o.weeks, `${p}.weeks`) };
}

function path(v: unknown, p: string): LearningPath {
  const o = obj(v, p);
  return {
    role_id: nullable(o.role_id, `${p}.role_id`, str),
    role_name: nullable(o.role_name, `${p}.role_name`, str),
    background_id: nullable(o.background_id, `${p}.background_id`, str),
    kind: str(o.kind, `${p}.kind`),
    reason: str(o.reason, `${p}.reason`),
    total_hours: num(o.total_hours ?? 0, `${p}.total_hours`),
    estimated_weeks: nullable(o.estimated_weeks, `${p}.estimated_weeks`, weeksFlex),
    portal_weeks: nullable(o.portal_weeks, `${p}.portal_weeks`, weeksRange),
    steps: arr(o.steps, `${p}.steps`, step),
    prerequisites: arr(o.prerequisites, `${p}.prerequisites`, prereq),
    skipped: arr(o.skipped, `${p}.skipped`, skipped),
    warnings: strArr(o.warnings, `${p}.warnings`),
    order_notes: strArr(o.order_notes, `${p}.order_notes`),
    tier_suggestion: nullable(o.tier_suggestion, `${p}.tier_suggestion`, tier),
  };
}

function profile(v: unknown, p: string): ProfileSummary {
  const o = obj(v, p);
  const s = (k: string) => nullable(o[k], `${p}.${k}`, str);
  const n = (k: string) => nullable(o[k], `${p}.${k}`, num);
  return {
    background_id: s('background_id'), background: s('background'), current_role: s('current_role'),
    years_experience: n('years_experience'), education: s('education'), goal_role_id: s('goal_role_id'),
    goal: s('goal'), goal_text: s('goal_text'), skills: strArr(o.skills, `${p}.skills`),
    known_programs: arr(o.known_programs, `${p}.known_programs`, (x, q) => {
      const k = obj(x, q);
      return { id: str(k.id, `${q}.id`), name: str(k.name, `${q}.name`) };
    }),
    hours_per_week: n('hours_per_week'), preferred_tier: s('preferred_tier'), linkedin_url: s('linkedin_url'),
    consent_stored: bool(o.consent_stored, `${p}.consent_stored`), missing: strArr(o.missing, `${p}.missing`),
  };
}

function quick(v: unknown, p: string): QuickReply {
  const o = obj(v, p);
  return { label: str(o.label, `${p}.label`), value: str(o.value, `${p}.value`) };
}

const INTENTS = ['intake', 'profile_paste', 'recommend', 'followup', 'faq', 'offtopic', 'smalltalk'] as const;
const PHASES = ['intake', 'recommended'] as const;

function oneOf<T extends string>(v: unknown, p: string, allowed: readonly T[]): T | null {
  if (v === null || v === undefined || v === '') return null;
  if (typeof v !== 'string' || !(allowed as readonly string[]).includes(v)) throw new ContractError(p, allowed.join('|'), v);
  return v as T;
}

function optStrArr(v: unknown): string[] | undefined {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : undefined;
}
/** Tolerant: guard is diagnostics only, so a malformed field is dropped instead of failing the turn. */
export function guard(v: unknown): GuardInfo {
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return {};
  const o = v as Rec;
  const out: GuardInfo = {};
  for (const k of ['removed_urls', 'unknown_names', 'unsupported_numbers'] as const) {
    const a = optStrArr(o[k]);
    if (a) out[k] = a;
  }
  for (const k of ['regenerated', 'fallback'] as const) {
    const b = o[k];
    if (typeof b === 'boolean') out[k] = b;
  }
  return out;
}

/** Validates the SSE `plan` event (same shapes as in `final`). */
export function parsePlan(v: unknown): PlanPayload {
  const o = obj(v, 'plan');
  return {
    recommendations: arr(o.recommendations ?? [], 'plan.recommendations', parseCard),
    prerequisites: arr(o.prerequisites ?? [], 'plan.prerequisites', parseCard),
    path: nullable(o.path, 'plan.path', path),
  };
}

/** Validates the `final` SSE payload / POST /profile/upload body. */
export function parseFinal(v: unknown): FinalPayload {
  const o = obj(v, 'final');
  return {
    message: str(o.message, 'final.message'),
    intent: oneOf(o.intent, 'final.intent', INTENTS),
    phase: oneOf(o.phase, 'final.phase', PHASES),
    recommendations: arr(o.recommendations, 'final.recommendations', parseCard),
    prerequisites: arr(o.prerequisites ?? [], 'final.prerequisites', parseCard),
    path: nullable(o.path, 'final.path', path),
    profile: profile(o.profile, 'final.profile'),
    quick_replies: arr(o.quick_replies ?? [], 'final.quick_replies', quick),
    guard: guard(o.guard),
    returning: bool(o.returning ?? false, 'final.returning'),
    latency_ms: num(o.latency_ms ?? 0, 'final.latency_ms'),
  };
}

export function parseGraph(v: unknown): StudentGraph {
  const o = obj(v, 'graph');
  const nodeTypes = ['Student', 'Background', 'Skill', 'Role', 'Program'] as const;
  const edgeTypes = ['HAS_BACKGROUND', 'HAS_SKILL', 'WANTS_ROLE', 'COMPLETED', 'RECOMMENDED'] as const;
  return {
    student_id: str(o.student_id, 'graph.student_id'),
    nodes: arr(o.nodes, 'graph.nodes', (x, p): GraphNode => {
      const n = obj(x, p);
      const type = oneOf(n.type, `${p}.type`, nodeTypes);
      if (!type) throw new ContractError(`${p}.type`, nodeTypes.join('|'), n.type);
      return { id: str(n.id, `${p}.id`), type, label: str(n.label, `${p}.label`) };
    }),
    edges: arr(o.edges, 'graph.edges', (x, p): GraphEdge => {
      const e = obj(x, p);
      const type = oneOf(e.type, `${p}.type`, edgeTypes);
      if (!type) throw new ContractError(`${p}.type`, edgeTypes.join('|'), e.type);
      const out: GraphEdge = { source: str(e.source, `${p}.source`), target: str(e.target, `${p}.target`), type };
      if (typeof e.order === 'number') out.order = e.order;
      return out;
    }),
  };
}

export function parseForget(v: unknown): ForgetResult {
  const o = obj(v, 'forget');
  return { deleted: bool(o.deleted, 'forget.deleted'), threads_deleted: num(o.threads_deleted ?? 0, 'forget.threads_deleted'), profile_deleted: bool(o.profile_deleted ?? false, 'forget.profile_deleted') };
}

export function parseStatus(v: unknown): { node: string } {
  return { node: str(obj(v, 'status').node, 'status.node') };
}
export function parseToken(v: unknown): { text: string } {
  return { text: str(obj(v, 'token').text, 'token.text') };
}
export function parseStreamError(v: unknown): { code: string; message: string } {
  const o = obj(v, 'error');
  return { code: typeof o.code === 'string' ? o.code : 'internal_error', message: typeof o.message === 'string' ? o.message : 'Something went wrong.' };
}
