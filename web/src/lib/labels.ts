/** Friendly progress text for LangGraph node names streamed as `status` events. */
const LABELS: Record<string, string> = {
  ingest: 'Reading your message',
  router: 'Understanding what you need',
  profile_extract: 'Picking out your background and goals',
  update_memory: 'Updating your profile',
  intake_ask: 'Working out what to ask next',
  retrieve: 'Searching the course catalog',
  plan_path: 'Building your learning path',
  compose: 'Writing the answer',
  offtopic_reply: 'Writing the answer',
  smalltalk_reply: 'Writing the answer',
  link_guard: 'Checking every link and course name',
  finalize: 'Finishing up',
};

export function statusLabel(node: string): string {
  return LABELS[node] ?? 'Working on it';
}

/** The 6 backgrounds from the portal catalog. `value` is sent as the user's message. */
export const BACKGROUND_CHIPS: { label: string; value: string; icon: string; hint: string }[] = [
  { icon: '👩‍💻', hint: 'Backend, full-stack, apps', label: 'Software developer', value: 'I am a software developer (backend, full-stack or app developer).' },
  { icon: '🗄️', hint: 'SQL, pipelines, reporting', label: 'Data engineer / BI / DBA', value: 'I work as a data engineer / BI / DBA (SQL, pipelines, warehouses, reporting).' },
  { icon: '📋', hint: 'Requirements and roadmaps', label: 'Business analyst / product manager', value: 'I am a business analyst / product manager.' },
  { icon: '🏛️', hint: 'Cloud, integration, Salesforce', label: 'Solution / enterprise / CRM architect', value: 'I am a solution / enterprise / CRM architect (cloud, integration or Salesforce).' },
  { icon: '🤝', hint: 'Customer-facing technical', label: 'Consultant / solutions engineer', value: 'I am a consultant / solutions engineer (customer-facing technical role).' },
  { icon: '🎓', hint: 'New to professional coding', label: 'Student / career switcher', value: 'I am a student or career switcher with little or no professional coding experience.' },
];

const MISSING: Record<string, string> = {
  background: 'your background',
  goal: 'your goal',
  hours_per_week: 'hours per week',
  hours: 'hours per week',
  years_experience: 'years of experience',
  skills: 'skills',
};
export function missingLabel(k: string): string {
  return MISSING[k] ?? k.replace(/_/g, ' ');
}
