import { queryOptions } from "@tanstack/vue-query";
import { admin, api, read, type Schema } from "@/api/client";

export type SiteHealth = Schema<"SiteHealth">;
export type Objective = Schema<"ObjectiveState">;
export type Alarm = Schema<"AlarmStatus">;
export type Comparison = Schema<"LastComparison">;

const POLL_MS = 60_000;

export const healthQuery = (isOperator: boolean) =>
  queryOptions({
    queryKey: ["health", isOperator],
    queryFn: () => read(isOperator ? admin.GET("/v1/admin/health") : api.GET("/v1/health")),
    refetchInterval: POLL_MS,
  });
