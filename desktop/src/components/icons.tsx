// Small line icons for compact toolbars (they follow the text color). Every button that shows
// one also has a tooltip and an accessible name (Toolbar's 4th item).
import type { ReactNode } from "react";

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden className="block">
      {children}
    </svg>
  );
}

export const icons = {
  plus: <Icon><path d="M8 3v10M3 8h10" /></Icon>,
  minus: <Icon><path d="M3 8h10" /></Icon>,
  edit: <Icon><path d="M10.5 2.5l3 3L6 13H3v-3z" /><path d="M9 4l3 3" /></Icon>,
  trash: <Icon><path d="M2.5 4.5h11M6 4.5V3h4v1.5M4 4.5l.7 9h6.6l.7-9" /></Icon>,
  flag: <Icon><path d="M3.5 14V2.5M3.5 3h8l-1.8 3 1.8 3h-8" /></Icon>,
  up: <Icon><path d="M8 13V3M4 7l4-4 4 4" /></Icon>,
  down: <Icon><path d="M8 3v10M4 9l4 4 4-4" /></Icon>,
  refresh: <Icon><path d="M13 8a5 5 0 1 1-1.5-3.5" /><path d="M13 2.5V5h-2.5" /></Icon>,
  external: <Icon><path d="M9 2.5h4.5V7M13.5 2.5L7.5 8.5M12 9.5v3.5h-9.5V3.5H6" /></Icon>,
  import: <Icon><path d="M8 2.5v7M5 6.5l3 3 3-3" /><path d="M2.5 10.5v3h11v-3" /></Icon>,
  school: <Icon><path d="M1.5 6L8 3l6.5 3L8 9z" /><path d="M4.5 7.5v3.2c1 .9 2.2 1.3 3.5 1.3s2.5-.4 3.5-1.3V7.5M14.5 6v4" /></Icon>,
  // Word's bullet list: three dots, each with a line
  bullets: <Icon><path d="M6.5 4h7M6.5 8h7M6.5 12h7" /><circle cx="3" cy="4" r=".9" fill="currentColor" /><circle cx="3" cy="8" r=".9" fill="currentColor" /><circle cx="3" cy="12" r=".9" fill="currentColor" /></Icon>,
  chevron: <Icon><path d="M4 6l4 4 4-4" /></Icon>, // points down (rotate for up)
  // a magnifier with branches: "find related"
  explore: <Icon><circle cx="6.5" cy="6.5" r="3.8" /><path d="M9.3 9.3l4.2 4.2" /><path d="M6.5 4.8v3.4M4.8 6.5h3.4" /></Icon>,
  // lines of text with a spark: "Claude summarizes"
  summary: <Icon><path d="M2.5 4h7M2.5 7.5h7M2.5 11h5" /><path d="M12.5 8.5l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6z" /></Icon>,
  bookmark: <Icon><path d="M4 2.5h8v11l-4-3-4 3z" /></Icon>,
  bookmarked: <Icon><path d="M4 2.5h8v11l-4-3-4 3z" fill="currentColor" /></Icon>,
  close: <Icon><path d="M4.5 4.5l7 7M11.5 4.5l-7 7" /></Icon>,
  review: <Icon><rect x="2.5" y="3" width="11" height="10.5" rx="1.5" /><path d="M2.5 6.5h11M5.5 1.5v3M10.5 1.5v3M5.5 10l1.5 1.5 3-3" /></Icon>,
};
