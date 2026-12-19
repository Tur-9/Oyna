import { t } from '../../shared/i18n'

/** Shows where the visitor is on the way to a reservation. */
export function BookingSteps({ current }: { current: 1 | 2 | 3 }) {
  const steps = [t("Choose a time"), t("Check"), t("Booked")]
  return <ol className="booking-steps" aria-label={t("Booking steps")}>
    {steps.map((step, index) => <li key={step} className={index + 1 < current || current === 3 ? 'is-done' : ''} aria-current={index + 1 === current ? 'step' : undefined}>
      <span aria-hidden="true">{index + 1 < current || current === 3 ? '✓' : index + 1}</span>{step}
    </li>)}
  </ol>
}
