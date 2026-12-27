const names = ['first_name', 'last_name', 'phone', 'organization_name', 'links', 'business_type', 'business_id', 'legal_address']

export function applicationFrom(form: FormData) {
  const details: Record<string, string | boolean> = { consent: form.get('consent') === 'on' }
  for (const name of names) {
    const value = form.get(name)
    if (typeof value === 'string') details[name] = value
  }
  return details
}
