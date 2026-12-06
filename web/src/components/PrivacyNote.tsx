export function PrivacyNote({ id }: { id?: string }) {
  return (
    <p className="privacy" id={id}>
      <strong>Privacy:</strong> your text or file is read once to pick out your background and goals. We remove emails and phone numbers first,
      never store the file itself, and never visit LinkedIn links. Nothing is kept between visits unless you tick &ldquo;Remember my profile&rdquo;.
      You can delete everything any time with &ldquo;Forget me&rdquo;.
    </p>
  );
}
