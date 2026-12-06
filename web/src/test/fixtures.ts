import type { FinalPayload, RecommendationCard } from '../api';

export const card: RecommendationCard = {
  order: 1, program_id: 'program:python', name: 'Python for AI', level: 'Foundation', hours: 36, estimated_weeks: [5, 8], portal_weeks: [4, 6],
  prerequisite: false, why: ['Part of the portal path'], evidence: [{ kind: 'role_path', text: 'Part of the portal path' }],
  link: 'https://example.org/AIWorld/', breadcrumb: 'Programs → Python for AI',
  courses: [{ id: 'course:1', name: 'Basics', number: 1 }], guides: [{ id: 'guide:py', name: 'Python', url: 'https://example.org/py' }], books: [], kind: 'program',
};

export const finalPayload: FinalPayload = {
  message: 'Here is your path.', intent: 'recommend', phase: 'recommended',
  recommendations: [card], prerequisites: [],
  path: { role_id: 'role:x', role_name: 'ML Engineer', background_id: 'bg:dev', kind: 'curated', reason: 'because', total_hours: 36, estimated_weeks: [5, 8], portal_weeks: [4, 6],
    steps: [{ order: 1, program_id: 'program:python', name: 'Python for AI', hours: 36 }], prerequisites: [], skipped: [{ id: 'program:math', reason: 'known' }],
    warnings: ['careful'], order_notes: [], tier_suggestion: { key: 'm3', name: '3 months', weeks: [5, 8] } },
  profile: { background_id: 'bg:dev', background: 'Software developer', current_role: null, years_experience: 5, education: null, goal_role_id: 'role:x', goal: 'ML Engineer',
    goal_text: null, skills: ['python'], known_programs: [], hours_per_week: 6, preferred_tier: null, linkedin_url: null, consent_stored: false, missing: [] },
  quick_replies: [{ label: 'More', value: 'tell me more' }], guard: {}, returning: false, latency_ms: 10,
};
