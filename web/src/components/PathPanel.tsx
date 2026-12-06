import { lazy, Suspense, useState } from 'react';
import type { AdvisorClient, LearningPath, ProfileSummary } from '../api';
import { missingLabel } from '../lib/labels';
import type { PlanState } from '../state/useAdvisor';

const GraphView = lazy(() => import('./GraphView'));

function weeksText([a, b]: [number, number]): string {
  return a === b ? `${a}` : `${a}\u2013${b}`;
}

function humanize(id: string, known: ProfileSummary | null, path: LearningPath | null): string {
  const k = known?.known_programs.find((p) => p.id === id);
  if (k) return k.name;
  const s = path?.steps.find((p) => p.program_id === id);
  if (s) return s.name;
  return id.replace(/^[a-z]+:/, '').replace(/[-_]/g, ' ');
}

function ProfileBlock({ profile }: { profile: ProfileSummary }) {
  const rows: [string, string | null][] = [
    ['Background', profile.background],
    ['Current role', profile.current_role],
    ['Experience', profile.years_experience !== null ? `${profile.years_experience} years` : null],
    ['Education', profile.education],
    ['Goal', profile.goal],
    ['Time per week', profile.hours_per_week !== null ? `${profile.hours_per_week} h` : null],
    ['Skills', profile.skills.length ? profile.skills.join(', ') : null],
    ['Already done', profile.known_programs.length ? profile.known_programs.map((p) => p.name).join(', ') : null],
  ];
  const shown = rows.filter((r): r is [string, string] => r[1] !== null && r[1] !== '');
  return (
    <section aria-labelledby="prof-h" data-testid="profile-summary">
      <h3 id="prof-h">What I know about you</h3>
      {shown.length === 0 ? <p className="muted">Nothing yet.</p> : (
        <dl className="kv">
          {shown.map(([k, v]) => (<div key={k}><dt>{k}</dt><dd>{v}</dd></div>))}
        </dl>
      )}
      {profile.missing.length > 0 && (
        <p className="missing" data-testid="missing">Still needed: {profile.missing.map((m) => <span className="pill warnpill" key={m}>{missingLabel(m)}</span>)}</p>
      )}
      <p className="muted small">{profile.consent_stored ? 'Your profile is remembered for next time.' : 'Your profile is not stored between visits.'}</p>
    </section>
  );
}

function PathBlock({ plan, profile }: { plan: PlanState; profile: ProfileSummary | null }) {
  const path = plan.path;
  if (!path) return null;
  return (
    <section aria-labelledby="path-h" data-testid="path-block">
      <h3 id="path-h">{path.role_name ? `Path to ${path.role_name}` : 'Suggested path'}</h3>
      <p className="muted small">{path.reason}</p>
      {path.steps.length === 0 ? <p className="muted">Nothing left to take: you already cover this goal.</p> : (
        <ol className="steps">
          {path.steps.map((s) => (<li key={`${s.order}-${s.program_id}`}><span>{s.name}</span></li>))}
        </ol>
      )}
      <p className="totals" data-testid="path-totals">
        {path.portal_weeks && path.portal_weeks[1] > 0 && <><strong>{weeksText(path.portal_weeks)} weeks</strong> as the portal plans it (for 3&ndash;5 hours a week)</>}
        {path.estimated_weeks && <>{path.portal_weeks ? ' · ' : ''}roughly <strong>{weeksText(path.estimated_weeks)} weeks</strong> at your pace (rough estimate)</>}
      </p>
      {path.tier_suggestion && (
        <p className="tier">Suggested plan: <strong>{path.tier_suggestion.name}</strong> (~{weeksText(path.tier_suggestion.weeks)} weeks)</p>
      )}
      {path.prerequisites.length > 0 && (
        <>
          <h4>Optional prerequisites</h4>
          <ul className="plain">{path.prerequisites.map((p) => <li key={p.program_id}>{p.name}</li>)}</ul>
        </>
      )}
      {path.skipped.length > 0 && (
        <>
          <h4>Skipped</h4>
          <ul className="plain">{path.skipped.map((s) => <li key={s.id}>{humanize(s.id, profile, path)}: <span className="muted">{s.reason}</span></li>)}</ul>
        </>
      )}
      {path.warnings.length > 0 && (
        <ul className="warnings" aria-label="Warnings">{path.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
      )}
      {path.order_notes.length > 0 && <ul className="plain muted small">{path.order_notes.map((w, i) => <li key={i}>{w}</li>)}</ul>}
    </section>
  );
}

interface Props {
  plan: PlanState | null;
  profile: ProfileSummary | null;
  client: AdvisorClient;
  studentId: string;
  threadId: string;
  version: number;
}

export function PathPanel({ plan, profile, client, studentId, threadId, version }: Props) {
  const [tab, setTab] = useState<'path' | 'graph'>('path');
  return (
    <aside className="panel" aria-label="Your learning path">
      <h2>Your learning path</h2>
      <div role="tablist" aria-label="Path views" className="tabs">
        <button role="tab" id="tab-path" aria-selected={tab === 'path'} aria-controls="tabp-path" tabIndex={tab === 'path' ? 0 : -1} onClick={() => setTab('path')}
          onKeyDown={(e) => { if (e.key === 'ArrowRight') setTab('graph'); }}>Path</button>
        <button role="tab" id="tab-graph" aria-selected={tab === 'graph'} aria-controls="tabp-graph" tabIndex={tab === 'graph' ? 0 : -1} onClick={() => setTab('graph')}
          onKeyDown={(e) => { if (e.key === 'ArrowLeft') setTab('path'); }}>Graph</button>
      </div>
      {tab === 'path' ? (
        <div role="tabpanel" id="tabp-path" aria-labelledby="tab-path">
          {!plan && !profile && <p className="muted" data-testid="path-empty">Your path will appear here once the advisor knows your background and goal.</p>}
          {profile && <ProfileBlock profile={profile} />}
          {plan && <PathBlock plan={plan} profile={profile} />}
        </div>
      ) : (
        <div role="tabpanel" id="tabp-graph" aria-labelledby="tab-graph">
          <Suspense fallback={<p className="muted">Loading graph...</p>}>
            <GraphView client={client} studentId={studentId} threadId={threadId} version={version} />
          </Suspense>
        </div>
      )}
    </aside>
  );
}
