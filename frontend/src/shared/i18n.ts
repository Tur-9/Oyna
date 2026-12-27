import { translations } from './translations'

export type Language = 'en' | 'ru' | 'kk'
const valid = (value: string | null | undefined): value is Language => value === 'en' || value === 'ru' || value === 'kk'

function initial(): Language {
  if (typeof window === 'undefined') return 'en'
  try {
    const value = localStorage.getItem('oyna-language')
    if (valid(value)) return value
  } catch { /* fall through to the browser's languages */ }
  return navigator.languages.map(tag => tag.slice(0, 2).toLowerCase()).find(valid) ?? 'en'
}

let active = initial()

export const language = () => active

export function changeLanguage(value: Language) {
  active = value
  try { localStorage.setItem('oyna-language', value) } catch { /* the current tab keeps its preference */ }
}

export const locale = () => ({ en: 'en-GB', ru: 'ru-KZ', kk: 'kk-KZ' })[active]
/** Chrome ships no Kazakh number data, so digits are grouped the Russian way, which is the same. */
export const numberLocale = () => active === 'kk' ? 'ru-KZ' : locale()

const kazakhMonths = ['қаң.', 'ақп.', 'нау.', 'сәу.', 'мам.', 'мау.', 'шіл.', 'там.', 'қыр.', 'қаз.', 'қар.', 'жел.']
const kazakhDays = ['жс', 'дс', 'сс', 'ср', 'бс', 'жм', 'сб']

/** Chrome prints Kazakh dates as "M12 20, Sun". Keep the local order and put real names in. */
export function formatDate(value: Date, options: Intl.DateTimeFormatOptions) {
  const format = new Intl.DateTimeFormat(active === 'kk' ? 'ru-KZ' : locale(), options)
  if (active !== 'kk') return format.format(value)
  const [year, month, day] = new Intl.DateTimeFormat('en-CA', { timeZone: options.timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(value).split('-').map(Number)
  return format.formatToParts(value).map(part => {
    if (part.type === 'month' && /\D/.test(part.value)) return kazakhMonths[month - 1]
    if (part.type === 'weekday') return kazakhDays[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
    return part.type === 'literal' ? part.value.replace('г.', 'ж.') : part.value
  }).join('')
}

export function t(key: string) {
  if (active === 'en' || !key) return key
  const index = active === 'ru' ? 0 : 1
  if (Object.hasOwn(translations, key)) return translations[key][index]
  const trimmed = key.trim()
  return Object.hasOwn(translations, trimmed) ? key.replace(trimmed, () => translations[trimmed][index]) : key
}

// Russian needs three forms: 1 матч, 2 матча, 5 матчей.
const russianForms: Record<string, readonly [string, string, string]> = {
  match: ['матч', 'матча', 'матчей'],
  member: ['участник', 'участника', 'участников'],
  person: ['человек', 'человека', 'человек'],
  player: ['игрок', 'игрока', 'игроков'],
  team: ['команда', 'команды', 'команд'],
  venue: ['площадка', 'площадки', 'площадок'],
  review: ['отзыв', 'отзыва', 'отзывов'],
  'places left': ['свободное место', 'свободных места', 'свободных мест'],
}

export function counted(value: number, one: string, many: string) {
  const forms = active === 'ru' ? russianForms[one] : undefined
  if (!forms) return `${value} ${t(value === 1 ? one : many)}`
  const rule = new Intl.PluralRules('ru').select(value)
  return `${value} ${forms[rule === 'one' ? 0 : rule === 'few' ? 1 : 2]}`
}

export function dateTime(value: string, options: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeStyle: 'short' }) {
  return formatDate(new Date(value), { ...options, timeZone: 'Asia/Almaty' })
}

export function tf(key: string, ...values: unknown[]) {
  return t(key).replace(/\{(\d+)\}/g, (_, index) => String(values[Number(index)] ?? ''))
}

export function localizedError(message: string, code: string) {
  if (active === 'en') return message
  const translated = t(message)
  if (translated !== message) return translated
  if (code === 'RATE_LIMITED') return t('Too many requests. Try again shortly.')
  if (code === 'NOT_FOUND' || code === 'VALIDATION_ERROR' || code === 'FORBIDDEN' || code === 'AUTH_REQUIRED') {
    return t({
      NOT_FOUND: 'This resource could not be found.',
      VALIDATION_ERROR: 'Check the information you entered.',
      FORBIDDEN: 'You do not have permission to perform this action.',
      AUTH_REQUIRED: 'Authentication credentials were not provided.',
    }[code])
  }
  return t('Could not complete this action.')
}

export function validateMessage(message: string) {
  const localized = t(message)
  if (localized !== message || active === 'en' || /^\d+$/.test(message)) return localized
  return t('Check the information you entered.')
}
