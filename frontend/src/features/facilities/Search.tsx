import { t } from '../../shared/i18n'
import { useId, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { almatyToday, money } from '../../shared/almaty'
import { Field } from '../../shared/Form'
import { useResource } from '../../shared/useResource'
import { gameFormats } from './types'
import type { Sport } from './types'

export const searchKeys = ['q', 'game_format', 'sport', 'listing', 'min_price_kzt', 'max_price_kzt', 'date', 'available', 'sort'] as const

/** Filters most people never need; they stay folded until asked for or already in use. */
export const extraKeys = ['min_price_kzt', 'max_price_kzt', 'available', 'listing', 'sort'] as const
export const phone = () => window.matchMedia('(max-width: 768px)').matches

export function Search({ params, sports, expanded, setExpanded }: {
  params: URLSearchParams
  sports: ReturnType<typeof useResource<Sport[]>>
  expanded: boolean
  setExpanded: (value: boolean) => void
}) {
  const navigate = useNavigate()
  const filterId = useId()
  const [minPrice, setMinPrice] = useState(params.get('min_price_kzt') ?? '')
  const [maxPrice, setMaxPrice] = useState(params.get('max_price_kzt') ?? '')
  const prices = useResource<{ min_price_kzt: number | null; max_price_kzt: number | null }>('/facilities/price-range/')
  const [date, setDate] = useState(params.get('date') ?? '')
  const [availability, setAvailability] = useState(params.get('available') ?? '')
  const [sport, setSport] = useState(params.get('sport') ?? '')
  // Formats such as 5v5 describe football pitches only.
  const footballFormats = !sport || sports.result.status !== 'ready' || sports.result.data.some(item => item.slug === sport && item.has_formats)
  const activeCount = searchKeys.filter(key => key !== 'q' && params.get(key)).length
  const defaults = (name: string) => params.get(name) ?? ''

  const resetTarget = params.get('view') === 'map' ? '/facilities?view=map' : '/facilities'

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = new URLSearchParams()
    if (params.get('view') === 'map') next.set('view', 'map')
    for (const [name, value] of new FormData(event.currentTarget)) {
      const trimmed = String(value).trim()
      if (trimmed && !(name === 'sort' && trimmed === 'recommended')) next.set(name, trimmed)
    }
    if (phone()) setExpanded(false)
    navigate(next.size ? `/facilities?${next}` : '/facilities', { state: { focusCatalogResults: true } })
  }

  return (
    <form className="search-panel catalog-search" onSubmit={submit} onInvalid={event => {
      const input = event.target
      if (!expanded && input instanceof HTMLElement && input.closest('.catalog-filter-content')) {
        setExpanded(true)
        requestAnimationFrame(() => input.focus())
      }
    }} aria-label={t("Find venues")}>
      <div className="catalog-search-row">
        <Field label={t("Search venue")}>{id => <input id={id} name="q" maxLength={120} placeholder={t("Name or address")} defaultValue={defaults('q')} />}</Field>
        <div className="catalog-search-controls">
          <button className="button button-forest" type="submit">{t("Search venues")}</button>
          <button className="button button-outline" type="button" aria-expanded={expanded} aria-controls={filterId} onClick={() => setExpanded(!expanded)}>
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><path d="M4 7h16M4 12h16M4 17h16M8 5v4m7 1v4m-6 1v4" /></svg>
            {t("Advanced filters")}{activeCount > 0 && <span className="filter-count">{activeCount}</span>}
          </button>
        </div>
      </div>
      <div id={filterId} className={`catalog-filter-content ${expanded ? "catalog-filters-open" : ""}`}>
      <div className="search-fields search-primary">
        {footballFormats && <Field label={t("Football format")} help="Shows venues that list their formats.">{id => <select id={id} name="game_format" defaultValue={defaults('game_format')}>
          <option value="">{t("Any format")}</option>
          {gameFormats.map(format => <option key={format}>{format}</option>)}
        </select>}</Field>}
        <Field label={t("Date (Almaty)")}>{id => <input id={id} name="date" type="date" min={almatyToday()} value={date} onChange={event => {
          const next = event.currentTarget.value
          setDate(next)
          if (!next) setAvailability('')
        }} />}</Field>
        <button className="button button-forest" type="submit">{t("Apply filters")}</button>
      </div>
      <div className="search-fields search-extra">
        <Field label={t("Sport")}>{id => <select id={id} name="sport" defaultValue={sport} key={sports.result.status} onChange={event => setSport(event.currentTarget.value)}>
          <option value="">{t("All sports")}</option>
          {defaults('sport') && !(sports.result.status === 'ready' && sports.result.data.some(item => item.slug === defaults('sport'))) && <option value={defaults('sport')}>{t(defaults('sport'))}</option>}
          {sports.result.status === 'ready' && sports.result.data.map(sport => <option value={sport.slug} key={sport.id}>{t(sport.name)}</option>)}
        </select>}</Field>
        <Field label={t("Availability")} help={date ? undefined : "Without a date, today is used."}>{id => <select id={id} name="available" value={availability} onChange={event => {
          const next = event.currentTarget.value
          setAvailability(next)
          if (next && !date) setDate(almatyToday())
        }}>
          <option value="">{t("Any scheduled slots")}</option><option value="true">{t("Has available slots")}</option><option value="false">{t("Fully unavailable")}</option>
        </select>}</Field>
        <Field label={t("Venue type")}>{id => <select id={id} name="listing" defaultValue={defaults('listing')}>
          <option value="">{t("All venues")}</option><option value="online">{t("Online booking")}</option>
        </select>}</Field>
        <Field label={t("Sort by")}>{id => <select id={id} name="sort" defaultValue={defaults('sort')}>
            <option value="recommended">{t("Recommended")}</option><option value="price_asc">{t("Lowest price")}</option>
            <option value="price_desc">{t("Highest price")}</option><option value="name">{t("Venue name")}</option>
          </select>}</Field>
        <PriceSliders range={prices.result.status === 'ready' ? prices.result.data : undefined}
          min={minPrice} max={maxPrice} setMin={setMinPrice} setMax={setMaxPrice} />
      </div>
      {sports.result.status === 'error' && <div className="message message-error" role="alert">
        {t("Filter options could not load.")} <button type="button" className="text-link" onClick={sports.retry}>{t("Retry options")}</button>
      </div>}
      <div className="search-actions">
        <Link className="button button-outline" to={resetTarget} state={{ focusCatalogResults: true }} onClick={event => {
          event.currentTarget.closest('form')?.reset()
          setMinPrice('')
          setMaxPrice('')
          setDate('')
          setAvailability('')
          if (phone()) setExpanded(false)
        }}>{t("Reset filters")}</Link>
      </div>
      </div>
    </form>
  )
}

