import { useState } from 'react'
import type { CohortQuery } from '../api/types'

interface Props { query: CohortQuery; count: number }

type Flavor = 'curl' | 'python' | 'r'

const FLAVORS: { id: Flavor; label: string }[] = [
  { id: 'curl', label: 'curl' },
  { id: 'python', label: 'Python' },
  { id: 'r', label: 'R' },
]

/**
 * The same cohort, as code.
 *
 * The point of the portal is that the UI and the API are the same query.
 * Showing the request the current filters produce means a researcher can
 * build a cohort by clicking and then reproduce it in a script without
 * reading a reference page.
 */
export function ApiRecipe({ query, count }: Props) {
  const [flavor, setFlavor] = useState<Flavor>('curl')
  const [copied, setCopied] = useState(false)

  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://portal.example.org'
  const body = JSON.stringify(query, null, 2)
  const snippet = build(flavor, origin, body)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(snippet)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
        <div style={{ display: 'flex', gap: 2 }}>
          {FLAVORS.map((f) => (
            <button
              key={f.id}
              className={`btn btn-sm${flavor === f.id ? ' btn-primary' : ' btn-ghost'}`}
              onClick={() => setFlavor(f.id)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <button className="btn btn-sm" style={{ marginLeft: 'auto' }} onClick={copy}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>

      <pre className="code">{snippet}</pre>

      <p className="muted" style={{ fontSize: 12.5, marginTop: 12, marginBottom: 0 }}>
        Returns the same {count.toLocaleString()} subjects shown here. Create a key
        under Account, then send it as a bearer token — every request is logged
        against the key that made it.
      </p>
    </div>
  )
}

function build(flavor: Flavor, origin: string, body: string): string {
  const url = `${origin}/api/v1/subjects/query`

  if (flavor === 'curl') {
    return `curl -X POST ${url} \\
  -H "Authorization: Bearer $COHORT_PORTAL_KEY" \\
  -H "Content-Type: application/json" \\
  -d '${body.replace(/\n/g, '\n     ')}'`
  }

  if (flavor === 'python') {
    return `import os, requests

response = requests.post(
    "${url}",
    headers={"Authorization": f"Bearer {os.environ['COHORT_PORTAL_KEY']}"},
    json=${body.replace(/\n/g, '\n    ').replace(/true/g, 'True').replace(/false/g, 'False')},
)
response.raise_for_status()
cohort = response.json()

print(cohort["total"], "subjects")
# -> pandas: pd.DataFrame(cohort["subjects"])`
  }

  return `library(httr2)

cohort <- request("${url}") |>
  req_auth_bearer_token(Sys.getenv("COHORT_PORTAL_KEY")) |>
  req_body_raw('${body.replace(/\n/g, ' ')}', "application/json") |>
  req_perform() |>
  resp_body_json()

cat(cohort$total, "subjects\\n")`
}
