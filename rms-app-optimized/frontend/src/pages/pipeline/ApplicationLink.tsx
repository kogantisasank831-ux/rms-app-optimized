import { useQuery } from "@tanstack/react-query";
import { Navigate, useParams } from "react-router-dom";

import { getApplication } from "../../api/endpoints/applications";
import { NeuralLoader, useDelayedFlag } from "../../components/NeuralLoader";

/** /applications/:applicationId (used by notifications): shows that candidate in the pipeline. */
export default function ApplicationLink() {
  const { applicationId = "" } = useParams();
  const q = useQuery({ queryKey: ["application", applicationId], queryFn: () => getApplication(applicationId) });
  const showLoader = useDelayedFlag(q.isLoading);

  if (q.data) {
    const params = new URLSearchParams({ rrf: q.data.rrf_id, q: q.data.candidate_name });
    return <Navigate to={`/pipeline?${params}`} replace />;
  }
  return (
    <div className="page">
      {q.isError ? <div className="card card-pad error-text">Couldn't open that application.</div>
        : showLoader ? <NeuralLoader label="Loading Application" /> : null}
    </div>
  );
}
