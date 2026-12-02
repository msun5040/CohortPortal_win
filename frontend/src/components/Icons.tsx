interface Props { size?: number }

const base = (size: number) => ({
  width: size, height: size, viewBox: '0 0 16 16',
  fill: 'none', stroke: 'currentColor', strokeWidth: 1.6,
  strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
})

export const ChevronRight = ({ size = 13 }: Props) => (
  <svg {...base(size)} className="facet-chevron-svg"><path d="M6 3.5 10.5 8 6 12.5" /></svg>
)
export const Check = ({ size = 11 }: Props) => (
  <svg {...base(size)} strokeWidth={2.4}><path d="M3 8.5 6.2 11.5 13 4.5" /></svg>
)
export const Close = ({ size = 13 }: Props) => (
  <svg {...base(size)}><path d="M4 4l8 8M12 4l-8 8" /></svg>
)
export const Download = ({ size = 14 }: Props) => (
  <svg {...base(size)}><path d="M8 2.5v8M4.5 7.5 8 11l3.5-3.5M2.5 13h11" /></svg>
)
export const Code = ({ size = 14 }: Props) => (
  <svg {...base(size)}><path d="M5.5 4 2 8l3.5 4M10.5 4 14 8l-3.5 4" /></svg>
)
export const Save = ({ size = 14 }: Props) => (
  <svg {...base(size)}><path d="M3 3h8l2 2v8H3zM5.5 3v3.5h5V3M5.5 13v-3.5h5V13" /></svg>
)
export const Filter = ({ size = 14 }: Props) => (
  <svg {...base(size)}><path d="M2 4h12M4.5 8h7M6.5 12h3" /></svg>
)
export const Shield = ({ size = 13 }: Props) => (
  <svg {...base(size)}><path d="M8 2 3 4v4c0 3 2.2 5.2 5 6 2.8-.8 5-3 5-6V4z" /></svg>
)
export const Sun = ({ size = 15 }: Props) => (
  <svg {...base(size)}><circle cx="8" cy="8" r="3" /><path d="M8 1v1.5M8 13.5V15M15 8h-1.5M2.5 8H1M12.9 3.1l-1 1M4.1 11.9l-1 1M12.9 12.9l-1-1M4.1 4.1l-1-1" /></svg>
)
export const Moon = ({ size = 15 }: Props) => (
  <svg {...base(size)}><path d="M13 9.5A5.5 5.5 0 0 1 6.5 3a5.5 5.5 0 1 0 6.5 6.5" /></svg>
)
export const Menu = ({ size = 16 }: Props) => (
  <svg {...base(size)}><path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11" /></svg>
)
