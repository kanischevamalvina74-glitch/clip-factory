// Набор иконок 16×16, линия 1.5 px. Нарисованы для Clip Factory, без сторонних наборов.
type P = { size?: number; className?: string; title?: string };

const paths: Record<string, React.ReactNode> = {
  series: (
    <>
      <rect x="2" y="2.5" width="5" height="5" rx="1" />
      <rect x="9" y="2.5" width="5" height="5" rx="1" />
      <rect x="2" y="9.5" width="5" height="5" rx="1" />
      <rect x="9" y="9.5" width="5" height="5" rx="1" />
    </>
  ),
  skills: (
    <>
      <path d="M9.2 1.8 3.6 9h4l-1 5.2L12.4 7h-4z" />
    </>
  ),
  storyboard: (
    <>
      <rect x="1.8" y="2.5" width="12.4" height="11" rx="1.5" />
      <path d="M1.8 6h12.4M1.8 9.8h12.4M5.4 2.5v11" />
    </>
  ),
  templates: (
    <>
      <rect x="2" y="2" width="12" height="12" rx="1.5" />
      <path d="M2 6h12M6 6v8" />
    </>
  ),
  character: (
    <>
      <circle cx="8" cy="4.6" r="2.6" />
      <path d="M3.2 14.5c.4-3 2.3-4.8 4.8-4.8s4.4 1.8 4.8 4.8" />
    </>
  ),
  voice: (
    <>
      <rect x="6" y="1.8" width="4" height="8" rx="2" />
      <path d="M3.5 7.8a4.5 4.5 0 0 0 9 0M8 12.4v2" />
    </>
  ),
  myvoice: (
    <>
      <circle cx="6" cy="5" r="2.4" />
      <path d="M1.8 14.2c.4-2.8 2-4.3 4.2-4.3s3.8 1.5 4.2 4.3M11 3.6a3 3 0 0 1 0 3.8M12.9 2a5.4 5.4 0 0 1 0 7" />
    </>
  ),
  brand: (
    <>
      <path d="M8 1.8 14.2 8 8 14.2 1.8 8z" />
      <circle cx="8" cy="8" r="1.6" />
    </>
  ),
  settings: (
    <>
      <path d="M2 4.5h7M12 4.5h2M2 11.5h2M7 11.5h7" />
      <circle cx="10.5" cy="4.5" r="1.6" />
      <circle cx="5.5" cy="11.5" r="1.6" />
    </>
  ),
  back: <path d="M9.5 3.5 5 8l4.5 4.5" />,
  up: <path d="M4 9.5 8 5.5l4 4" />,
  down: <path d="M4 6.5 8 10.5l4-4" />,
  close: <path d="M4 4l8 8M12 4l-8 8" />,
  plus: <path d="M8 3v10M3 8h10" />,
  send: <path d="M2.5 8h9M8 4l4 4-4 4" />,
  play: <path d="M5 3.5v9l7-4.5z" />,
  record: <circle cx="8" cy="8" r="4" fill="currentColor" />,
  stop: <rect x="4" y="4" width="8" height="8" rx="1" fill="currentColor" />,
  pause: <path d="M5.5 3.5v9M10.5 3.5v9" />,
  eye: (
    <>
      <path d="M1.8 8S4 3.8 8 3.8 14.2 8 14.2 8 12 12.2 8 12.2 1.8 8 1.8 8z" />
      <circle cx="8" cy="8" r="1.8" />
    </>
  ),
  eyeOff: (
    <>
      <path d="M1.8 8S4 3.8 8 3.8 14.2 8 14.2 8 12 12.2 8 12.2 1.8 8 1.8 8z" />
      <path d="M2.5 13.5l11-11" />
    </>
  ),
  head: <ellipse cx="8" cy="8" rx="4.6" ry="5.4" />,
  eyes: (
    <>
      <path d="M1.8 8S4 4.6 8 4.6 14.2 8 14.2 8 12 11.4 8 11.4 1.8 8 1.8 8z" />
      <circle cx="8" cy="8" r="1.4" />
    </>
  ),
  mouth: <path d="M3 6.8c1.4 2.6 3 3.4 5 3.4s3.6-.8 5-3.4" />,
  hair: <path d="M3 10.5C3 5.6 5.2 3 8 3s5 2.6 5 7.5M5.2 10c.3-2.6 1.3-4 2.8-4.6M10.8 10c-.3-2.6-1.3-4-2.8-4.6" />,
  body: (
    <>
      <circle cx="8" cy="3" r="1.6" />
      <path d="M8 5.5v5M4.5 7l3.5-1.2L11.5 7M6 14.5 8 10.5l2 4" />
    </>
  ),
  clothes: <path d="M5.5 2.5 2 4.6l1.3 3 1.7-.8v6.7h6V6.8l1.7.8L14 4.6l-3.5-2.1c-.4 1.2-1.3 1.9-2.5 1.9S5.9 3.7 5.5 2.5z" />,
  accessories: (
    <>
      <circle cx="4.5" cy="9" r="2.5" />
      <circle cx="11.5" cy="9" r="2.5" />
      <path d="M7 9c.6-.5 1.4-.5 2 0M2 9 1.5 6.5M14 9l.5-2.5" />
    </>
  ),
  camera: (
    <>
      <path d="M2 5.2h2.6L6 3.5h4l1.4 1.7H14v7.3H2z" />
      <circle cx="8" cy="8.6" r="2.3" />
    </>
  ),
  save: <path d="M3 2.5h8l2 2v9H3zM5.5 2.5v3.5h5V2.5M5.5 13.5V9.5h5v4" />,
  trash: <path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 9h5.8l.6-9" />,
  duplicate: (
    <>
      <rect x="5.5" y="5.5" width="8" height="8" rx="1" />
      <path d="M3.5 10.5h-1v-8h8v1" />
    </>
  ),
  wave: <path d="M5.5 8.5V4.2a1 1 0 0 1 2 0V8M7.5 7.5V3a1 1 0 0 1 2 0v4.5M9.5 7.5v-3a1 1 0 0 1 2 0V10c0 2.5-1.6 4-3.8 4-1.7 0-2.8-.8-3.6-2.3L2.7 9.2a1 1 0 0 1 1.7-1l1.1 1.3" />,
  sparkle: <path d="M8 2v3M8 11v3M2 8h3M11 8h3M4 4l1.8 1.8M10.2 10.2 12 12M12 4l-1.8 1.8M5.8 10.2 4 12" />,
  render: (
    <>
      <rect x="2" y="3" width="12" height="10" rx="1.5" />
      <path d="M6.5 6v4l3.5-2z" />
    </>
  ),
  download: <path d="M8 2.5v8M4.5 7 8 10.5 11.5 7M2.5 13.5h11" />,
  music: (
    <>
      <path d="M6 12V3.5l7-1.5V10.5" />
      <circle cx="4.5" cy="12" r="1.6" />
      <circle cx="11.5" cy="10.5" r="1.6" />
    </>
  ),
  cursor: <path d="M3.5 2.5 12.5 7l-4 1.5L7 12.5z" />,
  more: (
    <>
      <circle cx="3.5" cy="8" r="0.9" fill="currentColor" />
      <circle cx="8" cy="8" r="0.9" fill="currentColor" />
      <circle cx="12.5" cy="8" r="0.9" fill="currentColor" />
    </>
  ),
  regenerate: <path d="M13 8a5 5 0 0 1-8.6 3.5M3 8a5 5 0 0 1 8.6-3.5M11.6 1.8v2.7H8.9M4.4 14.2v-2.7h2.7" />,
  reset: <path d="M3 8a5 5 0 1 0 1.6-3.7M3 2.5v2.8h2.8" />,
  videos: (
    <>
      <rect x="2.5" y="1.8" width="7" height="12.4" rx="1.6" />
      <path d="M12 3.5v9M14 5v6" />
      <path d="M5 6.2v3.6L8 8z" />
    </>
  ),
  share: <path d="M8 2v8M5 4.8 8 2l3 2.8M3.5 8.5v4.5a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1V8.5" />,
  phone: (
    <>
      <rect x="4.5" y="1.5" width="7" height="13" rx="1.6" />
      <path d="M7 12.2h2" />
    </>
  ),
  folder: <path d="M2 4.2a1 1 0 0 1 1-1h3.2l1.4 1.6H13a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z" />,
  palette: (
    <>
      <path d="M8 2a6 6 0 1 0 0 12c.9 0 1.3-.6 1.1-1.3-.3-.9.3-1.7 1.2-1.7H12a2 2 0 0 0 2-2A6 6 0 0 0 8 2z" />
      <circle cx="5" cy="7" r=".8" fill="currentColor" />
      <circle cx="8" cy="5" r=".8" fill="currentColor" />
      <circle cx="11" cy="7" r=".8" fill="currentColor" />
    </>
  ),
  brain: <path d="M6 2.5a2 2 0 0 0-2 2 2 2 0 0 0-1.5 3.2A2.2 2.2 0 0 0 4 11.5a2 2 0 0 0 2 2V2.5zM10 2.5a2 2 0 0 1 2 2 2 2 0 0 1 1.5 3.2 2.2 2.2 0 0 1-1.5 3.8 2 2 0 0 1-2 2V2.5zM6 8h1.5M10 8H8.5" />,
  gauge: <path d="M2.5 11a5.5 5.5 0 1 1 11 0M8 11l2.5-3.5M2.5 11h1.5M12 11h1.5" />,
  update: <path d="M13 8a5 5 0 1 1-1.5-3.6M13 2.5v2.8h-2.8M8 5.5V8l1.8 1.2" />,
  check: <path d="M3 8.5 6.5 12 13 4.5" />,
  wrench: <path d="M10.5 2.2a3.2 3.2 0 0 0-3.9 4.3L2.4 10.7a1.4 1.4 0 0 0 2 2l4.2-4.2a3.2 3.2 0 0 0 4.3-3.9l-1.9 1.9-1.6-.4-.4-1.6z" />,
};

export function Icon({ name, size = 16, className, title }: P & { name: keyof typeof paths | string }) {
  return (
    <svg
      className={"ico" + (className ? " " + className : "")}
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={title ? undefined : true}
      role={title ? "img" : undefined}
    >
      {title && <title>{title}</title>}
      {paths[name] ?? null}
    </svg>
  );
}
