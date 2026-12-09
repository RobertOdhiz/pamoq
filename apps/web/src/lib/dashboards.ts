import type { Connection, ConnectionDataset, DatasetStatus } from "@/lib/api";

export const DASHBOARDS_PATH = "/app/dashboards";
export const connectionDashboardPath = (id: string) => `${DASHBOARDS_PATH}/${id}`;
export const datasetDashboardPath = (id: string) => `${DASHBOARDS_PATH}/datasets/${id}`;

export function dashboardTableName(table: ConnectionDataset, connection: Connection) {
  return connection.datasets.some((other) => other.id !== table.id && other.name === table.name)
    ? `${table.name} · ${table.table_name}`
    : table.name;
}

export const isSyncing = (status: Connection["status"]) =>
  status === "new" || status === "queued" || status === "syncing";
export const isBuilding = (status: DatasetStatus) => status !== "ready" && status !== "error";
