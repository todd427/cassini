import type {
  AssessmentGraphResponse,
  AssessmentResponse,
  ClaimRequest,
  Evidence,
  EvidenceListResponse,
  GalileoTamperComparison,
  HealthResponse,
  LocalMapContext,
} from "../types/contract";
import type {
  TacticalActionRequest,
  TacticalMissionListResponse,
  TacticalSnapshotResponse,
} from "../types/game";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  details: string[];

  constructor(message: string, status: number, details: string[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  const details: string[] = [];
  let message = `API request failed (HTTP ${res.status})`;
  try {
    const body = await res.json();
    if (Array.isArray(body?.detail)) {
      for (const item of body.detail) {
        const loc = Array.isArray(item.loc) ? item.loc.join(".") : "";
        const msg = item.msg || JSON.stringify(item);
        details.push(loc ? `${loc}: ${msg}` : msg);
      }
      message = `Validation error (HTTP ${res.status})`;
    } else if (body?.detail && typeof body.detail === "object") {
      message = `Validation error (HTTP ${res.status})`;
      if (typeof body.detail.message === "string") {
        details.push(body.detail.message);
      }
    } else if (typeof body?.detail === "string") {
      message = body.detail;
    }
  } catch {
    // non-JSON response body
  }
  return new ApiError(message, res.status, details);
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/health`, { signal });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as HealthResponse;
}

export async function fetchEvidence(signal?: AbortSignal): Promise<EvidenceListResponse> {
  const res = await fetch(`${API_BASE_URL}/v1/evidence`, { signal });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as EvidenceListResponse;
}

export async function submitAssessment(
  payload: ClaimRequest | Record<string, unknown>,
  signal?: AbortSignal,
): Promise<{ result: AssessmentResponse; assessedAtHeader: string | null }> {
  const res = await fetch(`${API_BASE_URL}/v1/assess`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  const assessedAtHeader = res.headers.get("X-EIP-Assessed-At");
  return {
    result: (await res.json()) as AssessmentResponse,
    assessedAtHeader,
  };
}

export async function fetchAssessmentGraph(
  payload: ClaimRequest | Record<string, unknown>,
  signal?: AbortSignal,
): Promise<AssessmentGraphResponse> {
  const res = await fetch(`${API_BASE_URL}/v1/assess/graph`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as AssessmentGraphResponse;
}

export async function runGalileoTamperDemo(
  signal?: AbortSignal,
): Promise<GalileoTamperComparison> {
  const res = await fetch(`${API_BASE_URL}/v1/galileo/tamper-demo`, {
    method: "POST",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as GalileoTamperComparison;
}

export async function fetchLocalMapContext(
  signal?: AbortSignal,
): Promise<LocalMapContext | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/v1/context/lough-funshinagh`, { signal });
    if (!res.ok) return null;
    return (await res.json()) as LocalMapContext;
  } catch {
    return null;
  }
}

export async function fetchTacticalMissions(
  signal?: AbortSignal,
): Promise<TacticalMissionListResponse> {
  const res = await fetch(`${API_BASE_URL}/v1/game/tactical/missions`, { signal });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as TacticalMissionListResponse;
}

export async function startTacticalMission(
  missionId: string,
  signal?: AbortSignal,
): Promise<TacticalSnapshotResponse> {
  const res = await fetch(
    `${API_BASE_URL}/v1/game/tactical/missions/${encodeURIComponent(missionId)}/start`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as TacticalSnapshotResponse;
}

export async function sendTacticalAction(
  missionId: string,
  payload: TacticalActionRequest,
  signal?: AbortSignal,
): Promise<TacticalSnapshotResponse> {
  const res = await fetch(
    `${API_BASE_URL}/v1/game/tactical/missions/${encodeURIComponent(missionId)}/action`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as TacticalSnapshotResponse;
}

export interface SelfCheckItem {
  id: string;
  pillar: "integrity" | "cryptography" | "invariants" | "isolation";
  pillar_label: string;
  title: string;
  status: "pass" | "fail";
  synthetic: boolean;
  duration_ms: number;
  summary: string;
  details: Record<string, unknown>;
}

export interface SelfCheckReport {
  verified_at_utc: string;
  overall_status: "all_passed" | "issues_detected";
  passed_count: number;
  failed_count: number;
  total_count: number;
  genuine_artifacts_verified: number;
  total_duration_ms: number;
  report_sha256: string;
  checks: SelfCheckItem[];
  scope_disclosures: string[];
}

export async function runEipSelfCheck(signal?: AbortSignal): Promise<SelfCheckReport> {
  const res = await fetch(`${API_BASE_URL}/v1/verify/self-check`, {
    method: "POST",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as SelfCheckReport;
}

export interface SubseaScenarioResponse {
  synthetic: boolean;
  operational_data_isolated: boolean;
  corridor: string;
  count: number;
  items: Evidence[];
  context: LocalMapContext;
}

export async function fetchSubseaScenario(signal?: AbortSignal): Promise<SubseaScenarioResponse> {
  const res = await fetch(`${API_BASE_URL}/v1/scenarios/subsea-cable`, {
    headers: { Accept: "application/json" },
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as SubseaScenarioResponse;
}

export async function submitSubseaAssessment(
  payload: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<{ result: AssessmentResponse; assessedAtHeader: string | null }> {
  const res = await fetch(`${API_BASE_URL}/v1/scenarios/subsea-cable/assess`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  const result = (await res.json()) as AssessmentResponse;
  return { result, assessedAtHeader: res.headers.get("X-EIP-Assessed-At") };
}

export async function fetchSubseaAssessmentGraph(
  payload: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<AssessmentGraphResponse> {
  const res = await fetch(`${API_BASE_URL}/v1/scenarios/subsea-cable/assess/graph`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw await parseErrorResponse(res);
  return (await res.json()) as AssessmentGraphResponse;
}