/** A slider left at its end is no filter, so venues without a published price stay in the results. */
function PriceSliders({ range, min, max, setMin, setMax }: {
  range?: { min_price_kzt: number | null; max_price_kzt: number | null }
  min: string
  max: string
  setMin: (value: string) => void
  setMax: (value: string) => void
}) {
  const id = useId()
  const floor = range?.min_price_kzt ?? 0
  const ceiling = range?.max_price_kzt ?? 0
  // Until the ends are known, a filter taken from the address is kept as it is.
  if (ceiling <= floor) return <>
    {min && <input type="hidden" name="min_price_kzt" value={min} />}
    {max && <input type="hidden" name="max_price_kzt" value={max} />}
  </>
  const clamp = (value: string, unset: number) => value === '' ? unset : Math.min(ceiling, Math.max(floor, Number(value)))
  const low = clamp(min, floor)
  const high = clamp(max, ceiling)
  const step = floor % 100 || ceiling % 100 ? 1 : 100
  const slider = (name: string, label: string, value: number, change: (next: number) => void) => <div className="field price-field">
    <label htmlFor={`${id}-${name}`}>{label}</label>
    <input id={`${id}-${name}`} type="range" min={floor} max={ceiling} step={step} value={value} aria-valuetext={money(value)}
      onChange={event => change(Number(event.currentTarget.value))} />
    <output className="field-hint" htmlFor={`${id}-${name}`}>{money(value)}</output>
  </div>
  return <>
    {slider('min', t("Min hourly price (₸)"), low, next => {
      setMin(next > floor ? String(next) : '')
      if (next > high) setMax(next < ceiling ? String(next) : '')
    })}
    {slider('max', t("Max hourly price (₸)"), high, next => {
      setMax(next < ceiling ? String(next) : '')
      if (next < low) setMin(next > floor ? String(next) : '')
    })}
    {low > floor && <input type="hidden" name="min_price_kzt" value={low} />}
    {high < ceiling && <input type="hidden" name="max_price_kzt" value={high} />}
  </>
}
