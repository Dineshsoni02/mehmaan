/** Hand-drawn 24 px line icons, one stroke weight. Decorative: the control that holds
 *  one carries the label. */
const paths = {
  close: "M6 6l12 12M18 6L6 18",
  check: "M5 12.5l4.5 4.5L19 7.5",
  plus: "M12 5v14M5 12h14",
  up: "M6 15l6-6 6 6",
  minus: "M5 12h14",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20",
  filter: "M4 7h16M7 12h10M10 17h4",
  alert: "M12 4l9 16H3zM12 10v4M12 17v.2",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 7.8v.2",
  theme: "M12 4a8 8 0 1 0 0 16zM12 4a8 8 0 0 1 0 16",
  book: "M12 6.5C10 5 7.5 4.5 4 4.5v13c3.5 0 6 .5 8 2 2-1.5 4.5-2 8-2v-13c-3.5 0-6 .5-8 2zM12 6.500v13",
  table: "M3 8h18M5 8l1-3h12l1 3M7 8v11M17 8v11",
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 18h2v2h-2zM18 14h2M14 18v2",
  out: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  edit: "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3",
  print: "M7 9V4h10v5M6 17H4v-8h16v8h-2M7 14h10v6H7z",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.500h4",
  mute: "M6 16V11a6 6 0 0 1 9-5.200M18 11v5l1.5 2H8M10 20.500h4M4 4l16 16",
  orders: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  cog: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.600l2.1 2.100M16.3 16.300l2.1 2.100M5.6 18.400l2.1-2.100M16.3 7.700l2.1-2.1",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3.5 2",
  pan: "M4 11h12a0 0 0 0 1 0 0 6 6 0 0 1-12 0zM16 12h5M8 4c-1 1.5 1 2.5 0 4M12 4c-1 1.5 1 2.5 0 4",
  tray: "M3 17h18M5 17a7 7 0 0 1 14 0M12 10V8M10.5 8h3M4 20h16",
  offline: "M4 9a12 12 0 0 1 4-2.500M12 5.500A12 12 0 0 1 20 9M7 13a7 7 0 0 1 3-1.700M17 13a7 7 0 0 0-2-1.300M12 18v.2M4 4l16 16",
  undo: "M8 5L4 9l4 4M4 9h10a5 5 0 0 1 0 10h-4",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  command: "M5 6l5 6-5 6M12 18h7",
  hand: "M8 12V6a1.5 1.5 0 0 1 3 0v5M11 11V4.500a1.5 1.5 0 0 1 3 0V11M14 11V6a1.5 1.5 0 0 1 3 0v8a6 6 0 0 1-6 6c-3 0-4.5-1.5-6-4l-1.5-2.800a1.4 1.4 0 0 1 2.4-1.400L8 14",
  chat: "M4 5h16v11H11l-5 4v-4H4zM8.5 10.500h.1M12 10.500h.1M15.5 10.500h.1",
  send: "M4 12L20 5l-5 15-4-6zM11 14l4-4",
  tag: "M4 4h8l8 8-8 8-8-8zM8.500 8.500h.1",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v5M16 3v5M8 14h3M13 14h3M8 17h3",
  person: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4.500 20a7.500 7.500 0 0 1 15 0",
  people: "M9 5a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM2.500 19.500a6.500 6.500 0 0 1 13 0M16 5.500a3.500 3.500 0 0 1 0 6.500M17.500 14a6.500 6.500 0 0 1 4 5.500",
  chart: "M4 20h16M7 20v-7M12 20V5M17 20v-10",
  more: "M4 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0M11 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0M18 12a1 1 0 1 0 2 0a1 1 0 1 0-2 0",
  right: "M9 6l6 6-6 6",
  download: "M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14",
  trash: "M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13M10.500 11v5M13.500 11v5",
} as const;

export type IconName = keyof typeof paths;

export function Icon({
  name,
  size = 24,
  className = "",
}: {
  name: IconName;
  size?: number;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path d={paths[name]} />
    </svg>
  );
}
