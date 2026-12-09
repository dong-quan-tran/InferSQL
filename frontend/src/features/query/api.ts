import { API_BASE_URL, apiPost } from "../../lib/api/client";
import type {
    ExecuteResponse,
    PlanResponse,
    ValidateResponse,
} from "../../types/query";

export type SqlRequest = {
    sql: string;
};

export function validateSql(payload: SqlRequest) {
    return apiPost<ValidateResponse, SqlRequest>("/query/validate?debug=true", payload);
}

export function planSql(payload: SqlRequest) {
    return apiPost<PlanResponse, SqlRequest>("/query/plan?debug=true", payload);
}

export type ExecuteRequest = SqlRequest & {
    limit: number;
    offset: number;
};

export function executeSql({ sql, limit, offset }: ExecuteRequest) {
    const params = new URLSearchParams({
        debug: "true",
        limit: String(limit),
        offset: String(offset),
    });
    return apiPost<ExecuteResponse, SqlRequest>("/query/execute?" + params, { sql });
}
export const queryExportUrl = API_BASE_URL + "/query/export";
