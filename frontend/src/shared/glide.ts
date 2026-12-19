const interrupts = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/** iOS-like glide to a section: slow start, long soft landing, and any input from the visitor takes over at once. */
export function glideTo(target: HTMLElement) {
  const from = window.scrollY
  const margin = parseFloat(getComputedStyle(target).scrollMarginTop) || 0
  const end = () => Math.min(target.getBoundingClientRect().top + window.scrollY - margin,
    document.documentElement.scrollHeight - window.innerHeight)
  const duration = Math.min(1400, Math.max(800, Math.abs(end() - from) * 1.3))
  const ease = (x: number) => x < .5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2
  let frame = 0
  let began = 0
  const stop = () => {
    cancelAnimationFrame(frame)
    interrupts.forEach(name => window.removeEventListener(name, stop))
  }
  const step = (now: number) => {
    began ||= now
    const progress = Math.min(1, (now - began) / duration)
    window.scrollTo({ top: from + (end() - from) * ease(progress), behavior: 'instant' })
    if (progress < 1) frame = requestAnimationFrame(step)
    else stop()
  }
  interrupts.forEach(name => window.addEventListener(name, stop, { passive: true }))
  frame = requestAnimationFrame(step)

  // The section comes up to meet the scroll, one row after another
  Array.from(target.children).forEach((row, index) => row.animate(
    [{ opacity: 0, transform: 'translateY(56px)' }, { opacity: 1, transform: 'none' }],
    { duration: 900, delay: duration * .35 + index * 110, easing: 'cubic-bezier(.16, 1, .3, 1)', fill: 'backwards' }))
}
