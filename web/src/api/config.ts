/** API base resolution: ?api= query param (widget iframe) > VITE_API_BASE > "/api" (dev proxy). */
function clean(v: string): string {
  return v.replace(/\/+$/, '');
}

export function resolveApiBase(search: string = typeof location === 'undefined' ? '' : location.search): string {
  const q = new URLSearchParams(search).get('api');
  if (q && /^https?:\/\//i.test(q)) return clean(q);
  const env = import.meta.env.VITE_API_BASE as string | undefined;
  return clean(env && env.length > 0 ? env : '/api');
}
