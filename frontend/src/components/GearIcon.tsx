/**
 * GearIcon - the mark of a technical jalon (docs/42), on the roadmap, in the
 * jalon window and in the reporting list. Not a pill, not a stripe: the line
 * stays a line of text.
 */
export default function GearIcon({ title }: { title?: string }) {
  return (
    <svg className="rmv-gear" width="11" height="11" viewBox="0 0 16 16" aria-hidden={title ? undefined : true}
         role={title ? "img" : undefined} aria-label={title}>
      <path fill="currentColor" d="M9.4 1l.4 1.9c.5.2 1 .5 1.4.8l1.8-.7 1.4 2.4-1.5 1.3c.1.5.1 1.1 0 1.6l1.5 1.3-1.4 2.4-1.8-.7c-.4.3-.9.6-1.4.8L9.4 15H6.6l-.4-1.9c-.5-.2-1-.5-1.4-.8l-1.8.7-1.4-2.4 1.5-1.3a4.7 4.7 0 010-1.6L1.6 6.4 3 4l1.8.7c.4-.3.9-.6 1.4-.8L6.6 1h2.8zM8 5.5a2.5 2.5 0 100 5 2.5 2.5 0 000-5z" />
    </svg>
  );
}

