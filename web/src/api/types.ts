/**
 * API contract types. Mirror ai-advisor/README.md ("API contract") and src/advisor_api/app.py exactly.
 * This is the single place where the wire format is described; guards.ts validates it at runtime.
 */

export interface ApiErrorBody {
  error: { code: string; message: string };
}

export interface Evidence {
  kind: string;
  text: string;
}

export interface CourseRef {
  id: string;
  name: string;
  number: number;
}

export interface LinkRef {
  id: string;
  name: string;
  url: string;
}

export interface RecommendationCard {
  order: number;
  program_id: string;
  name: string;
  level: string;
  /** nominal (lessons x 6), NOT a time commitment: never display */
  hours: number;
  /** rough [min, max] weeks at the student's pace (portal duration scaled by hours/week) */
  estimated_weeks: [number, number] | null;
  portal_weeks: [number, number] | null;
  prerequisite: boolean;
  why: string[];
  evidence: Evidence[];
  link: string;
  breadcrumb: string;
  courses: CourseRef[];
  guides: LinkRef[];
  books: LinkRef[];
  kind: 'program' | 'course';
  /** only when kind === 'course' */
  course_id?: string;
  course_name?: string;
}

export interface PathStep {
  order: number;
  program_id: string;
  name: string;
  hours: number;
}

export interface PathPrereq {
  program_id: string;
  name: string;
  hours: number;
}

export interface SkippedItem {
  id: string;
  reason: string;
}

export interface TierSuggestion {
  key: string;
  name: string;
  weeks: [number, number];
}

export interface LearningPath {
  role_id: string | null;
  role_name: string | null;
  background_id: string | null;
  kind: string;
  reason: string;
  total_hours: number;
  estimated_weeks: [number, number] | null;
  portal_weeks: [number, number] | null;
  steps: PathStep[];
  prerequisites: PathPrereq[];
  skipped: SkippedItem[];
  warnings: string[];
  order_notes: string[];
  tier_suggestion: TierSuggestion | null;
}

export interface KnownProgram {
  id: string;
  name: string;
}

export interface ProfileSummary {
  background_id: string | null;
  background: string | null;
  current_role: string | null;
  years_experience: number | null;
  education: string | null;
  goal_role_id: string | null;
  goal: string | null;
  goal_text: string | null;
  skills: string[];
  known_programs: KnownProgram[];
  hours_per_week: number | null;
  preferred_tier: string | null;
  linkedin_url: string | null;
  consent_stored: boolean;
  missing: string[];
}

export interface QuickReply {
  label: string;
  value: string;
}

export type Phase = 'intake' | 'recommended';
export type Intent = 'intake' | 'profile_paste' | 'recommend' | 'followup' | 'faq' | 'offtopic' | 'smalltalk';

/** Diagnostics from link_guard; every field optional (older servers omit some). */
export interface GuardInfo {
  removed_urls?: string[];
  unknown_names?: string[];
  unsupported_numbers?: string[];
  regenerated?: boolean;
  fallback?: boolean;
  [k: string]: unknown;
}

/** SSE `plan` event: deterministic cards/path, sent before the prose; `final` repeats and overwrites them. */
export interface PlanPayload {
  recommendations: RecommendationCard[];
  prerequisites: RecommendationCard[];
  path: LearningPath | null;
}

export interface FinalPayload {
  message: string;
  intent: Intent | null;
  phase: Phase | null;
  recommendations: RecommendationCard[];
  prerequisites: RecommendationCard[];
  path: LearningPath | null;
  profile: ProfileSummary;
  quick_replies: QuickReply[];
  guard: GuardInfo;
  returning: boolean;
  latency_ms: number;
}

export interface ChatRequest {
  student_id: string;
  thread_id: string;
  message: string;
  consent_stored: boolean;
}

export type GraphNodeType = 'Student' | 'Background' | 'Skill' | 'Role' | 'Program';
export type GraphEdgeType = 'HAS_BACKGROUND' | 'HAS_SKILL' | 'WANTS_ROLE' | 'COMPLETED' | 'RECOMMENDED';

export interface GraphNode {
  id: string;
  type: GraphNodeType;
  label: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  type: GraphEdgeType;
  order?: number;
}

export interface StudentGraph {
  student_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ForgetResult {
  deleted: boolean;
  threads_deleted: number;
  profile_deleted: boolean;
}

/** Decoded SSE events from POST /chat, in order: status*, plan?, token*, final | error, done. */
export type ChatEvent =
  | { event: 'status'; data: { node: string } }
  | { event: 'plan'; data: PlanPayload }
  | { event: 'token'; data: { text: string } }
  | { event: 'final'; data: FinalPayload }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'done'; data: Record<string, never> };
