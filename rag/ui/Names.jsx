import React, { useState, useEffect, useRef } from "react";
import { X, CheckCircle2 } from "lucide-react";
export default function Names({ api, close }) {
  const ref = useRef(null);
  const [queue, set] = useState(null),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [value, edit] = useState(""),
    [saved, tell] = useState(0);
  async function load(offset = 0) {
    wait(true);
    fail("");
    set(null);
    try {
      const q = await api("/v1/rag/names?offset=" + offset);
      set(q);
      edit(
        q.item?.name.startsWith("Unverified applicant ")
          ? ""
          : q.item?.name || "",
      );
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    ref.current.showModal();
    load();
  }, []);
  async function save(e) {
    e.preventDefault();
    if (busy || !value.trim()) return;
    const { id, revision, document_id } = queue.item;
    wait(true);
    fail("");
    try {
      await api("/v1/rag/names/" + encodeURIComponent(id), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision, document_id, name: value.trim() }),
      });
      tell((n) => n + 1);
      await load(queue.offset);
    } catch (e) {
      fail(e.message);
      wait(false);
    }
  }
  const row = queue?.item;
  return (
    <dialog
      className="names"
      aria-labelledby="reviewTitle"
      ref={ref}
      onCancel={(e) => (busy ? e.preventDefault() : close())}
    >
      <div className="line">
        <h2 id="reviewTitle">Review candidate names</h2>
        <button aria-label="Close" disabled={busy} onClick={close}>
          <X />
        </button>
      </div>
      <p role="status">
        {saved > 0 && saved + " saved · "}
        {busy ? "Loading…" : queue ? queue.total + " names remaining" : ""}
      </p>
      {error && (
        <div role="alert">
          {error}
          <button onClick={() => load()}>Reload queue</button>
        </div>
      )}
      {queue?.total === 0 && (
        <h2>
          <CheckCircle2 />
          No names awaiting review
        </h2>
      )}
      {row && (
        <form onSubmit={save}>
          <small>
            RECORD {queue.offset + 1} OF {queue.total} · RÉSUMÉ OPENING
          </small>
          <h3>{row.filename}</h3>
          <blockquote tabIndex="0">{row.excerpt}</blockquote>
          {row.closing && (
            <details>
              <summary>Check closing lines and signature</summary>
              <blockquote>{row.closing}</blockquote>
            </details>
          )}
          <div className="line">
            <p>{row.email || "No email recorded"}</p>
            <a
              className="openProfile"
              href={"/database?candidate=" + encodeURIComponent(row.id)}
              target="_blank"
              rel="noopener"
            >
              Open profile ↗
            </a>
          </div>
          <label>
            Candidate name
            <input
              required
              minLength={2}
              maxLength={120}
              disabled={busy}
              value={value}
              onChange={(e) => edit(e.target.value)}
              placeholder="Enter the name from the résumé"
            />
          </label>
          <p>
            Confirm only when the résumé supports the name. The full profile
            stays pending review.
          </p>
          <div className="line">
            <button
              type="button"
              disabled={busy || queue.total < 2}
              onClick={() => load(queue.offset + 1)}
            >
              Skip for now
            </button>
            <button className="primary" disabled={busy || !value.trim()}>
              Confirm name
            </button>
          </div>
        </form>
      )}
    </dialog>
  );
}
