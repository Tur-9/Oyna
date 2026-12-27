import { t } from '../../shared/i18n'

export function DemoNotice() {
  return <p className="message demo-notice">
    <strong>{t("DEMO")}</strong> {t("This is a test booking. No money is charged and the venue's operator does not receive or confirm it.")}
  </p>
}
