export function Arrow({ diagonal = false }: { diagonal?: boolean }) {
  return <svg className="arrow" aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square">
    <path d={diagonal ? 'M6 18 18 6M8 6h10v10' : 'M4 12h15M13 6l6 6-6 6'} />
  </svg>
}
