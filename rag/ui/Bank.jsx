import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Database,
  CheckCircle2,
  UserRoundSearch,
  Bookmark,
  Download,
  History,
  Users,
  Search,
  RefreshCw,
  Pencil,
  X,
  SlidersHorizontal,
  Table2,
} from "lucide-react";
import "./database.css";
const base = "/v1/database/";
const labels = {
  name: "Name",
  email: "Email",
  phone: "Mobile",
  state: "Status",
  title: "Designation",
  company: "Company",
  location: "Location",
  total_experience: "Years",
  primary_skills: "Skills",
  tags: "Tags",
  source: "Source",
};
const cols = [
  "name",
  "state",
  "title",
  "company",
  "location",
  "total_experience",
  "primary_skills",
  "source",
];
const empty = {
  q: "",
  state: "",
  skills: "",
  location: "",
  missing: false,
  low: "",
  high: "",
  sort: "name",
  desc: false,
  size: 50,
  page: 1,
};
export function Editor({ api, id, states, close, saved }) {
  const dlg = useRef(null);
  const [data, set] = useState(),
    [draft, edit] = useState({}),
    [error, fail] = useState(""),
    [saving, wait] = useState(false);
  const path = base + "profile/" + encodeURIComponent(id);
  useEffect(() => {
    dlg.current.showModal();
    api(path)
      .then((d) => {
        set(d);
        edit(d);
      })
      .catch((e) => fail(e.message));
  }, []);
  const changes = Object.fromEntries(
    Object.keys(labels)
      .filter((k) => k !== "source" && (draft[k] ?? "") !== (data?.[k] ?? ""))
      .map((k) => [k, draft[k]]),
  );
  const structured = Object.fromEntries(
    Object.entries(draft.structured || {}).filter(
      ([k, v]) => JSON.stringify(v) !== JSON.stringify(data.structured[k]),
    ),
  );
  const dirty =
    Object.keys(changes).length > 0 || Object.keys(structured).length > 0;
  function cancel() {
    if (!saving && (!dirty || confirm("Discard unsaved changes?"))) close();
  }
  async function save(e) {
    e.preventDefault();
    if (!dirty || saving) return;
    fail("");
    wait(true);
    try {
      await api(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision: data.revision,
          document_id: data.document_id,
          changes,
          structured,
        }),
      });
      saved(draft.name);
    } catch (e) {
      fail(e.message);
      wait(false);
    }
  }
  return (
    <dialog
      ref={dlg}
      className="gridEditor"
      aria-labelledby="editTitle"
      onCancel={(e) => {
        e.preventDefault();
        cancel();
      }}
    >
      <form onSubmit={save}>
        <div className="line">
          <h2 id="editTitle">Candidate profile</h2>
          <button type="button" aria-label="Close" onClick={cancel}>
            <X />
          </button>
        </div>
        {data ? (
          <>
            <p>
              {data.source} · {id}
            </p>
            <div className="profileIdentity">
              <b>{data.name || "Name not found"}</b>
              {data.review_name && <strong>Needs review</strong>}
              <span>
                {[data.title, data.company, data.location]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </div>
            <div className="editorFields">
              {Object.entries(labels)
                .filter(([k]) => k !== "source")
                .map(([k, label]) => {
                  const attr = {
                    value: draft[k] ?? "",
                    onChange: (e) => edit({ ...draft, [k]: e.target.value }),
                    disabled: saving,
                  };
                  return (
                    <label key={k}>
                      {label}
                      {k === "state" ? (
                        <select {...attr}>
                          {states.map((s) => (
                            <option key={s}>{s}</option>
                          ))}
                        </select>
                      ) : k === "primary_skills" ? (
                        <textarea
                          rows={2}
                          maxLength={1000}
                          placeholder="Comma-separated skills"
                          {...attr}
                        />
                      ) : (
                        <input
                          {...attr}
                          type={
                            k === "email"
                              ? "email"
                              : k === "total_experience"
                                ? "number"
                                : "text"
                          }
                          min="0"
                          max="100"
                          step="0.01"
                          maxLength={
                            k === "name" ? 120 : k === "tags" ? 250 : 1000
                          }
                          placeholder={
                            k === "name" ? "Name not found" : "Not mentioned"
                          }
                        />
                      )}
                    </label>
                  );
                })}
            </div>
            <ResumeSections draft={draft} edit={edit} />
            <details>
              <summary>Résumé versions · {data.versions.length}</summary>
              {data.versions.map((v) => (
                <div key={v.version} className="versionLine">
                  <div>
                    <b>
                      Version {v.version}
                      {v.active ? " · In search" : ""}
                    </b>
                    <p>
                      {v.filename} ·{" "}
                      {new Date(v.linked * 1000).toLocaleDateString()}
                    </p>
                  </div>
                  <a
                    download
                    href={
                      "/v1/candidates/" +
                      encodeURIComponent(id) +
                      "/documents/" +
                      v.version
                    }
                  >
                    <Download size={16} />
                    Download
                  </a>
                </div>
              ))}
              {!data.versions.length && <p>No original files attached.</p>}
            </details>

            <details>
              <summary>Recent activity · {data.events.length}</summary>
              {data.events.map((e, i) => (
                <div key={i} className="versionLine">
                  <b>{e.event.replaceAll(".", " · ").replaceAll("_", " ")}</b>
                  <span>{new Date(e.created * 1000).toLocaleString()}</span>
                </div>
              ))}
            </details>

            <details>
              <summary>
                Résumé evidence · {data.filename || "No indexed file"}
              </summary>
              <blockquote>{data.excerpt || "No excerpt available"}</blockquote>
            </details>
            <p>
              Changes update the profile. The original résumé and its quotes
              stay unchanged.
            </p>
          </>
        ) : (
          !error && <p>Opening profile…</p>
        )}
        {error && <div role="alert">{error}</div>}
        <div className="line actions">
          <button type="button" onClick={cancel} disabled={saving}>
            Cancel
          </button>
          <button className="primary" disabled={!dirty || saving}>
            {saving ? "Saving…" : "Save changes"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
function Catalog({ api }) {
  const [tables, set] = useState([]),
    [q, search] = useState(""),
    [err, fail] = useState("");
  useEffect(() => {
    api(base + "tables")
      .then(set)
      .catch((e) => fail(e.message));
  }, []);
  const shown = tables.filter((t) =>
    [t.schema, t.name, ...t.fields.map((f) => f.name)]
      .join(" ")
      .toLowerCase()
      .includes(q.toLowerCase()),
  );
  return (
    <section className="card">
      <div className="line">
        <h2>{shown.length} tables</h2>
        <input
          className="catalogSearch"
          type="search"
          aria-label="Search tables"
          placeholder="Find a table or column"
          value={q}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      <p>
        Read-only schema · Expand a table to inspect its columns and data types.
      </p>
      {err && <div role="alert">{err}</div>}
      {shown.map((t) => (
        <details key={t.schema + t.name}>
          <summary>
            <b>
              {t.schema}.{t.name}
            </b>{" "}
            · {t.fields.length} columns
          </summary>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Column</th>
                  <th>Data type</th>
                  <th>Required</th>
                </tr>
              </thead>
              <tbody>
                {t.fields.map((f) => (
                  <tr key={f.name}>
                    <td>{f.name}</td>
                    <td>{f.type}</td>
                    <td>{f.required ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ))}
    </section>
  );
}
export default function Bank({ api }) {
  const [filters, set] = useState(empty),
    [data, show] = useState({ states: [], rows: [], total: 0, count: 0 }),
    [error, fail] = useState(""),
    [busy, wait] = useState(true),
    [tick, refresh] = useState(0),
    [id, open] = useState(
      () => new URLSearchParams(location.search).get("candidate") || "",
    ),
    [message, tell] = useState(""),
    [catalog, switchTab] = useState(false),
    [more, expand] = useState(false);
  useEffect(() => {
    document.title = "Candidate database | TechVault";
  }, []);
  useEffect(() => {
    const ctrl = new AbortController();
    wait(true);
    fail("");
    const timer = setTimeout(async () => {
      try {
        const f = {
          ...filters,
          low: filters.low === "" ? null : Number(filters.low),
          high: filters.high === "" ? null : Number(filters.high),
        };
        const result = await api(base + "list", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: ctrl.signal,
          body: JSON.stringify(f),
        });
        if (ctrl.signal.aborted) return;
        if (!result.rows.length && filters.page > 1) {
          set({ ...filters, page: 1 });
          return;
        }
        show(result);
      } catch (e) {
        if (!ctrl.signal.aborted) fail(e.message);
      } finally {
        if (!ctrl.signal.aborted) wait(false);
      }
    }, 250);
    return () => {
      ctrl.abort();
      clearTimeout(timer);
    };
  }, [filters, tick]);
  function change(k, v) {
    tell("");
    set((prev) => ({ ...prev, page: 1, [k]: v }));
  }
  const bind = (k) => ({
    value: filters[k],
    onChange: (e) => change(k, e.target.value),
  });
  const pages = Math.max(1, Math.ceil(data.count / filters.size));
  function shut() {
    open("");
    if (location.search) history.replaceState(null, "", "/database");
  }
  const quick = [
    ["All candidates", data.total, Database, {}],
    [
      "Pending review",
      data.counts?.pending,
      History,
      { state: "Pending Review" },
    ],
    ["Missing names", data.counts?.missing, UserRoundSearch, { missing: true }],
    [
      "Shortlisted",
      data.counts?.shortlisted,
      Bookmark,
      { state: "Shortlisted" },
    ],
  ];
  const start = (filters.page - 1) * filters.size;
  return (
    <div className="bank">
      <header>
        <div>
          <a href="/">
            <ArrowLeft size={17} />
            Workspace
          </a>
          <b>TechVault</b>
          <a href="/rag">
            <Search size={17} />
            Candidate search
          </a>
        </div>
      </header>
      <main>
        <div className="heading line">
          <div>
            <small>POSTGRESQL · ADMIN</small>
            <h1>Candidate database</h1>
          </div>
          <div className="tabs">
            <button aria-pressed={!catalog} onClick={() => switchTab(false)}>
              <Users />
              Candidates
            </button>
            <button aria-pressed={catalog} onClick={() => switchTab(true)}>
              <Table2 />
              Tables
            </button>
          </div>
        </div>
        {catalog ? (
          <Catalog api={api} />
        ) : (
          <>
            <div className="queueStats">
              {quick.map(([label, count, Icon, patch]) => (
                <button
                  key={label}
                  aria-pressed={
                    filters.state === (patch.state || "") &&
                    filters.missing === !!patch.missing
                  }
                  onClick={() => {
                    set({ ...empty, ...patch });
                    tell("");
                  }}
                >
                  <Icon size={18} />
                  <div>
                    {label}
                    <b>{count?.toLocaleString() ?? "—"}</b>
                  </div>
                </button>
              ))}
            </div>
            <section className="card gridCard">
              <div className="tools">
                <div className="query">
                  <Search />
                  <input
                    type="search"
                    aria-label="Search candidates"
                    placeholder="Search names, emails, tags, skills, companies or IDs"
                    {...bind("q")}
                  />
                </div>
                <select aria-label="Status filter" {...bind("state")}>
                  <option value="">All statuses</option>
                  {data.states.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
                <button aria-expanded={more} onClick={() => expand(!more)}>
                  <SlidersHorizontal />
                  Filters{" "}
                  {["location", "low", "high", "skills", "missing"].filter(
                    (k) => filters[k],
                  ).length || ""}
                </button>
                <button
                  onClick={() => {
                    set({ ...empty });
                    tell("");
                  }}
                >
                  Reset
                </button>
                <button
                  aria-label="Refresh candidates"
                  onClick={() => refresh(tick + 1)}
                >
                  <RefreshCw />
                </button>
              </div>
              {more && (
                <div className="advanced">
                  <label>
                    Location
                    <input {...bind("location")} />
                  </label>
                  <label>
                    All required skills
                    <input placeholder="Python, Azure" {...bind("skills")} />
                  </label>
                  <label>
                    Min years
                    <input type="number" min="0" max="100" {...bind("low")} />
                  </label>
                  <label>
                    Max years
                    <input type="number" min="0" max="100" {...bind("high")} />
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={filters.missing}
                      onChange={(e) => change("missing", e.target.checked)}
                    />
                    Missing names
                  </label>
                </div>
              )}
              {message && (
                <div role="status" className="success">
                  {message}
                </div>
              )}
              {error && <div role="alert">{error}</div>}
              <div className="line counts">
                <b aria-live="polite">
                  {busy
                    ? "Loading…"
                    : error
                      ? "Unable to load"
                      : data.count.toLocaleString() +
                        " of " +
                        data.total.toLocaleString() +
                        " candidates"}
                </b>
                <div className="pager">
                  <select
                    aria-label="Rows per page"
                    value={filters.size}
                    onChange={(e) => change("size", +e.target.value)}
                  >
                    {[25, 50, 100].map((n) => (
                      <option key={n} value={n}>
                        {n} rows
                      </option>
                    ))}
                  </select>
                  <button
                    aria-label="Previous page"
                    disabled={busy || filters.page <= 1}
                    onClick={() => change("page", filters.page - 1)}
                  >
                    <ChevronLeft />
                  </button>
                  <select
                    aria-label="Go to page"
                    disabled={busy}
                    value={filters.page}
                    onChange={(e) => change("page", Number(e.target.value))}
                  >
                    {Array.from({ length: pages }, (_, i) => (
                      <option key={i} value={i + 1}>
                        Page {i + 1} of {pages}
                      </option>
                    ))}
                  </select>
                  <button
                    aria-label="Next page"
                    disabled={busy || filters.page >= pages}
                    onClick={() => change("page", filters.page + 1)}
                  >
                    <ChevronRight />
                  </button>
                </div>
              </div>
              <div className="scroll" aria-busy={busy}>
                <table aria-label="Candidate records">
                  <thead>
                    <tr>
                      {cols.map((k) => (
                        <th
                          key={k}
                          aria-sort={
                            filters.sort === k
                              ? filters.desc
                                ? "descending"
                                : "ascending"
                              : "none"
                          }
                        >
                          <button
                            onClick={() =>
                              set({
                                ...filters,
                                sort: k,
                                desc: filters.sort === k && !filters.desc,
                                page: 1,
                              })
                            }
                          >
                            {labels[k]}
                            {filters.sort === k ? (
                              filters.desc ? (
                                " ↓"
                              ) : (
                                " ↑"
                              )
                            ) : (
                              <ArrowUpDown size={13} />
                            )}
                          </button>
                        </th>
                      ))}
                      <th>Edit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {!error &&
                      data.rows.map((row, i) => (
                        <tr key={row.id}>
                          <td>
                            <button
                              disabled={busy}
                              onClick={() => open(row.id)}
                            >
                              {row.name || "Name not found"}
                            </button>
                            <span>{row.email || "Email missing"}</span>
                            {row.tags && (
                              <span className="tags">{row.tags}</span>
                            )}
                          </td>
                          <td>
                            <span
                              className={
                                row.state === "Pending Review"
                                  ? "pill pending"
                                  : "pill"
                              }
                            >
                              {row.state}
                            </span>
                          </td>
                          {cols.slice(2).map((k) => (
                            <td key={k}>
                              <div title={row[k]}>{row[k] || "—"}</div>
                            </td>
                          ))}
                          <td>
                            <button
                              disabled={busy}
                              aria-label={"Edit " + row.name}
                              onClick={() => open(row.id)}
                            >
                              <Pencil />
                            </button>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
                {!busy && !error && !data.rows.length && (
                  <p className="empty">
                    No matching candidates. Try clearing the filters.
                  </p>
                )}
              </div>
            </section>
            {id && (
              <Editor
                api={api}
                id={id}
                states={data.states}
                close={shut}
                saved={(name) => {
                  shut();
                  tell("Saved changes for " + name);
                  refresh(tick + 1);
                }}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}
const sections6 = {
  Basic:
    "first_name middle_name last_name emails phones preferred_location linkedin github portfolio headline summary total_experience_stated",
  Personal:
    "gender date_of_birth marital_status nationality father_or_spouse_name address city state country pincode visa_status willing_to_relocate",
  "Skills and Tech Stack": "skills tech_stack",
  Experience: "professional_experience",
  Projects: "projects",
  Education: "education",
  Certifications: "certifications",
  Other: "achievements languages_spoken current_ctc expected_ctc notice_period",
};
function ResumeSections({ draft, edit }) {
  const data = draft.structured;
  if (!data) return null;
  const label = (k) =>
    k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
  const change = (k, v) => edit({ ...draft, structured: { ...data, [k]: v } });
  function control(k, v, on) {
    const list = Array.isArray(v);
    return (
      <label key={k}>
        {label(k)}
        {list ? " · one per line" : ""}
        <textarea
          aria-label={label(k)}
          placeholder="Not mentioned"
          rows={list || String(v).length > 60 ? 3 : 1}
          value={list ? v.join("\n") : (v ?? "")}
          onChange={(e) =>
            on(list ? e.target.value.split("\n") : e.target.value || null)
          }
        />
      </label>
    );
  }
  function fields(obj, on) {
    return (
      <div className="editorFields">
        {Object.entries(obj).map(([k, v]) =>
          control(k, v, (x) => on({ ...obj, [k]: x })),
        )}
      </div>
    );
  }
  return (
    <div className="resume6">
      {Object.entries(sections6).map(([title, keys]) => (
        <details key={title}>
          <summary>{title}</summary>
          {title === "Basic" && (
            <p>
              Normalized phones ·{" "}
              {data.phones_e164?.filter(Boolean).join(", ") || "Not mentioned"}
            </p>
          )}
          {title === "Experience" && (
            <p>
              Combined experience ·{" "}
              {data.experience_months == null
                ? "Not mentioned"
                : data.experience_months + " months"}
            </p>
          )}
          {keys.split(" ").map((k) => {
            let t = draft.templates[k],
              v = data[k];
            if (k === "tech_stack")
              return <div key={k}>{fields(v, (x) => change(k, x))}</div>;
            if (!Array.isArray(t) || !t.length)
              return (
                <div className="editorFields" key={k}>
                  {control(k, v, (x) => change(k, x))}
                </div>
              );
            return (
              <div key={k}>
                {!v.length && <p>Not mentioned</p>}
                {v.map((item, i) => (
                  <fieldset key={i}>
                    <legend>
                      {label(k)} {i + 1}
                    </legend>
                    {fields(item, (x) =>
                      change(
                        k,
                        v.map((a, j) => (j === i ? x : a)),
                      ),
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        change(
                          k,
                          v.filter((_, j) => j !== i),
                        )
                      }
                    >
                      Remove entry
                    </button>
                  </fieldset>
                ))}
                <button type="button" onClick={() => change(k, [...v, t[0]])}>
                  + Add entry
                </button>
              </div>
            );
          })}
        </details>
      ))}
      {!!draft.evidence?.length && (
        <details>
          <summary>Original extraction evidence</summary>
          {draft.evidence.map((x, i) => (
            <p key={i}>
              <b>
                {label(x.field)} · {Math.round(x.confidence * 100)}%
              </b>{" "}
              {x.source}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}
