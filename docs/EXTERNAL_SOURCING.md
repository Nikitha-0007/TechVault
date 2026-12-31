# External candidate sourcing

TechVault **never scrapes** websites, logs in on a recruiter's behalf, or stores third-party credentials of recruiters.
It never creates a candidate profile that did not come from a source URL. Every external record is labelled `EXTERNAL`,
stored apart from internal candidates, and carries its source URL and (for manual import) the lawful basis the recruiter stated.

## Platform status (honest by design)

| Platform | Status shown | What exists |
|---|---|---|
| LinkedIn | Partner Access Required | Search criteria + keyword/Boolean text + official LinkedIn people-search link the recruiter opens with their own login; manual import |
| Naukri | Partner Access Required | Search criteria text for use inside the recruiter's own Resdex account; manual import |
| Internshala | Not Supported | Criteria generation, manual import (no public candidate-search API exists) |
| Wellfound | Not Supported | Criteria generation, manual import |
| Licensed provider API | Available → Authentication Required → Connected | Generic connector (below). Functional only after an administrator configures it **and** a connection test passes |
| Referral / other | n/a | Manual import |

Statuses used: Connected, Available, Authentication Required, Partner Access Required, Not Supported, Search Link Available, Temporarily Unavailable.

## Licensed provider contract

An administrator (UI: *Sourcing → Licensed provider API*) enters a label, an `https` base URL and an API key (stored Fernet-encrypted, never returned).
`http`, loopback, private and link-local addresses are refused (SSRF protection) unless test flags are set. Redirects are not followed.

`POST {base_url}/search`, header `Authorization: Bearer <key>`, JSON body:

```json
{"keywords":"python django","boolean":"(Python AND Django)","skills":["Python","Django"],
 "locations":["bengaluru"],"min_experience":4,"max_experience":8,"limit":25}
```

Response `200`:

```json
{"results":[{"id":"abc","name":"…","headline":"…","skills":["Python"],"location":"…","experience_years":5,
             "profile_url":"https://provider.example/p/abc","contact":{"email":"…","phone":"…"}}]}
```

* Records **without** an `http(s)` `profile_url` are dropped and counted (`rejected without a source URL`); nothing is invented.
* `429`/`5xx`/network errors are retried with exponential backoff (honouring `Retry-After`, max 5 s); `401/403` are reported as credential errors.
* Client side limit: 10 provider calls per minute per organization and platform.
* Results are staged server-side for **7 days** unless saved; the browser refers to them by id only.
* *Save to database* is allowed for API results only if the administrator ticked "my licence allows saving profiles".
  Manual imports can always be saved (the recruiter attested a lawful basis).

## Manual import

Requires an `https` profile URL on the chosen platform's domain, a name, and a lawful-basis note of at least 10 characters
(for example "Candidate shared this profile with me by email on …"). Duplicate URLs are rejected (409).
