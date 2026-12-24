import { queryOptions } from "@tanstack/vue-query";
import { admin, read, type Schema } from "@/api/client";

export type SiteHealth = Schema<"SiteHealth">;
export type Objective = Schema<"ObjectiveState">;
export type Alarm = Schema<"AlarmStatus">;
export type Comparison = Schema<"LastComparison">;

const EVERY_MINUTE = 60_000;

export const healthQuery = queryOptions({
  queryKey: ["health"],
  queryFn: () => read(admin.GET("/v1/admin/health")),
  refetchInterval: EVERY_MINUTE,
});
