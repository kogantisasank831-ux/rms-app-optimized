import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { CANDIDATE_PAGE_SIZE, candidatePageQuery } from "../../api/endpoints/candidates";
import { useAuth } from "../../auth/AuthContext";
import { Avatar } from "../../components/Avatar";
import { NeuralLoader, useDelayedFlag } from "../../components/NeuralLoader";
import { useDebounced } from "../../hooks/useDebounced";

const CAN_UPLOAD = ["ADMIN", "HR"];

export default function CandidateList() {
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const term = useDebounced(search.trim());
  const q = useQuery({ ...candidatePageQuery(term, page), placeholderData: keepPreviousData });
  const total = q.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / CANDIDATE_PAGE_SIZE));
  const items = q.data?.items ?? [];
  const showLoader = useDelayedFlag(q.isLoading);

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Candidates</h1><div className="sub">Talent pool · role-scoped</div></div>
        {user && CAN_UPLOAD.includes(user.role) && <div className="actions"><Link to="/candidates/new"><button>+ Upload Candidate</button></Link></div>}
      </div>
      <div className="card" style={{ overflow: "hidden" }}>
        <div className="panel-head">
          <h3>{total} {total === 1 ? "candidate" : "candidates"}</h3>
          <input placeholder="Search name, email or company…" aria-label="Search candidates" value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }} style={{ width: 260 }} />
        </div>
        {q.isLoading ? (showLoader ? <NeuralLoader label="Loading Candidates" /> : null)
          : q.isError ? <div className="card-pad error-text">Couldn't load candidates. Please try again.</div>
          : items.length === 0 ? <div className="card-pad muted">{term ? "No candidates match your search." : "No candidates visible."}</div>
            : (
              <table className="dt">
                <thead><tr><th>Name</th><th>Email</th><th>Company</th><th style={{ textAlign: "right" }}>Experience</th><th>Source</th></tr></thead>
                <tbody>
                  {items.map((c) => (
                    <tr key={c.candidate_id}>
                      <td style={{ fontWeight: 600 }}>
                        <div className="cell-person">
                          <Avatar name={c.full_name} src={c.photo_icon_url} size={30} />
                          <Link to={`/candidates/${c.candidate_id}`} className="nm">{c.full_name}</Link>
                        </div>
                      </td>
                      <td className="muted">{c.email}</td>
                      <td className="muted">{c.current_company ?? "—"}</td>
                      <td className="muted tnum" style={{ textAlign: "right" }}>{c.total_experience_years ?? "—"} yrs</td>
                      <td><span className="chip">{c.source}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
        {pages > 1 && (
          <div className="row card-pad" style={{ justifyContent: "flex-end", alignItems: "center", gap: 10 }}>
            <button className="btn-sm btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="muted">Page {page} of {pages}</span>
            <button className="btn-sm btn-ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </div>
    </div>
  );
}
