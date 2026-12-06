import type { RecommendationCard } from '../api';
import { safeHttpUrl } from '../lib/markdown';

function ExtLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  const safe = safeHttpUrl(href);
  if (!safe) return <span className={className}>{children}</span>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer" className={className}>
      {children}
    </a>
  );
}

const wk = ([a, b]: [number, number]) => (a === b ? `${a}` : `${a}\u2013${b}`);

export function RecommendationCardView({ card, optionalPrereq = false }: { card: RecommendationCard; optionalPrereq?: boolean }) {
  const title = card.kind === 'course' && card.course_name ? card.course_name : card.name;
  const evidence = card.evidence.length > 0 ? card.evidence : card.why.map((t) => ({ kind: '', text: t }));
  const headingId = `card-${card.program_id}-${card.order}-${optionalPrereq ? 'p' : 'r'}`.replace(/[^a-z0-9-]/gi, '-');
  return (
    <article className="rec" aria-labelledby={headingId} data-testid="rec-card">
      <header>
        <span className="rec-order" aria-hidden="true">{card.order}</span>
        <div className="rec-title">
          <h3 id={headingId}>{title}</h3>
          {card.kind === 'course' && <p className="sub">in {card.name}</p>}
        </div>
        <span className="badge level">{card.level}</span>
        {(card.prerequisite || optionalPrereq) && <span className="badge warn">Prerequisite</span>}
      </header>
      <ul className="stats" aria-label="Program facts">
        {card.portal_weeks && <li><strong>{wk(card.portal_weeks)} weeks</strong>{' '}<span>Portal duration (3&ndash;5 h/week)</span></li>}
        {card.estimated_weeks !== null && <li><strong>~{wk(card.estimated_weeks)} weeks</strong>{' '}<span>at your pace (rough estimate)</span></li>}
      </ul>
      {evidence.length > 0 && (
        <>
          <h4>Why this matches you</h4>
          <ul className="why">
            {evidence.map((e, i) => (
              <li key={i}>
                {e.kind && <span className="kind">{e.kind.replace(/_/g, ' ')}</span>} {e.text}
              </li>
            ))}
          </ul>
        </>
      )}
      {card.courses.length > 0 && (
        <>
          <h4>Courses</h4>
          <ol className="courses">
            {card.courses.map((c) => (
              <li key={c.id} value={c.number}>{c.name}</li>
            ))}
          </ol>
        </>
      )}
      {(card.guides.length > 0 || card.books.length > 0) && (
        <ul className="chips-row" aria-label="Free guides and books">
          {card.guides.map((g) => (
            <li key={g.id}><ExtLink href={g.url} className="pill">Free guide: {g.name}</ExtLink></li>
          ))}
          {card.books.map((b) => (
            <li key={b.id}><ExtLink href={b.url} className="pill">Book: {b.name}</ExtLink></li>
          ))}
        </ul>
      )}
      <footer>
        <ExtLink href={card.link} className="btn cta">Open in portal<span className="sr-only"> (opens in a new tab): {title}</span></ExtLink>
        {card.breadcrumb && <p className="crumb" data-testid="breadcrumb">{card.breadcrumb}</p>}
      </footer>
    </article>
  );
}

export function Recommendations({ cards, prerequisites }: { cards: RecommendationCard[]; prerequisites: RecommendationCard[] }) {
  if (cards.length === 0 && prerequisites.length === 0) return null;
  return (
    <section className="recs" aria-label="Recommended programs">
      {cards.map((c) => <RecommendationCardView key={`${c.program_id}-${c.order}`} card={c} />)}
      {prerequisites.length > 0 && (
        <>
          <h3 className="recs-sub">Optional prerequisites the advisor suggests</h3>
          {prerequisites.map((c) => <RecommendationCardView key={`p-${c.program_id}-${c.order}`} card={c} optionalPrereq />)}
        </>
      )}
    </section>
  );
}
