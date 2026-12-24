import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  listNotifications, markAllRead, markRead, type Notification, type NotificationList,
} from "../api/endpoints/notifications";

const KEY = ["notifications"];
const PAGE = 20;
const MAX = 100; // most the API returns at once
const ISO_TIME = /\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})/g;

/** Times are saved as ISO text; show them in the reader's own time zone. */
function localTimes(text: string): string {
  return text.replace(ISO_TIME, (iso) => {
    const d = new Date(iso.replace(" ", "T"));
    return isNaN(d.getTime()) ? iso : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  });
}

function ago(iso: string): string {
  const mins = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.floor(mins / 60)} h ago`;
  return new Date(iso).toLocaleDateString([], { dateStyle: "medium" });
}

export function NotificationBell() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const wrapRef = useRef<HTMLDivElement>(null);
  const bellRef = useRef<HTMLButtonElement>(null);

  const q = useQuery({
    queryKey: [...KEY, limit],
    queryFn: () => listNotifications(limit),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000, // pauses while the tab is in the background
    refetchOnWindowFocus: true,
  });
  const items = q.data?.items ?? [];
  const unread = q.data?.unread ?? 0;

  // Show the change at once; the refetch afterwards settles the real state.
  const patch = async (fn: (list: NotificationList) => NotificationList) => {
    await qc.cancelQueries({ queryKey: KEY });
    qc.setQueriesData<NotificationList>({ queryKey: KEY }, (old) => old && fn(old));
  };
  const settle = () => qc.invalidateQueries({ queryKey: KEY });

  const readOne = useMutation({
    mutationKey: KEY,
    mutationFn: markRead,
    onMutate: (id: number) => patch((l) => ({
      ...l, unread: Math.max(0, l.unread - 1),
      items: l.items.map((n) => (n.notification_id === id ? { ...n, is_read: true } : n)),
    })),
    onSettled: settle,
  });
  const readAll = useMutation({
    mutationKey: KEY,
    mutationFn: markAllRead,
    onMutate: () => patch((l) => ({ ...l, unread: 0, items: l.items.map((n) => ({ ...n, is_read: true })) })),
    onSettled: settle,
  });

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!wrapRef.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpen(false); bellRef.current?.focus(); }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);

  const toggle = () => {
    if (!open) void q.refetch();
    setOpen(!open);
  };

  const openItem = (n: Notification) => {
    if (!n.is_read) readOne.mutate(n.notification_id);
    if (!n.link_path) return;
    setOpen(false);
    // Someone else just changed this record, so cached pages may be out of date.
    void qc.invalidateQueries({ predicate: (query) => query.queryKey[0] !== KEY[0] });
    navigate(n.link_path);
  };

  const label = unread ? `Notifications, ${unread} unread` : "Notifications";
  return (
    <div className="notif" ref={wrapRef}>
      <button ref={bellRef} className="iconbtn" onClick={toggle} title={label} aria-label={label} aria-expanded={open}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8" /><path d="M10 21h4" /></svg>
        {unread > 0 && <span className="notif-count">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div className="notif-pop" role="region" aria-label="Notifications">
          <div className="notif-head">
            <b>Notifications</b>
            {unread > 0 && items.length > 0 && (
              <button className="linkbtn" onClick={() => readAll.mutate(items[0].notification_id)}>Mark all as read</button>
            )}
          </div>
          <div className="notif-list">
            {items.map((n) => (
              <button key={n.notification_id} className={`notif-item${n.is_read ? "" : " unread"}`} onClick={() => openItem(n)}>
                <span className="notif-title">{n.title}{!n.is_read && <span className="notif-sr"> (unread)</span>}</span>
                {n.body && <span className="notif-body">{localTimes(n.body)}</span>}
                <span className="notif-time">{ago(n.created_at)}</span>
              </button>
            ))}
            {items.length === 0 && (
              <div className="notif-empty">
                {q.isError ? "Couldn't load notifications. Trying again shortly." : q.isLoading ? "Loading…" : "You have no notifications yet."}
              </div>
            )}
            {(q.data?.total ?? 0) > items.length && limit < MAX && (
              <button className="linkbtn notif-more" onClick={() => setLimit(Math.min(MAX, limit + PAGE))}>Show older</button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
