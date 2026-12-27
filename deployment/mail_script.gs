// Sends Oyna's codes from the Google account that deploys this script.
// Project Settings > Script Properties: OYNA_MAIL_KEY = the same long random string as on Render.
// Deploy > New deployment > Web app: Execute as "Me", Who has access "Anyone".
function doPost(e) {
  const key = PropertiesService.getScriptProperties().getProperty('OYNA_MAIL_KEY')
  const data = JSON.parse(e.postData.contents)
  if (!key || key.length < 32 || data.key !== key) return reply({ ok: false })
  if (!/^[^\s,;<>]+@[^\s,;<>]+$/.test(data.to)) return reply({ ok: false })
  MailApp.sendEmail({ to: data.to, subject: data.subject, body: data.text, name: 'Oyna' })
  return reply({ ok: true })
}

function reply(body) {
  return ContentService.createTextOutput(JSON.stringify(body)).setMimeType(ContentService.MimeType.JSON)
}

// Run once from the editor to grant the permission to send mail.
function authorize() {
  MailApp.getRemainingDailyQuota()
}
