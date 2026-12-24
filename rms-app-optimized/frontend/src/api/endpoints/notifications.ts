import { api, type Envelope } from "../client";

export interface Notification {
  notification_id: number; title: string; body: string | null;
  link_path: string | null; is_read: boolean; created_at: string;
}
export interface NotificationList { items: Notification[]; total: number; unread: number; }

export async function listNotifications(limit: number): Promise<NotificationList> {
  const { data } = (await api.get<Envelope<Notification[]> & { meta: { total: number; unread: number } }>("/notifications", { params: { limit } }));
  return { items: data.data, total: data.meta.total, unread: data.meta.unread };
}
export async function markRead(id: number): Promise<void> {
  await api.post(`/notifications/${id}/read`);
}
export async function markAllRead(upTo: number): Promise<void> {
  await api.post("/notifications/read-all", { up_to: upTo });
}
