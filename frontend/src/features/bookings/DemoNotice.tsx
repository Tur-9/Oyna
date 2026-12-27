import { t } from '../../shared/i18n'

export function DemoNotice() {
  return <p className="message demo-notice">
    <strong>{t("DEMO")}</strong> {t("This is a test booking in Oyna. No money is charged, and it is not a confirmation from the real venue.")}
  </p>
}
