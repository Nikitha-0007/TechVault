import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowLeft,
  Search,
  Upload,
  FileText,
  SlidersHorizontal,
  SearchCheck,
  X,
  CheckCircle2,
  FileUp,
  LoaderCircle,
  Quote,
} from "lucide-react";
import "./style.css";
import Bank from "./Bank";
import Names from "./Names";

const list = (s) =>
  s
    ?.split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean) || [];
async function api(url, options = {}) {
  const r = await fetch(url, {
    credentials: "same-origin",
    ...options,
    headers: { "X-TechVault": "1", ...options.headers },
  });
  const data = await r.json().catch(() => null);
  if (!r.ok)
    throw new Error(
      {
        401: "Sign in again from the workspace.",
        403: "Access denied. Check your role and candidate permissions.",
        413: "File or request too large.",
        503: "Service unavailable. Check PostgreSQL and the local processing services.",
      }[r.status] ||
        data?.detail ||
        "Request failed.",
    );
  return data;
}
function UploadForm({ close, done }) {
  const dialog = useRef(null);
  const [name, setName] = useState(""),
    [person, choose] = useState(null),
    [people, setPeople] = useState(null),
    [file, setFile] = useState(null),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    dialog.current.showModal();
  }, []);
  useEffect(() => {
    if (!name.trim() || person) return;
    const ctrl = new AbortController();
    const timer = setTimeout(
      () =>
        api("/v1/candidates?q=" + encodeURIComponent(name.trim()), {
          signal: ctrl.signal,
        })
          .then((rows) => {
            if (!ctrl.signal.aborted) setPeople(rows);
          })
          .catch((e) => {
            if (!ctrl.signal.aborted) fail(e.message);
          }),
      280,
    );
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [name, person]);
  async function save(e) {
    e.preventDefault();
    if (!file || !person || busy) return;
    if (!file.size || file.size > 4194304 || !/\.(pdf|docx)$/i.test(file.name))
      return fail("Select a nonempty PDF or DOCX up to 4 MB.");
    setBusy(true);
    fail("");
    try {
      const receipt = await api(
        "/v1/rag/candidates/" +
          encodeURIComponent(person.id) +
          "/resume?filename=" +
          encodeURIComponent(file.name),
        {
          method: "POST",
          headers: {
            "Content-Type": /\.pdf$/i.test(file.name)
              ? "application/pdf"
              : "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          },
          body: file,
        },
      );
      done(person.name, receipt);
    } catch (err) {
      fail(err.message);
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="uploadTitle"
      onCancel={(e) => (busy ? e.preventDefault() : close())}
    >
      <form onSubmit={save}>
        <div className="line">
          <h2 id="uploadTitle">Upload résumé</h2>
          <button
            type="button"
            aria-label="Close"
            disabled={busy}
            onClick={close}
          >
            <X />
          </button>
        </div>
        <label>
          Existing candidate
          <input
            disabled={busy}
            placeholder="Search by name or email"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              choose(null);
              setPeople(null);
              fail("");
            }}
          />
        </label>
        {people && !person && (
          <div className="people">
            {people.length
              ? people.map((p) => (
                  <button
                    type="button"
                    key={p.id}
                    onClick={() => {
                      choose(p);
                      setName(p.name);
                    }}
                  >
                    {p.name} · {p.email || p.id}
                  </button>
                ))
              : "No candidates found"}
          </div>
        )}
        {person && <p>Selected · {person.email || person.id}</p>}
        <label className="file">
          <FileUp />
          PDF or DOCX · up to 4 MB
          <input
            type="file"
            accept=".pdf,.docx"
            disabled={busy}
            onChange={(e) => setFile(e.target.files[0])}
          />
        </label>
        <p>
          The file will be scanned and saved to this profile. Earlier versions
          remain available for download.
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={!person || !file || busy}>
          {busy ? "Processing…" : "Upload and index"}
        </button>
      </form>
    </dialog>
  );
}
function Result({ row, admin }) {
  const source = row.answer.find((a) => a.evidence?.filename)?.evidence;
  return (
    <article className="card" id={"match-" + row.rank}>
      <div className="line">
        <div>
          <small>
            RANK {row.rank} · {row.matched} OF {row.required} REQUIREMENTS
          </small>
          <h2>{row.name || source?.filename || "Candidate"}</h2>
          <div className="resultMeta">
            {[
              row.designation,
              row.current_company,
              row.location,
              row.total_experience_years != null
                ? row.total_experience_years + " years"
                : "",
              row.state,
            ]
              .filter(Boolean)
              .join(" · ")}
          </div>
          {admin && (
            <a
              className="openProfile"
              href={
                "/database?candidate=" + encodeURIComponent(row.candidate_id)
              }
              target="_blank"
              rel="noopener"
            >
              View & edit profile ↗
            </a>
          )}
        </div>
        <strong>{row.match_percent}%</strong>
      </div>
      <progress
        value={row.match_percent}
        max="100"
        aria-label="Requirement coverage"
      />
      <div className="coverage">
        {row.answer.map((a) => (
          <span
            className={typeof a.evidence === "string" ? "absent" : ""}
            key={a.requirement}
          >
            {typeof a.evidence === "string" ? "? " : "✓ "}
            {a.requirement}
          </span>
        ))}
      </div>
      {row.answer.map(({ requirement, evidence: e }, i) => (
        <div
          className="citation"
          id={"quote-" + row.rank + "-" + i}
          key={requirement}
        >
          <b>{requirement}</b>
          {typeof e === "string" ? (
            <p>not found</p>
          ) : (
            <>
              <blockquote>
                <Quote size={16} />
                {e.quote}
              </blockquote>
              <span>
                {e.filename} · {e.section}
                {e.page_start
                  ? " · p. " +
                    e.page_start +
                    (e.page_end > e.page_start ? "–" + e.page_end : "")
                  : ""}{" "}
                · Chunk {e.chunk_id}
              </span>
            </>
          )}
        </div>
      ))}
      <footer>
        {row.answer_source === "extractive fallback"
          ? "Direct résumé excerpts · local model unavailable"
          : row.answer_source === "not found"
            ? "No supporting excerpts"
            : "Excerpts selected by " + row.answer_source}
      </footer>
    </article>
  );
}
function App() {
  const [review, setReview] = useState(false),
    [admin, setAdmin] = useState(false);
  useEffect(() => {
    api("/v1/desk")
      .then((d) => setAdmin(d.role === "Admin"))
      .catch(() => {});
  }, []);
  const [mode, toggle] = useState(0),
    [texts, edit] = useState(["", ""]),
    [upload, open] = useState(false),
    [notice, tell] = useState(""),
    [results, show] = useState(null),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const form = useRef(null);
  async function search(e) {
    e.preventDefault();
    if (busy) return;
    const { requirements, skills, ...fields } = Object.fromEntries(
      new FormData(form.current),
    );
    const filters = { skills: list(skills) };
    for (const [k, v] of Object.entries(fields))
      if (v.trim()) filters[k] = k.endsWith("_years") ? Number(v) : v.trim();
    fail("");
    show(null);
    tell("");
    if (filters.min_years > filters.max_years)
      return fail("Minimum experience exceeds maximum.");
    const terms = list(requirements);
    const query = texts[mode].trim();
    if (!query) return fail("Enter a question or job description.");
    wait(true);
    try {
      show(
        await api("/v1/rag/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query,
            filters,
            requirements: terms.length ? terms : undefined,
          }),
        }),
      );
    } catch (err) {
      fail(
        err.message === "Check the request fields or document"
          ? "Check your filters and enter explicit requirements if the query has no recognized skills."
          : err.message,
      );
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <header>
        <div>
          <a href="/">
            <ArrowLeft size={18} />
            Workspace
          </a>
          <b>TechVault</b>
        </div>
      </header>
      <main>
        <div className="line heading">
          <div>
            <small>TALENT DISCOVERY</small>
            <h1>Candidate search</h1>
          </div>
          <button
            type="button"
            className="upload"
            disabled={busy}
            onClick={() => open(true)}
          >
            <Upload />
            Upload résumé
          </button>
        </div>
        <div className="searchLinks">
          {admin && (
            <a href="/database" style={{ color: "#086962" }}>
              Candidate database
            </a>
          )}
          {admin && (
            <button disabled={busy} onClick={() => setReview(true)}>
              Review candidate names
            </button>
          )}
        </div>
        {review && <Names api={api} close={() => setReview(false)} />}
        {notice && (
          <p className="success" role="status">
            <CheckCircle2 />
            {notice}
          </p>
        )}
        <form
          ref={form}
          onSubmit={search}
          onChange={() => {
            show(null);
            fail("");
          }}
        >
          <fieldset disabled={busy}>
            <div className="grid">
              <section className="card composer">
                <div className="tabs">
                  {["Ask a question", "Job description"].map((s, i) => (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={mode === i}
                      onClick={() => {
                        toggle(i);
                        show(null);
                        fail("");
                      }}
                    >
                      {i ? <FileText /> : <Search />}
                      {s}
                    </button>
                  ))}
                </div>
                <textarea
                  aria-label={mode ? "Job description" : "Question"}
                  required
                  maxLength={16000}
                  rows={mode ? 10 : 5}
                  placeholder={
                    mode
                      ? "Paste the full job description here…"
                      : "Who has built Python APIs with FastAPI and PostgreSQL?"
                  }
                  value={texts[mode]}
                  onChange={(e) =>
                    edit(texts.map((t, i) => (mode === i ? e.target.value : t)))
                  }
                />
                <label>
                  Scored requirements <span>Optional</span>
                  <input
                    name="requirements"
                    placeholder="Python, FastAPI, PostgreSQL"
                  />
                </label>
                <p>
                  Separate terms with commas. Leave blank to detect known skills
                  automatically.
                </p>
                <button className="primary">
                  {busy ? <LoaderCircle className="spin" /> : <Search />}
                  {busy ? "Searching résumés…" : "Find candidates"}
                </button>
              </section>
              <aside className="card">
                <div className="line">
                  <h2>
                    <SlidersHorizontal />
                    Advanced filters
                  </h2>
                  <button
                    type="button"
                    onClick={() => {
                      form.current
                        .querySelectorAll("aside input")
                        .forEach((i) => (i.value = ""));
                      show(null);
                      fail("");
                    }}
                  >
                    Clear
                  </button>
                </div>
                <label>
                  Required skills
                  <input
                    name="skills"
                    placeholder="All skills, comma separated"
                  />
                </label>
                <div className="pair">
                  {["min", "max"].map((x) => (
                    <label key={x}>
                      {x === "min" ? "Min" : "Max"} years
                      <input
                        type="number"
                        min="0"
                        max="100"
                        step=".01"
                        name={x + "_years"}
                        placeholder={x === "min" ? "0" : "Any"}
                      />
                    </label>
                  ))}
                </div>
                {["Location", "Designation", "Company", "Section"].map((s) => (
                  <label key={s}>
                    {s}
                    <input
                      name={s.toLowerCase()}
                      maxLength={100}
                      placeholder={s === "Section" ? "e.g. experience" : "Any"}
                    />
                  </label>
                ))}
              </aside>
            </div>
          </fieldset>
        </form>
        <section className="results" aria-live="polite">
          {error ? (
            <p role="alert">{error}</p>
          ) : busy ? (
            <p>Ranking candidates and checking résumé evidence…</p>
          ) : results?.candidates.length ? (
            <>
              <h2>Top matches · {results.candidates.length}</h2>
              <p>
                {results.score_basis}. A mention alone does not establish
                proficiency.
              </p>
              {results.candidates.length > 1 && (
                <details className="card comparison">
                  <summary>Compare matches side by side</summary>
                  <div>
                    <table>
                      <thead>
                        <tr>
                          <th>Requirement</th>
                          {results.candidates.map((r) => (
                            <th key={r.candidate_id}>
                              {r.name || r.candidate_id}
                              <br />
                              {r.match_percent}%
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {results.candidates[0].answer.map((a, i) => (
                          <tr key={a.requirement}>
                            <th>{a.requirement}</th>
                            {results.candidates.map((r) => (
                              <td key={r.candidate_id}>
                                {typeof r.answer[i].evidence === "string" ? (
                                  "not found"
                                ) : (
                                  <a href={"#quote-" + r.rank + "-" + i}>
                                    View quote
                                  </a>
                                )}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
              {results.candidates.map((row) => (
                <Result key={row.candidate_id} row={row} admin={admin} />
              ))}
            </>
          ) : (
            <div className="empty">
              <SearchCheck />
              <h2>{results ? "No candidates found" : "Ranked matches"}</h2>
              <p>
                {results
                  ? "Try fewer filters or a broader query."
                  : "Search to see up to five candidates with supporting résumé quotes."}
              </p>
            </div>
          )}
        </section>
      </main>
      {upload && (
        <UploadForm
          close={() => open(false)}
          done={(name, receipt) => {
            open(false);
            show(null);
            fail("");
            tell(
              name +
                " · Version " +
                receipt.version +
                (receipt.reused
                  ? " already saved. No duplicate created."
                  : " saved and indexed. Search again to include it."),
            );
          }}
        />
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(
  location.pathname === "/database" ? <Bank api={api} /> : <App />,
);
